"""Single-window clinician workflow. No background worker touches Tk."""
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk

from .capture import Camera, Overlay, Recording, save_photo
from .storage import Exam, Library, SyncWorker, write_json

BG = '#101821'
PANEL = '#1a2632'
TEXT = '#eef5fa'
MUTED = '#afc2cf'
TEAL = '#77e4cd'
AMBER = '#ffda8b'
RED = '#ff939b'
BLACK = '#000000'
SIZES = ('Default', '640x480', '1280x720', '1920x1080')
BACKENDS = ('Auto', 'Media Foundation', 'DirectShow')
CODECS = {
    'Lossless FFV1 (AVI)': 'FFV1',
    'Compatible MJPEG (AVI, lossy)': 'MJPG',
    'High-quality MP4 (MP4V, lossy)': 'mp4v',
}


def library_location(demo):
    if sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local'))
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    else:
        data_home = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local' / 'share'))
        base = data_home if data_home.is_absolute() else Path.home() / '.local' / 'share'
    return base / ('Equine Endoscopy Demo' if demo else 'Equine Endoscopy')


def paint(parent, text='', *, bg=PANEL, fg=TEXT, size=10, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=('TkDefaultFont', size, 'bold' if bold else 'normal'), **kwargs)


class App:
    def __init__(self, root, demo):
        self.root = root
        self.demo = demo
        self.library = Library(library_location(demo))
        # Keeps OpenCV scratch filenames short and ASCII even for non-ASCII local user accounts.
        os.chdir(self.library.root)
        if os.name == 'nt':
            icon = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1] / 'packaging')) / 'equine-endoscopy.ico'
            if icon.is_file():
                root.iconbitmap(str(icon))
        self.config_file = self.library.root / 'settings.json'
        self.config = {'camera': 0, 'backend': 'Auto', 'size': 'Default', 'codec': 'FFV1', 'destination': ''}
        config_warning = ''
        try:
            raw = json.loads(self.config_file.read_text(encoding='utf-8'))
            if not isinstance(raw, dict):
                raise ValueError('Settings must be a JSON object.')
            self.config.update({k: raw[k] for k in self.config if k in raw and type(raw[k]) is type(self.config[k])})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError) as error:
            config_warning = f'Settings could not be read: {error}'
        self.config['camera'] = min(15, max(0, self.config['camera']))
        for key, options in [('backend', BACKENDS), ('size', SIZES), ('codec', tuple(CODECS.values()))]:
            if self.config[key] not in options:
                self.config[key] = options[0]
        if demo:
            self.config['destination'] = ''
        self.events = queue.SimpleQueue()
        self.camera = Camera(demo)
        self.camera.configure(self.config['camera'], self.config['backend'], self.config['size'])
        self.sync = SyncWorker(self.library, self.events.put, self.config['destination'])
        self.recording = None
        self.record_start = None
        self.saving = False
        self.photo_busy = False
        self.closing = False
        self.full = False
        self.last_frame = None
        self.last_size = None
        self.last_saved = None
        self.owner_file = self.library.root / 'recent-owners.json'
        self.owner_values = []
        try:
            history = json.loads(self.owner_file.read_text(encoding='utf-8'))
            if isinstance(history, list):
                self.owner_values = [name[:120] for name in history[:50] if isinstance(name, str) and name.strip()]
        except (OSError, ValueError):
            pass
        self.capture_owner = {}
        self.exam_vars = [tk.StringVar() for i in range(3)]
        self.overlay_flags = [tk.BooleanVar() for i in range(4)]
        self.custom = tk.StringVar()
        self.settings_window = None
        self.build()
        if config_warning:
            self.notice(config_warning, AMBER)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<F11>', lambda _: self.fullscreen())
        root.bind('<Escape>', lambda _: self.fullscreen(False) if self.full else None)
        root.bind('<F8>', lambda _: self.toggle_record())
        root.bind('<F9>', lambda _: self.take_photo())
        root.after(20, self.tick)

    def build(self):
        root = self.root
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', font=('TkDefaultFont', 10))
        style.configure('TButton', background='#293b4b', foreground=TEXT, bordercolor='#425765', padding=(12, 7))
        style.map('TButton', background=[('active', '#3b5161'), ('disabled', '#22313e')], foreground=[('disabled', '#8799a5')])
        style.configure('Record.TButton', background='#a5203d', foreground='#ffffff', padding=(18, 8))
        style.map('Record.TButton', background=[('active', '#bd2a49'), ('disabled', '#402a35')])
        style.configure('TCheckbutton', background=PANEL, foreground=TEXT)
        style.map('TCheckbutton', background=[('active', PANEL)], foreground=[('disabled', MUTED)])
        style.configure('TEntry', fieldbackground='#f7fafc', foreground='#16232e', padding=6)
        style.configure('TCombobox', fieldbackground='#f7fafc', foreground='#16232e', padding=6)
        style.map('TCombobox', fieldbackground=[('readonly', '#f7fafc')], foreground=[('readonly', '#16232e')])
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(1, weight=1)

        self.header = tk.Frame(root, bg=BG)
        self.header.grid(row=0, column=0, sticky='ew', padx=16, pady=(12, 10))
        paint(self.header, 'Equine Endoscopy', bg=BG, size=17, bold=True).pack(side='left')
        if self.demo:
            paint(self.header, 'DEMO MODE', bg=BG, fg=AMBER, bold=True).pack(side='left', padx=12)
        ttk.Button(self.header, text='Settings', command=self.settings).pack(side='right')
        ttk.Button(self.header, text='Local captures', command=self.open_captures).pack(side='right', padx=8)

        body = tk.Frame(root, bg=BG)
        body.grid(row=1, column=0, sticky='nsew', padx=16)
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.stage = tk.Canvas(body, bg=BLACK, highlightthickness=0, takefocus=False, width=320, height=240)
        self.stage.grid(row=0, column=0, sticky='nsew')
        self.image_id = self.stage.create_image(0, 0, anchor='center', state='hidden')
        self.placeholder = self.stage.create_text(0, 0, text='Waiting for camera', justify='center', fill=MUTED,
                                                 font=('TkDefaultFont', 13))
        self.stage.bind('<Double-Button-1>', lambda _: self.fullscreen())

        self.side = tk.Frame(body, bg=PANEL, padx=14, pady=14, width=280)
        self.side.grid(row=0, column=1, sticky='ns', padx=(12, 0))
        self.side.grid_columnconfigure(0, weight=1)
        paint(self.side, 'Exam details', size=13, bold=True).grid(row=0, column=0, sticky='w')
        self.new = ttk.Button(self.side, text='New exam', command=self.new_exam)
        self.new.grid(row=0, column=1, sticky='e')
        self.inputs = []
        for i, (title, variable) in enumerate(zip(('Owner name  •  required', 'Horse name', 'Patient ID'), self.exam_vars)):
            paint(self.side, title, fg=MUTED).grid(row=1+i*2, column=0, columnspan=2, sticky='w', pady=(8, 2))
            field = (ttk.Combobox(self.side, textvariable=variable, width=23) if i == 0
                     else ttk.Entry(self.side, textvariable=variable, width=24))
            field.grid(row=2+i*2, column=0, columnspan=2, sticky='ew')
            self.inputs.append(field)
        self.owner = self.inputs[0]
        self.owner.configure(values=self.owner_values)
        self.owner.bind('<<ComboboxSelected>>', self.select_owner)
        ttk.Separator(self.side).grid(row=7, column=0, columnspan=2, sticky='ew', pady=12)
        paint(self.side, 'Embed text', size=12, bold=True).grid(row=8, column=0, columnspan=2, sticky='w')
        paint(self.side, 'On saved media only. Live view stays clear.', fg=MUTED, wraplength=237, justify='left').grid(
            row=9, column=0, columnspan=2, sticky='w', pady=(3, 4))
        for i, (label, flag) in enumerate(zip(('Owner', 'Horse', 'Patient ID', 'Timestamp'), self.overlay_flags)):
            field = ttk.Checkbutton(self.side, text=label, variable=flag)
            field.grid(row=10+i//2, column=i%2, sticky='w', pady=2)
            self.inputs.append(field)
        paint(self.side, 'Custom text (optional)', fg=MUTED).grid(row=12, column=0, columnspan=2, sticky='w', pady=(7, 2))
        field = ttk.Entry(self.side, textvariable=self.custom, width=24)
        field.grid(row=13, column=0, columnspan=2, sticky='ew')
        self.inputs.append(field)

        controls = tk.Frame(root, bg=BG)
        controls.grid(row=2, column=0, sticky='ew', padx=16, pady=(9, 5))
        self.record = ttk.Button(controls, text='Start recording  (F8)', style='Record.TButton', command=self.toggle_record, width=21)
        self.record.pack(side='left')
        self.photo = ttk.Button(controls, text='Take photo  (F9)', command=self.take_photo)
        self.photo.pack(side='left', padx=8)
        self.full_button = ttk.Button(controls, text='Full screen  (F11)', command=self.fullscreen)
        self.full_button.pack(side='right')
        self.rec_badge = paint(controls, '●  NOT RECORDING', bg=BG, fg=AMBER, bold=True)
        self.rec_badge.pack(side='left', padx=(2, 10))
        self.owner_badge = paint(controls, 'OWNER REQUIRED', bg=BG, fg=AMBER, bold=True)
        self.owner_badge.pack(side='left')

        footer = tk.Frame(root, bg=PANEL, padx=10, pady=5)
        footer.grid(row=3, column=0, sticky='ew', padx=16, pady=(0, 8))
        footer.grid_columnconfigure(0, weight=1)
        self.camera_badge = paint(footer, 'Connecting…', fg=MUTED, anchor='w')
        self.camera_badge.grid(row=0, column=0, sticky='w')
        self.sync_label = paint(footer, 'Checking copy queue…', fg=MUTED, justify='left', anchor='w')
        self.sync_label.grid(row=1, column=0, sticky='ew')
        self.notice_label = paint(footer, 'Add an owner to start capturing.', fg=MUTED, justify='left', anchor='w')
        self.notice_label.grid(row=2, column=0, sticky='ew')
        footer.bind('<Configure>', lambda event: [label.configure(wraplength=max(300, event.width - 25))
                                                  for label in (self.sync_label, self.notice_label)])
        self.owner.focus_set()

    def exam(self):
        return Exam(*(v.get().strip()[:120] for v in self.exam_vars))

    def overlay(self):
        return Overlay(*(v.get() for v in self.overlay_flags), custom=self.custom.get().strip()[:160])

    def remember(self, name):
        if name and self.owner_values[:1] != [name]:
            self.owner_values = [name, *(old for old in self.owner_values if old != name)][:50]
            self.owner.configure(values=self.owner_values)
            try:
                write_json(self.owner_file, self.owner_values)
            except OSError:
                pass  # Recent owners are a convenience; the media is already saved.

    def notice(self, text, color=MUTED):
        self.notice_label.configure(text=text, fg=color)

    def select_owner(self, _event):
        for variable in self.exam_vars[1:]:
            variable.set('')
        self.custom.set('')
        self.inputs[1].focus_set()
        self.notice('Owner selected • confirm the horse and patient ID.')

    def new_exam(self):
        if self.recording or self.photo_busy:
            return
        for v in self.exam_vars:
            v.set('')
        self.custom.set('')
        self.notice('New exam • enter the owner name.')
        self.owner.focus_set()

    def capture_info(self):
        exam = self.exam()
        if not exam.owner:
            self.notice('No owner selected. Enter or select an owner to capture.', AMBER)
            if self.full:
                self.fullscreen(False)
            self.owner.focus_set()
            return None
        if self.settings_window is not None:
            self.notice('Close Settings before capturing.', AMBER)
            return None
        frame = self.camera.healthy()
        if frame is None:
            self.notice('The camera is not ready. Check the USB connection or choose a camera in Settings.', AMBER)
            return None
        return frame, exam, self.overlay()

    def toggle_record(self):
        if self.closing:
            return
        if self.recording:
            if not self.saving:
                self.saving = True
                self.recording.stop.set()
                self.notice('Finalizing and checking the local video…')
            return
        info = self.capture_info()
        if info:
            self.capture_owner['record'] = info[1].owner
            self.recording = Recording(self.library, self.camera, *info, self.config['codec'], self.events.put)
            self.notice('Opening the local video file…')

    def take_photo(self):
        if self.photo_busy or self.closing:
            return
        info = self.capture_info()
        if not info:
            return
        self.photo_busy = True
        self.capture_owner['photo'] = info[1].owner

        def work():
            try:
                path = save_photo(self.library, *info)
            except Exception as error:
                self.events.put(('photo_failed', str(error)))
            else:
                self.events.put(('photo_saved', path))
        threading.Thread(target=work, name='take-photo').start()

    def update_state(self, frame):
        have_owner = bool(self.exam_vars[0].get().strip())
        self.owner_badge.configure(text='OWNER REQUIRED' if not have_owner else 'OWNER SET', fg=AMBER if not have_owner else TEAL)
        if self.recording and self.record_start and not self.saving:
            elapsed = int(time.monotonic() - self.record_start)
            self.rec_badge.configure(text=f'●  REC  {elapsed//3600:02}:{elapsed//60%60:02}:{elapsed%60:02}', fg=RED)
        elif self.recording:
            self.rec_badge.configure(text='SAVING VIDEO…' if self.saving else 'STARTING…', fg=AMBER)
        else:
            self.rec_badge.configure(text='●  NOT RECORDING', fg=AMBER)
        self.record.configure(text='Stop recording  (F8)' if self.recording else 'Start recording  (F8)')
        self.record.state(['disabled' if self.saving or self.closing or (not self.recording and frame is None) else '!disabled'])
        self.photo.state(['disabled' if self.photo_busy or frame is None or self.closing else '!disabled'])
        for field in (*self.inputs, self.new):
            field.state(['disabled' if self.recording or self.photo_busy or self.closing else '!disabled'])
        self.camera_badge.configure(text=(self.camera.status if frame is not None or self.camera.latest is None
                                           else 'Camera feed stalled • check USB'), fg=TEAL if frame is not None else AMBER)

    def paint_frame(self, frame):
        width, height = self.stage.winfo_width(), self.stage.winfo_height()
        if frame is self.last_frame and (width, height) == self.last_size:
            return
        self.last_frame, self.last_size = frame, (width, height)
        self.stage.coords(self.image_id, width // 2, height // 2)
        self.stage.coords(self.placeholder, width // 2, height // 2)
        if frame is None:
            self.stage.itemconfigure(self.image_id, state='hidden')
            self.stage.itemconfigure(self.placeholder, state='normal', text='No live picture\nCheck the USB connection or open Settings')
            return
        pixels = frame.pixels
        h, w = pixels.shape[:2]
        scale = min(width / w, height / h)
        size = (max(1, int(w * scale)), max(1, int(h * scale)))
        if size != (w, h):
            pixels = cv2.resize(pixels, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_NEAREST)
        self.tk_image = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB)))
        self.stage.itemconfigure(self.image_id, image=self.tk_image, state='normal')
        self.stage.itemconfigure(self.placeholder, state='hidden')

    def tick(self):
        while True:
            try:
                event, *data = self.events.get_nowait()
            except queue.Empty:
                break
            if event == 'sync':
                status = 'Demo files stay on this PC' if self.demo else data[0]
                self.sync_label.configure(text=status, fg=AMBER if ('paused' in status or 'unavailable' in status) else MUTED)
            elif event == 'record_started':
                self.record_start = data[0]
                if not self.saving:
                    self.notice('Recording to this PC • network connection not required.', TEAL)
            elif event.endswith('_saved') or event.endswith('_failed'):
                if event.startswith('record_'):
                    self.recording = self.record_start = None
                    self.saving = False
                else:
                    self.photo_busy = False
                owner = self.capture_owner.pop(event.split('_', 1)[0], None)
                if event.endswith('_saved'):
                    self.remember(owner)
                    self.last_saved = data[0]
                    warning = data[1] if len(data) > 1 else None
                    self.notice(f'{warning + " " if warning else ""}Saved locally: {data[0].name}', AMBER if warning else TEAL)
                    self.sync.wake.set()
                    if warning and self.closing:
                        self.closing = False
                else:
                    self.closing = False
                    kind = 'Video' if event.startswith('record_') else 'Photo'
                    self.notice(f'{kind} not saved • {data[0]}', RED)
        if self.closing and not self.recording and not self.photo_busy:
            self.finish_close()
            return
        frame = self.camera.healthy()
        self.paint_frame(frame)
        self.update_state(frame)
        self.root.after(28, self.tick)

    def fullscreen(self, value=None):
        self.full = not self.full if value is None else value
        self.root.attributes('-fullscreen', self.full)
        if self.full:
            self.header.grid_remove()
            self.side.grid_remove()
        else:
            self.header.grid()
            self.side.grid()
        self.full_button.configure(text='Exit full screen  (Esc)' if self.full else 'Full screen  (F11)')

    def open_captures(self):
        folder = self.last_saved.parent if self.last_saved else self.library.media
        try:
            if os.name == 'nt':
                os.startfile(folder)
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(folder)])
        except OSError as error:
            self.notice(f'Could not open {folder}: {error}', AMBER)

    def close(self):
        if self.closing:
            return
        if self.recording and not messagebox.askyesno('Recording in progress', 'Stop and save the video before closing?', parent=self.root):
            return
        self.closing = True
        if self.recording:
            self.saving = True
            self.recording.stop.set()
        elif not self.photo_busy:
            self.finish_close()

    def finish_close(self):
        self.camera.stop.set()
        self.root.destroy()

    def settings(self):
        if self.recording or self.photo_busy or self.closing:
            self.notice('Wait until the capture is saved to change Settings.', AMBER)
            return
        if self.settings_window:
            self.settings_window.lift()
            return
        win = self.settings_window = tk.Toplevel(self.root)
        win.title('Equine Endoscopy • Settings')
        win.transient(self.root)
        win.grab_set()
        win.configure(bg=PANEL, padx=18, pady=15)
        win.grid_columnconfigure(0, weight=1)
        camera = tk.StringVar(value=str(self.config['camera']))
        backend = tk.StringVar(value=self.config['backend'])
        size = tk.StringVar(value=self.config['size'])
        codec = tk.StringVar(value=next(name for name, key in CODECS.items() if key == self.config['codec']))
        destination = tk.StringVar(value=self.config['destination'])
        confirm = tk.BooleanVar(value=False)
        paint(win, 'Camera and storage', size=15, bold=True).grid(row=0, column=0, columnspan=2, sticky='w')
        fields = [('Camera number (try 1 or 2 if you see the built-in webcam)', camera, tuple(map(str, range(16))))]
        if os.name == 'nt':
            fields.append(('Windows camera driver', backend, BACKENDS))
        fields.extend((('Requested resolution', size, SIZES), ('Video format', codec, tuple(CODECS))))
        row = 1
        for label, variable, values in fields:
            paint(win, label, fg=MUTED).grid(row=row, column=0, columnspan=2, sticky='w', pady=(7, 2))
            ttk.Combobox(win, textvariable=variable, values=values, state='readonly').grid(
                row=row + 1, column=0, columnspan=2, sticky='ew')
            row += 2
        paint(win, 'Network destination (optional)', bold=True).grid(row=row, column=0, sticky='w', pady=(14, 2))
        share_field = ttk.Entry(win, textvariable=destination, width=48)
        share_field.grid(row=row + 1, column=0, sticky='ew')

        def browse():
            path = filedialog.askdirectory(parent=win, mustexist=True)
            if path:
                destination.set(path)
        share_browse = ttk.Button(win, text='Browse…', command=browse)
        share_browse.grid(row=row + 1, column=1, padx=(6, 0))
        share_confirm = ttk.Checkbutton(win, text='Enable this folder for network copies', variable=confirm)
        share_confirm.grid(row=row + 2, column=0, columnspan=2, sticky='w', pady=(4, 0))
        text = ('Demo captures cannot be copied to a share.' if self.demo else
                'Use an existing mounted folder or network path. Tick Enable on first setup while it is reachable. '
                'All files still waiting will be copied here; local originals are kept.')
        paint(win, text, fg=MUTED, wraplength=425, justify='left').grid(
            row=row + 3, column=0, columnspan=2, sticky='w', pady=(3, 5))
        paint(win, f'Local library: {self.library.root}', fg=MUTED, wraplength=425, justify='left').grid(
            row=row + 4, column=0, columnspan=2, sticky='w', pady=(5, 10))
        if self.demo:
            for item in (share_field, share_browse, share_confirm):
                item.state(['disabled'])

        def dismiss():
            self.settings_window = None
            win.destroy()
        def apply():
            target = '' if self.demo else destination.get().strip()
            if target and not Path(target).is_absolute():
                messagebox.showwarning('Choose an absolute share path', r'For example S:\Endoscopy or \\server\records\Endoscopy.', parent=win)
                return
            config = dict(camera=int(camera.get()), backend=backend.get(), size=size.get(), codec=CODECS[codec.get()], destination=target)
            try:
                write_json(self.config_file, config)
            except OSError as error:
                messagebox.showerror('Settings were not saved', str(error), parent=win)
                return
            if any(config[k] != self.config[k] for k in ('camera', 'backend', 'size')):
                self.camera.configure(config['camera'], config['backend'], config['size'])
            self.config = config
            self.sync.configure(target, confirm.get() and not self.demo)
            self.notice('Settings saved. Check the share status below for the connection result.')
            dismiss()
        ttk.Button(win, text='Cancel', command=dismiss).grid(row=row + 5, column=0, sticky='e', padx=(0, 7))
        ttk.Button(win, text='Save settings', command=apply).grid(row=row + 5, column=1, sticky='e')
        win.protocol('WM_DELETE_WINDOW', dismiss)
        win.bind('<Escape>', lambda _event: dismiss())
