# PyInstaller spec for the Windows x64 onedir build.
from pathlib import Path
import sys

from PyInstaller.utils.hooks import copy_metadata

if sys.platform != 'win32' or sys.maxsize <= 2**32:
    raise SystemExit('Build this spec under 64-bit Windows Python, not Linux/WSL.')

packaging_dir = Path(SPECPATH).resolve()
repo = packaging_dir.parent
icon = packaging_dir / 'equine-endoscopy.ico'
datas = [(str(icon), '.')]
for distribution in ('numpy', 'opencv-python-headless', 'Pillow'):
    datas += copy_metadata(distribution)
python_license = Path(sys.base_prefix) / 'LICENSE.txt'
if python_license.is_file():
    datas.append((str(python_license), 'licenses/python'))

# Standard hooks include Tcl/Tk, NumPy, Pillow, and OpenCV's FFmpeg DLL.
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
    icon=str(icon),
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
