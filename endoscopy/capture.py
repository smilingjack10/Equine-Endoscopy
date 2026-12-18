"""Webcam frames, optional annotation, and local-only capture operations."""
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
import os
from pathlib import Path
import shutil
import threading
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

MAX_AGE = 2.0
MIN_FREE = 256 * 1024 * 1024
VIDEO_EXTENSIONS = {'FFV1': '.avi', 'MJPG': '.avi', 'mp4v': '.mp4'}


@dataclass(frozen=True)
class Frame:
    pixels: np.ndarray  # untouched OpenCV BGR; never modified in place
    tick: float
    when: datetime
    fps: float


class Camera:
    def __init__(self, demo=False):
        self.demo = demo
        self.latest = None
        self.status = 'Connecting…'
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.settings = (0, 'Auto', 'Default', 0)
        threading.Thread(target=self.run, daemon=True, name='webcam').start()

    def configure(self, index, backend, size):
        with self.lock:
            self.latest = None
            self.status = 'Connecting…'
            self.settings = (index, backend, size, self.settings[-1] + 1)

    def healthy(self):
        frame = self.latest
        return frame if frame is not None and time.monotonic() - frame.tick < MAX_AGE else None

    def put(self, settings, pixels, fps):
        with self.lock:
            if settings != self.settings:
                return
            self.latest = Frame(pixels, time.monotonic(), datetime.now(), fps)
            h, w = pixels.shape[:2]
            self.status = f'{"Demo feed" if self.demo else "Live camera"} • {w} × {h}'

    def run(self):
        while not self.stop.is_set():
            settings = self.settings
            if self.demo:
                self.put(settings, demo_frame(time.monotonic()), 25)
                self.stop.wait(.04)
                continue
            index, backend, size, _ = settings
            device = None
            try:
                modes = [cv2.CAP_ANY]
                if os.name == 'nt':
                    modes = {'Auto': [cv2.CAP_MSMF, cv2.CAP_DSHOW], 'Media Foundation': [cv2.CAP_MSMF],
                             'DirectShow': [cv2.CAP_DSHOW]}.get(backend, modes)
                for mode in modes:
                    if self.stop.is_set() or settings != self.settings:
                        break
                    device = cv2.VideoCapture(index, mode)
                    if device.isOpened():
                        if size != 'Default':
                            width, height = map(int, size.split('x'))
                            device.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                            device.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                        fps = device.get(cv2.CAP_PROP_FPS)
                        fps = float(fps) if 4 <= fps <= 120 else 30.0
                        while not self.stop.is_set() and settings == self.settings:
                            ok, pixels = device.read()
                            if not ok or pixels is None:
                                break
                            self.put(settings, pixels, fps)
                    device.release()
                    device = None
            except cv2.error:
                pass
            finally:
                if device is not None:
                    device.release()
            with self.lock:
                if settings == self.settings:
                    self.latest = None
                    self.status = f'Camera {index} unavailable • checking again…'
            self.stop.wait(1.5)


