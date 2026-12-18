"""Storage regressions using temporary directories, SQLite and a simulated share."""
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from endoscopy import storage


WHEN = datetime(2026, 2, 3, 14, 5, 6, 789123)


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(temp).resolve()
        self.library = storage.Library(self.base / 'local')
        self.share = self.base / 'share'
        self.exam = storage.Exam('De Vries', 'Bram', 'A42')

    def publish(self, contents=b'synthetic capture'):
        path = self.library.reserve(self.exam, WHEN, '.png')
        path.stage.write_bytes(contents)
        self.library.publish(path)
        return path

    def worker(self):
        # Exercise real sync cycles without starting an unbounded polling thread.
        reports = []
        with patch.object(storage.threading.Thread, 'start'):
            worker = storage.SyncWorker(self.library, reports.append, str(self.share))
        return worker, reports

    def test_reservation_rejects_ownerless_exams(self):
        for owner in ('', ' \t\n ', '\u2003'):
            with self.subTest(owner=owner), self.assertRaisesRegex(ValueError, 'owner'):
                self.library.reserve(storage.Exam(owner, 'Bram', 'A42'), WHEN, '.png')
        self.assertEqual(list(self.library.media.iterdir()), [])
        self.assertEqual(list(self.library.work.iterdir()), [])
        with self.library.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM captures').fetchone()[0], 0)

    def test_path_components_are_normalized_and_windows_safe(self):
        cases = {
            '  Cafe\u0301  du  Nord.  ': 'Café du Nord',
            ' .. ': 'Unknown',
            'A<>:"/\\|?*\x00\x1f\x7fZ': 'A____________Z',
            'cOm¹.txt': '_cOm¹.txt',
            'CON .txt': '_CON .txt',
            'lpt9': '_lpt9',
            'a' * 100: 'a' * 48,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(storage.component(raw), expected)

    def test_reservation_stays_under_library_for_punctuated_names(self):
        exam = storage.Exam(' ..\\Clinic/Owner. ', 'x:y*?', 'LPT².txt')
        path = self.library.reserve(exam, WHEN, '.png')

        self.assertEqual(path.relative.parts[:3], ('2026', '_Clinic_Owner', '2026-02-03'))
        self.assertEqual(path.final.relative_to(self.library.media), path.relative)
        self.assertRegex(path.final.name,
                         r'^2026-02-03_140506_789___Clinic_Owner__x_y____'
                         r'_LPT²\.txt__[0-9a-f]{12}\.png$')
        self.assertEqual(path.stage.parent, self.library.work)
        self.assertRegex(path.stage.name, r'^raw-[0-9a-f]{32}\.png$')
        for extension in ('../.png', '.png/child', '.jpg'):
            with self.subTest(extension=extension), self.assertRaisesRegex(ValueError, 'format'):
                self.library.reserve(exam, WHEN, extension)

    def test_same_millisecond_and_sanitized_tags_do_not_collide(self):
        photos = [self.library.reserve(storage.Exam(owner), WHEN, '.png')
                  for owner in ('Owner/Name', 'Owner/Name', 'Owner\\Name')]
        self.assertEqual(len({path.final.parent for path in photos}), 1)
        self.assertEqual(len({path.final for path in photos}), len(photos))
        self.assertEqual(len({path.stage for path in photos}), len(photos))
        for i, path in enumerate(photos):
            path.stage.write_bytes(bytes([i]))
            self.library.publish(path)
            self.assertFalse(path.stage.exists())
        self.assertEqual([path.final.read_bytes() for path in photos], [b'\x00', b'\x01', b'\x02'])
        self.assertEqual(self.library.waiting(), [(p.relative.as_posix(), p.final) for p in photos])

    def test_local_publish_never_overwrites_existing_capture(self):
        path = self.library.reserve(self.exam, WHEN, '.png')
        path.final.write_bytes(b'earlier capture')
        path.stage.write_bytes(b'new capture')
        try:
            self.library.publish(path)
        except FileExistsError:
            pass
        self.assertEqual(path.final.read_bytes(), b'earlier capture')

    def test_unpublished_and_abandoned_recordings_are_not_queued(self):
        path = self.library.reserve(self.exam, WHEN, '.avi')
        path.stage.write_bytes(b'partial recording')
        self.assertEqual(self.library.waiting(), [])
        self.library.abandon(path)
        self.assertEqual(path.stage.read_bytes(), b'partial recording')
        # Abandoned items must not be synced even if a recovery later moves them into Captures.
        path.stage.replace(path.final)
        self.assertEqual(storage.Library(self.library.root).waiting(), [])

    def test_share_must_be_existing_absolute_and_separate(self):
        for root in ('relative/share', self.share, self.base, self.library.root,
                     self.library.media, self.library.work):
            with self.subTest(root=root), self.assertRaises(OSError):
                storage.get_share(str(root), self.library.media)
        self.share.mkdir()
        self.assertEqual(storage.get_share(str(self.share), self.library.media), self.share)

    def test_offline_queue_survives_restart_and_copies_after_reconnect(self):
        path = self.publish()
        name = path.relative.as_posix()
        worker, reports = self.worker()
        worker.cycle(str(self.share), False)
        self.assertIn('Share unavailable', reports[-1][1])
        self.assertEqual(self.library.waiting(), [(name, path.final)])

        # Reopen the on-disk database and create a new worker, as on app restart.
        self.library = storage.Library(self.library.root)
        worker, reports = self.worker()
        self.share.mkdir()
        worker.cycle(str(self.share), False)
        self.assertIn('Share not enabled', reports[-1][1])
        self.assertEqual(list(self.share.iterdir()), [])
        self.assertEqual(self.library.waiting(), [(name, path.final)])

        worker.cycle(str(self.share), True)
        self.assertIn('no files waiting', reports[-1][1])
        self.assertEqual((self.share / storage.MARKER).read_bytes(), storage.MARKER_CONTENT)
        self.assertEqual((self.share / path.relative).read_bytes(), b'synthetic capture')
        self.assertEqual(path.final.read_bytes(), b'synthetic capture')
        self.assertEqual(storage.Library(self.library.root).waiting(), [])
        self.assertEqual(list(self.share.rglob('*.partial')), [])

    def test_corrupt_share_marker_is_not_replaced(self):
        path = self.publish()
        self.share.mkdir()
        marker = self.share / storage.MARKER
        marker.write_bytes(storage.MARKER_CONTENT + b'extra')
        worker, reports = self.worker()
        worker.cycle(str(self.share), True)

        self.assertIn('Share not enabled', reports[-1][1])
        self.assertEqual(marker.read_bytes(), storage.MARKER_CONTENT + b'extra')
        self.assertFalse((self.share / path.relative).exists())
        self.assertEqual(self.library.waiting(), [(path.relative.as_posix(), path.final)])

    def test_failed_copy_verification_leaves_original_queued_for_retry(self):
        path = self.publish()
        self.share.mkdir()
        storage.authorize_share(self.share)
        worker, reports = self.worker()

        def corrupt_copy(source, output, buffer_size):
            output.write(b'wrong bytes')

        with patch.object(storage.shutil, 'copyfileobj', side_effect=corrupt_copy):
            worker.cycle(str(self.share), False)
        self.assertIn('failed verification', reports[-1][1])
        self.assertEqual(self.library.waiting(), [(path.relative.as_posix(), path.final)])
        self.assertEqual(path.final.read_bytes(), b'synthetic capture')
        self.assertFalse((self.share / path.relative).exists())
        self.assertEqual(list(self.share.rglob('*.partial')), [])

        worker.cycle(str(self.share), False)
        self.assertEqual((self.share / path.relative).read_bytes(), b'synthetic capture')
        self.assertEqual(self.library.waiting(), [])

    def test_share_collision_refuses_mismatch_but_accepts_identical_file(self):
        path = self.publish(b'original bytes')
        self.share.mkdir()
        storage.authorize_share(self.share)
        worker, reports = self.worker()
        target = self.share / path.relative
        target.parent.mkdir(parents=True)
        target.write_bytes(b'different bytes')
        worker.cycle(str(self.share), False)
        self.assertIn('Existing file differs', reports[-1][1])
        self.assertEqual(target.read_bytes(), b'different bytes')
        self.assertEqual(path.final.read_bytes(), b'original bytes')
        self.assertEqual(self.library.waiting(), [(path.relative.as_posix(), path.final)])

        # Simulate a previous publish whose success never made it to SQLite.
        target.write_bytes(path.final.read_bytes())
        with patch.object(storage.shutil, 'copyfileobj') as copy:
            worker.cycle(str(self.share), False)
        copy.assert_not_called()
        self.assertEqual(target.read_bytes(), b'original bytes')
        self.assertEqual(self.library.waiting(), [])
