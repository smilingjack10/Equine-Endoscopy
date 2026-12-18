"""Capture regressions using real codecs and synthetic OpenCV BGR frames."""
from contextlib import chdir
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from endoscopy import capture, storage


WHEN = datetime(2026, 2, 3, 14, 5, 6, 789123)


def make_frame(index=0, height=128, width=256):
    # Distinct, repeatable channels and frames catch channel swaps, chroma loss,
    # truncation/reordering, and accidental use of a stale frame.
    pixels = np.random.default_rng(index).integers(0, 256, (height, width, 3), dtype=np.uint8)
    return capture.Frame(pixels, time.monotonic(), WHEN + timedelta(seconds=index), 60.0)


def read_png(path):
    # Use Python file I/O for Unicode names on Windows, as the app does on write.
    return cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_UNCHANGED)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.library = storage.Library(Path(temp) / 'local')
        self.exam = storage.Exam('Zoë Legrand', 'Bram', 'A42')
        self.enterContext(chdir(self.library.root))  # Same scratch-path contract as the app.

    def assert_queued(self, path):
        name = path.relative_to(self.library.media).as_posix()
        self.assertIn((name, path), self.library.waiting())
        self.assertEqual(list(self.library.work.iterdir()), [])

    def test_png_without_overlay_preserves_every_pixel_and_unicode_name(self):
        frame = make_frame(height=127, width=255)
        original = frame.pixels.copy()
        path = capture.save_photo(self.library, frame, self.exam, capture.Overlay())

        self.assertEqual(path.suffix, '.png')
        self.assertIn(self.exam.owner, path.name)
        self.assertEqual(path.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
        np.testing.assert_array_equal(read_png(path), original)
        np.testing.assert_array_equal(frame.pixels, original)
        self.assert_queued(path)

    def test_overlay_fields_are_opt_in_and_skip_blank_values(self):
        for option, expected in (
                (capture.Overlay(), []),
                (capture.Overlay(owner=True), ['Owner: Zoë Legrand']),
                (capture.Overlay(horse=True), ['Horse: Bram']),
                (capture.Overlay(patient_id=True), ['ID: A42']),
                (capture.Overlay(timestamp=True), ['2026-02-03 14:05:06']),
                (capture.Overlay(custom=' Note 1 '), ['Note 1']),
                (capture.Overlay(owner=True, horse=True, patient_id=True, timestamp=True, custom='Note 1'),
                 ['Owner: Zoë Legrand', 'Horse: Bram', 'ID: A42', '2026-02-03 14:05:06', 'Note 1'])):
            with self.subTest(option=option):
                self.assertEqual(option.lines(self.exam, WHEN), expected)
        blank_overlay = capture.Overlay(owner=True, horse=True, patient_id=True, custom='  ')
        self.assertEqual(blank_overlay.lines(storage.Exam(' ', '', '\t'), WHEN), [])

    def test_png_overlay_is_saved_without_mutating_base_frame(self):
        frame = make_frame()
        original = frame.pixels.copy()
        overlay = capture.Overlay(owner=True, timestamp=True, custom='Example')
        path = capture.save_photo(self.library, frame, self.exam, overlay)
        decoded = read_png(path)

        self.assertEqual(decoded.shape, original.shape)
        self.assertFalse(np.array_equal(decoded, original))
        np.testing.assert_array_equal(decoded[:64], original[:64])
        np.testing.assert_array_equal(decoded, capture.annotate(frame, self.exam, overlay))
        np.testing.assert_array_equal(frame.pixels, original)
        self.assert_queued(path)

    def run_recording(self, camera, first, overlay, exam=None, codec='FFV1'):
        reports = []
        recording = capture.Recording(self.library, camera, first, exam or self.exam,
                                      overlay, codec, reports.append)

        def stop_and_join():
            recording.stop.set()
            recording.thread.join(timeout=10)

        self.addCleanup(stop_and_join)
        # Encoder and fsync latency can spike on busy CI runners.
        recording.thread.join(timeout=30)
        self.assertFalse(recording.thread.is_alive(), 'Recording did not finish')
        return reports

    def decode_video(self, path, frame_count):
        # Open from the ASCII filename relative to the library root; the owner in
        # the final path is non-ASCII on purpose, so decode a byte-identical copy.
        readback = self.library.root / 'readback.avi'
        readback.write_bytes(path.read_bytes())
        video = cv2.VideoCapture(readback.name, cv2.CAP_FFMPEG)
        try:
            self.assertTrue(video.isOpened(), 'FFV1 AVI could not be opened')
            fourcc = int(video.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, 'little')
            self.assertEqual(fourcc.upper(), b'FFV1')
            decoded = []
            for index in range(frame_count):
                ok, pixels = video.read()
                self.assertTrue(ok, f'Could not decode frame {index}')
                decoded.append(pixels)
            self.assertFalse(video.read()[0], 'Video has extra frames')
            return decoded
        finally:
            video.release()

    def saved_video(self, reports):
        self.assertEqual([event[0] for event in reports], ['record_started', 'record_saved'], reports)
        _, path, issue = reports[-1]
        self.assertEqual(path.suffix, '.avi')
        self.assertIn('Camera feed was lost', issue)
        self.assert_queued(path)
        return path

    def test_mp4v_recording_is_saved_as_decodable_mp4(self):
        height, width = 128, 256
        pixels = np.empty((height, width, 3), dtype=np.uint8)
        pixels[:, :, 0] = np.linspace(0, 255, width, dtype=np.uint8)
        pixels[:, :, 1] = np.linspace(0, 255, height, dtype=np.uint8)[:, None]
        pixels[:, :, 2] = 128
        cv2.rectangle(pixels, (50, 30), (200, 100), (30, 180, 240), -1)
        frame = capture.Frame(pixels, time.monotonic(), WHEN, 60.0)
        camera = SimpleNamespace(healthy=lambda: None)
        reports = self.run_recording(camera, frame, capture.Overlay(), codec='mp4v')

        self.assertEqual([event[0] for event in reports], ['record_started', 'record_saved'], reports)
        _, path, issue = reports[-1]
        self.assertEqual(path.suffix, '.mp4')
        self.assertIn('Camera feed was lost', issue)
        self.assert_queued(path)

        readback = self.library.root / 'readback.mp4'
        readback.write_bytes(path.read_bytes())
        video = cv2.VideoCapture(readback.name, cv2.CAP_FFMPEG)
        try:
            self.assertTrue(video.isOpened(), 'MP4V video could not be opened')
            fourcc = int(video.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, 'little').lower()
            self.assertIn(fourcc, (b'mp4v', b'fmp4'))
            ok, decoded = video.read()
            self.assertTrue(ok, 'MP4V frame could not be decoded')
            self.assertEqual(decoded.shape, frame.pixels.shape)
            mean_error = np.abs(decoded.astype(np.int16) - frame.pixels.astype(np.int16)).mean()
            self.assertLess(mean_error, 8, 'MP4V should retain high visual fidelity')
            self.assertFalse(video.read()[0], 'Video has extra frames')
        finally:
            video.release()

    def test_ffv1_decodes_every_frame_exactly_after_camera_loss(self):
        frames = [make_frame(i) for i in range(4)]
        originals = [frame.pixels.copy() for frame in frames]
        next_frames = iter(frames[1:])
        camera = SimpleNamespace(healthy=lambda: next(next_frames, None))
        reports = self.run_recording(camera, frames[0], capture.Overlay())
        path = self.saved_video(reports)

        for frame, original, decoded in zip(frames, originals, self.decode_video(path, 4), strict=True):
            np.testing.assert_array_equal(decoded, original)
            np.testing.assert_array_equal(frame.pixels, original)

    def test_ffv1_preserves_odd_size_content_and_enabled_overlay(self):
        frame = make_frame(height=127, width=255)
        original = frame.pixels.copy()
        overlay = capture.Overlay(horse=True)
        composited = capture.annotate(frame, self.exam, overlay)
        reports = self.run_recording(SimpleNamespace(healthy=lambda: None), frame, overlay)
        path = self.saved_video(reports)
        decoded, = self.decode_video(path, 1)

        self.assertEqual(decoded.shape, (128, 256, 3))
        np.testing.assert_array_equal(decoded[:-1, :-1], composited)
        self.assertFalse(np.array_equal(decoded[:-1, :-1], original))
        self.assertFalse(decoded[-1].any(), 'The added bottom row must be black')
        self.assertFalse(decoded[:, -1].any(), 'The added right column must be black')
        np.testing.assert_array_equal(frame.pixels, original)

    def test_capture_apis_reject_blank_owner_before_encoding(self):
        frame = make_frame()
        ownerless = storage.Exam(' \t ', 'Bram', 'A42')
        overlay = capture.Overlay()
        camera = Mock()
        with patch.object(capture.cv2, 'imencode') as imencode, \
                patch.object(capture.cv2, 'VideoWriter') as writer:
            with self.assertRaisesRegex(ValueError, 'owner'):
                capture.save_photo(self.library, frame, ownerless, overlay)
            reports = self.run_recording(camera, frame, overlay, ownerless)
        self.assertEqual([event[0] for event in reports], ['record_failed'], reports)
        self.assertIn('owner', reports[0][1])
        imencode.assert_not_called()
        writer.assert_not_called()
        camera.healthy.assert_not_called()
        self.assertEqual(list(self.library.media.iterdir()), [])
        self.assertEqual(list(self.library.work.iterdir()), [])
        self.assertEqual(self.library.waiting(), [])

    def test_camera_clears_last_frame_and_releases_device_after_disappearance(self):
        pixels = make_frame().pixels
        with patch.object(capture.threading.Thread, 'start'):
            camera = capture.Camera()
        camera.configure(0, 'DirectShow', 'Default')  # One backend on both Windows and POSIX.
        device = Mock()
        device.isOpened.return_value = True
        device.get.return_value = 30.0

        def missing_frame():
            self.assertIs(camera.healthy().pixels, pixels)
            return False, None

        # Mock only the hardware I/O and short-circuit the reconnect wait.
        reads = iter((lambda: (True, pixels), missing_frame))
        device.read.side_effect = lambda: next(reads)()
        with patch.object(camera.stop, 'wait', side_effect=lambda delay: camera.stop.set()), \
                patch.object(capture.cv2, 'VideoCapture', return_value=device):
            camera.run()

        self.assertEqual(device.read.call_count, 2)
        device.release.assert_called_once()
        self.assertIsNone(camera.latest)
        self.assertIsNone(camera.healthy())
        self.assertIn('unavailable', camera.status)

    def test_camera_rejects_stale_frame_when_reads_stall(self):
        with patch.object(capture.threading.Thread, 'start'):
            camera = capture.Camera()
        camera.latest = make_frame()
        with patch.object(capture.time, 'monotonic', return_value=camera.latest.tick + capture.MAX_AGE + .1):
            self.assertIsNone(camera.healthy())