@lru_cache(maxsize=16)
def font(size):
    windows = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts' / 'segoeui.ttf'
    for candidate in (str(windows), 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


@dataclass(frozen=True)
class Overlay:
    owner: bool = False
    horse: bool = False
    patient_id: bool = False
    timestamp: bool = False
    custom: str = ''

    def lines(self, exam, when):
        lines = [f'{label}: {value}' for enabled, label, value in (
            (self.owner, 'Owner', exam.owner), (self.horse, 'Horse', exam.horse),
            (self.patient_id, 'ID', exam.patient_id)) if enabled and value.strip()]
        if self.timestamp:
            lines.append(when.strftime('%Y-%m-%d %H:%M:%S'))
        if self.custom.strip():
            lines.append(self.custom.strip())
        return lines


@lru_cache(maxsize=24)
def text_patch(lines, width, height):
    size = min(36, max(11, height // 27))
    margin = max(4, size // 2)
    f = font(size)
    stride = size + 4
    max_width = max(1, width - 4 * margin)
    clipped = []
    for line in lines:
        line = ' '.join(line.split())
        if f.getlength(line) > max_width:
            while line and f.getlength(line + '…') > max_width:
                line = line[:-1]
            line += '…'
        clipped.append(line)
    patch_w = min(width, int(max(map(f.getlength, clipped))) + 2 * margin + 3)
    patch_h = min(height, stride * len(clipped) + 2 * margin)
    patch = Image.new('RGB', (patch_w, patch_h), (12, 14, 17))
    draw = ImageDraw.Draw(patch)
    for i, line in enumerate(clipped):
        draw.text((margin, margin + i * stride), line, font=f, fill=(255, 255, 255), anchor='lt')
    return np.asarray(patch)[:, :, ::-1]


def annotate(frame, exam, overlay):
    lines = overlay.lines(exam, frame.when)
    if not lines:
        return frame.pixels
    output = frame.pixels.copy()
    height, width = output.shape[:2]
    patch = text_patch(tuple(lines), width, height)
    ph, pw = patch.shape[:2]
    output[height-ph:, :pw] = patch
    return output


def ensure_space(path):
    if shutil.disk_usage(path).free < MIN_FREE:
        raise OSError('Local disk is low on space. Free up space before capturing.')


def save_photo(library, frame, exam, overlay):
    ensure_space(library.root)
    path = library.reserve(exam, frame.when, '.png')
    try:
        ok, buffer = cv2.imencode('.png', annotate(frame, exam, overlay))
        if not ok:
            raise OSError('PNG encoder failed.')
        path.stage.write_bytes(buffer.tobytes())
        library.publish(path)
    except Exception:
        library.abandon(path)
        raise
    return path.final


def cv_path(path):
    # With app CWD at Library.root, OpenCV sees an ASCII-only scratch path on Windows.
    return str(path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path)


def verify_video(path, frames):
    check = cv2.VideoCapture(cv_path(path), cv2.CAP_FFMPEG)
    try:
        ok, _ = check.read()
        if not ok or int(check.get(cv2.CAP_PROP_FRAME_COUNT)) != frames:
            raise OSError('Video could not be verified.')
        if frames > 1:
            if not check.set(cv2.CAP_PROP_POS_FRAMES, frames - 1) or not check.read()[0]:
                raise OSError('End of video could not be verified.')
    finally:
        check.release()


class Recording:
    def __init__(self, library, camera, frame, exam, overlay, codec, report):
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run,
            args=(library, camera, frame, exam, overlay, codec, report), name='recording')
        self.thread.start()

    def run(self, library, camera, first, exam, overlay, codec, report):
        path = writer = None
        frames = 0
        issue = None
        try:
            ensure_space(library.root)
            extension = VIDEO_EXTENSIONS.get(codec)
            if extension is None:
                raise ValueError(f'Unsupported video encoder: {codec}')
            path = library.reserve(exam, first.when, extension)
            height, width = first.pixels.shape[:2]
            even = (width + width % 2, height + height % 2)
            fps = first.fps
            writer = cv2.VideoWriter(cv_path(path.stage), cv2.CAP_FFMPEG,
                                     cv2.VideoWriter_fourcc(*codec), fps, even)
            if not writer.isOpened():
                raise OSError(f'{codec} encoder could not start. Try the other format in Settings.')
            start = time.monotonic()
            space_check = start + 1
            frame = first
            previous = None
            image = None
            while True:
                if frame.pixels.shape[:2] != (height, width):
                    issue = 'Camera resolution changed; recording stopped.'
                    break
                if frame is not previous:
                    image = annotate(frame, exam, overlay)
                    if even != (width, height):
                        image = cv2.copyMakeBorder(image, 0, height % 2, 0, width % 2,
                                                   cv2.BORDER_CONSTANT, value=(0, 0, 0))
                    previous = frame
                writer.write(image)
                frames += 1
                if frames == 1:
                    report(('record_started', start))
                now = time.monotonic()
                if now >= space_check:
                    try:
                        ensure_space(library.root)
                    except OSError as exc:
                        issue = f'{exc} Recording stopped.'
                        break
                    space_check = now + 1
                if now - (start + frames / fps) > 2:
                    issue = 'Computer could not encode fast enough; recording stopped. Try MJPEG or a lower resolution.'
                    break
                if self.stop.wait(max(0, start + frames / fps - now)):
                    break
                frame = camera.healthy()
                if frame is None:
                    issue = 'Camera feed was lost; recording stopped.'
                    break
            writer.release()
            writer = None
            verify_video(path.stage, frames)
            library.publish(path)
            report(('record_saved', path.final, issue))
        except Exception as error:
            details = str(error)
            if path is not None:
                try:
                    library.abandon(path)
                except Exception:
                    pass
                if path.stage.exists():
                    details += f' Partial file kept in Work: {path.stage.name}'
            report(('record_failed', details))
        finally:
            if writer is not None:
                writer.release()


@lru_cache(maxsize=1)
def demo_base():
    image = np.zeros((480, 800, 3), np.uint8)
    image[:] = (37, 26, 18)
    colors = [(64, 64, 221), (118, 77, 248), (119, 159, 246), (102, 180, 121),
              (211, 152, 75), (193, 109, 150), (228, 211, 187), (238, 239, 241)]
    for i, color in enumerate(colors):
        x = 50 + i * 88
        cv2.rectangle(image, (x, 190), (x+79, 312), color, -1)
    cv2.putText(image, 'DEMO FEED - NOT A LIVE CAMERA', (50, 140),
                cv2.FONT_HERSHEY_SIMPLEX, .85, (246, 243, 233), 2, cv2.LINE_AA)
    return image


def demo_frame(tick):
    image = demo_base().copy()
    cv2.circle(image, (50 + int(tick * 140) % 690, 355), 8, (217, 223, 229), -1)
    return image
