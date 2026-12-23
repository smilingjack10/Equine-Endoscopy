# Native Linux or macOS onedir build; cross-compile from neither platform.
from pathlib import Path
import sys

from PyInstaller.utils.hooks import copy_metadata

if sys.platform not in ('linux', 'darwin'):
    raise SystemExit('Build this spec natively on Linux or macOS.')

packaging_dir = Path(SPECPATH).resolve()
repo = packaging_dir.parent
datas = []
for distribution in ('numpy', 'opencv-python-headless', 'Pillow'):
    datas += copy_metadata(distribution)

a = Analysis(
    [str(repo / 'main.py')],
    pathex=[str(repo)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        'tkinter',
        'cv2',
        'numpy',
        'PIL.ImageTk',
        'PIL._imagingtk',
        'PIL._tkinter_finder',
    ],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Equine Endoscopy',
    console=False,
    upx=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name='Equine Endoscopy',
)

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='Equine Endoscopy.app',
        bundle_identifier='org.equineendoscopy.desktop',
        info_plist={
            'NSCameraUsageDescription': (
                'Equine Endoscopy uses the camera interface to preview and record images '
                'from your USB endoscope.'
            ),
        },
    )
