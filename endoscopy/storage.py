"""Local capture reservations and a durable, one-way network copy queue."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import unicodedata
import uuid

MARKER = '.equine-endoscopy-share'
MARKER_CONTENT = b'Equine Endoscopy share v1\n'


def component(value, limit=48):
    """Make a bounded, readable Windows-safe path component."""
    value = unicodedata.normalize('NFC', str(value)).strip()
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', '_', value)
    value = re.sub(r'\s+', ' ', value)[:limit].strip(' .') or 'Unknown'
    if re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|CLOCK\$|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³])', value.split('.')[0].rstrip()):
        value = '_' + value
    return value


@dataclass(frozen=True)
class Exam:
    owner: str
    horse: str = ''
    patient_id: str = ''


@dataclass(frozen=True)
class CapturePath:
    relative: Path
    final: Path
    stage: Path


def write_json(path, data):
    temporary = path.with_name(f'.{path.name}.{uuid.uuid4().hex}.tmp')
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class Library:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.media = self.root / 'Captures'
        self.media.mkdir(exist_ok=True)
        self.work = self.root / 'Work'
        self.work.mkdir(exist_ok=True)
        self.database = self.root / 'copy-queue.sqlite3'
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS captures (name TEXT PRIMARY KEY, copied INTEGER NOT NULL DEFAULT 0)')

    def connect(self):
        from contextlib import closing, contextmanager

        @contextmanager
        def connection():
            with closing(sqlite3.connect(self.database)) as db, db:
                yield db
        return connection()

    def reserve(self, exam, when, extension):
        if not exam.owner.strip():
            raise ValueError('Enter an owner before capturing.')
        if extension not in ('.png', '.avi', '.mp4'):
            raise ValueError('Unsupported capture format.')
        owner = component(exam.owner, 40)
        tags = [owner, *(component(s, 26) for s in (exam.horse, exam.patient_id) if s.strip())]
        stamp = when.strftime('%Y-%m-%d_%H%M%S_%f')[:-3]
        name = f'{stamp}__{"__".join(tags)}__{uuid.uuid4().hex[:12]}{extension}'
        relative = Path(when.strftime('%Y'), owner, when.strftime('%Y-%m-%d'), name)
        final = self.media / relative
        final.parent.mkdir(parents=True, exist_ok=True)
        stage = self.work / f'raw-{uuid.uuid4().hex}{extension}'
        # Register first: after a crash, an already published file remains queued.
        with self.connect() as db:
            db.execute('INSERT INTO captures(name) VALUES (?)', (relative.as_posix(),))
        return CapturePath(relative, final, stage)

    def publish(self, path):
        with path.stage.open('r+b') as stream:
            os.fsync(stream.fileno())
        move_new(path.stage, path.final)

    def abandon(self, path):
        # Keep partial recordings for manual recovery. Never sync them.
        with self.connect() as db:
            db.execute('DELETE FROM captures WHERE name=? AND copied=0', (path.relative.as_posix(),))

    def waiting(self):
        with self.connect() as db:
            names = [row[0] for row in db.execute('SELECT name FROM captures WHERE copied=0 ORDER BY rowid')]
        return [(name, self.media / name) for name in names if (self.media / name).is_file()]

    def copied(self, name):
        with self.connect() as db:
            db.execute('UPDATE captures SET copied=1 WHERE name=?', (name,))


def move_new(source, destination):
    """Publish in the same filesystem without replacing an existing name."""
    if os.name == 'nt':
        source.rename(destination)
    else:
        os.link(source, destination)
        try:
            source.unlink()
        except OSError:
            # The finished file is now committed; an orphan staging link is harmless.
            pass


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').digest()


def get_share(text, media):
    root = Path(text)
    if not root.is_absolute() or not root.is_dir():
        raise OSError('Share folder not reachable. Check the drive or UNC path.')
    root = root.resolve()
    local = media.parent.resolve()
    if root == local or root.is_relative_to(local) or local.is_relative_to(root):
        raise OSError('Choose a share separate from the local library.')
    return root


def authorize_share(root):
    marker = root / MARKER
    try:
        with marker.open('xb') as stream:
            stream.write(MARKER_CONTENT)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        check_share(root)


def check_share(root):
    try:
        with (root / MARKER).open('rb') as stream:
            valid = stream.read(len(MARKER_CONTENT) + 1) == MARKER_CONTENT
    except FileNotFoundError:
        valid = False
    if not valid:
        raise OSError('Share not enabled here. Check the destination and enable it in Settings.')


def verified_copy(source, target, root):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if digest(target) != digest(source):
            raise OSError(f'Existing file differs; not overwritten: {target.name}')
        return
    partial = target.with_name(f'.copy-{uuid.uuid4().hex}.partial')
    try:
        with source.open('rb') as incoming, partial.open('xb') as outgoing:
            shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        if digest(partial) != digest(source):
            raise OSError('Share copy failed verification; local original retained.')
        check_share(root)
        try:
            move_new(partial, target)
        except FileExistsError:
            if digest(target) != digest(source):
                raise OSError(f'Existing file differs; not overwritten: {target.name}')
    finally:
        partial.unlink(missing_ok=True)


class SyncWorker:
    def __init__(self, library, report, destination=''):
        self.library = library
        self.report = report
        self.destination = destination
        self.enable_request = None
        self.lock = threading.Lock()
        self.wake = threading.Event()
        threading.Thread(target=self.run, daemon=True, name='network-copy').start()

    def configure(self, destination, enable=False):
        with self.lock:
            self.destination = destination
            self.enable_request = destination if enable else None
        self.wake.set()

    def run(self):
        while True:
            self.wake.clear()
            with self.lock:
                destination = self.destination
                enable = self.enable_request == destination and bool(destination)
                self.enable_request = None
            try:
                self.cycle(destination, enable)
            except (OSError, sqlite3.Error, ValueError) as error:
                self.report(('sync', f'Copy paused • {error}'))
            self.wake.wait(15)

    def cycle(self, destination, enable):
        pending = self.library.waiting()
        count = len(pending)
        if not destination:
            self.report(('sync', f'Local only • {count} awaiting a share' if count else 'Local only • share not configured'))
            return
        try:
            root = get_share(destination, self.library.media)
            if enable:
                authorize_share(root)
            check_share(root)
        except (OSError, ValueError) as error:
            self.report(('sync', f'Share unavailable • {count} queued • {error}'))
            return
        failure = None
        for name, source in pending:
            with self.lock:
                if self.destination != destination:
                    return
            self.report(('sync', f'Copying to share • {count} queued'))
            try:
                verified_copy(source, root / name, root)
                self.library.copied(name)
                count -= 1
            except OSError as error:
                failure = str(error)
                # Avoid repeated costly calls after the share disconnects.
                check_share(root)
        if failure:
            self.report(('sync', f'Copy paused • {count} queued • {failure}'))
        else:
            self.report(('sync', 'Share ready • no files waiting'))
