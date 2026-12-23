"""Build the Equine Endoscopy portable Windows x64 bundle and optional installer."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP = 'Equine Endoscopy'
EXE = f'{APP}.exe'


def require_x64_pe(path):
    """Check the executable or library machine type without loading it."""
    with path.open('rb') as stream:
        if stream.read(2) == b'MZ':
            stream.seek(0x3C)
            offset = stream.read(4)
            if len(offset) == 4:
                stream.seek(struct.unpack('<I', offset)[0])
                if stream.read(6) == b'PE\0\0\x64\x86':
                    return
    raise ValueError(f'Not an x64 Windows executable or library: {path}')


def locate_iscc(explicit):
    if explicit:
        path = explicit.resolve()
        if path.is_file():
            return path
        raise ValueError(f'ISCC.exe not found at {path}')
    command = shutil.which('ISCC.exe')
    if command:
        return Path(command).resolve()
    for variable, relative in (
        ('LOCALAPPDATA', 'Programs/Inno Setup 6/ISCC.exe'),
        ('ProgramFiles(x86)', 'Inno Setup 6/ISCC.exe'),
        ('ProgramFiles', 'Inno Setup 6/ISCC.exe'),
    ):
        if base := os.environ.get(variable):
            path = Path(base) / relative
            if path.is_file():
                return path
    raise ValueError('Install Inno Setup 6.3+ or pass --iscc "C:\\path\\to\\ISCC.exe".')


def verify_onedir(bundle):
    require_x64_pe(bundle / EXE)
    internal = bundle / '_internal'
    for relative in ('base_library.zip', '_tcl_data/init.tcl', '_tk_data/tk.tcl',
                     'equine-endoscopy.ico'):
        if not (internal / relative).is_file():
            raise ValueError(f'Missing PyInstaller bundle file: _internal/{relative}')
    for pattern in ('python312.dll', '_tkinter.pyd', 'tcl*.dll', 'tk*.dll',
                    'cv2/cv2*.pyd', '**/opencv_videoio_ffmpeg*.dll',
                    'numpy/**/_multiarray_umath*.pyd', 'PIL/_imaging.*.pyd',
                    'PIL/_imagingtk*.pyd'):
        matches = sorted(internal.glob(pattern))
        if not matches:
            raise ValueError(f'Missing PyInstaller bundle component: _internal/{pattern}')
        for match in matches:
            require_x64_pe(match)


def zip_bundle(bundle, archive):
    # Keep the application directory at the archive root, next to no loose files.
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as output:
        for path in sorted(bundle.rglob('*')):
            if path.is_file():
                output.write(path, path.relative_to(bundle.parent).as_posix())


def publish(stage, dist, bundle, deliverables, stem):
    checksums = stage / f'{stem}-SHA256.txt'
    with checksums.open('w', encoding='ascii', newline='\n') as output:
        for path in deliverables:
            with path.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            output.write(f'{digest}  {path.name}\n')
    dist.mkdir(exist_ok=True)
    prior_bundle = dist / bundle.name
    if prior_bundle.exists():
        shutil.rmtree(prior_bundle)
    bundle.replace(prior_bundle)
    print(f'Application: {prior_bundle / EXE}')
    for path in [*deliverables, checksums]:
        target = dist / path.name
        path.replace(target)
        print(f'Output: {target}')


def build(args):
    if sys.platform != 'win32':
        raise ValueError('Run on native Windows with CPython 3.12 x64; Linux/WSL PyInstaller cannot build Windows executables.')
    if sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 12):
        raise ValueError('Use CPython 3.12 x64 from python.org with Tcl/Tk enabled.')
    require_x64_pe(Path(sys.executable))
    if not (ROOT / 'main.py').is_file():
        raise ValueError(f'Application entry point is missing: {ROOT / "main.py"}')
    iscc = locate_iscc(args.iscc) if args.installer else None

    work = HERE / 'build'
    work.mkdir(exist_ok=True)
    stem = f'Equine-Endoscopy-{args.version}-windows-x64'
    with tempfile.TemporaryDirectory(prefix='win-x64-', dir=work) as directory:
        stage = Path(directory)
        scratch = stage / 'tmp'
        scratch.mkdir()
        env = {
            **os.environ,
            'TEMP': str(scratch),
            'TMP': str(scratch),
            'TMPDIR': str(scratch),
            'PYINSTALLER_CONFIG_DIR': str(stage / 'pyinstaller-cache'),
        }
        # Prevent another environment's settings from leaking into the freeze.
        for name in ('PYTHONHOME', 'PYTHONPATH', 'TCL_LIBRARY', 'TK_LIBRARY'):
            env.pop(name, None)

        def run(*command):
            subprocess.run(command, cwd=ROOT, env=env, check=True)

        # Invoke venv as a child so ensurepip uses the staging temp directory too.
        venv_dir = stage / 'venv'
        run(sys.executable, '-I', '-m', 'venv', str(venv_dir))
        python = venv_dir / 'Scripts' / 'python.exe'
        run(str(python), '-I', '-c', 'import tkinter; print("Tcl", tkinter.Tcl().eval("info patchlevel"), flush=True)')
        run(str(python), '-I', '-m', 'pip', '--isolated', 'install', '--no-cache-dir',
            '--disable-pip-version-check', '--only-binary=:all:', '-r', str(HERE / 'requirements-windows.txt'))
        run(str(python), '-I', '-m', 'PyInstaller', '--noconfirm', '--clean',
            '--distpath', str(stage), '--workpath', str(stage / 'freeze'), str(HERE / 'equine_endoscopy.spec'))

        bundle = stage / APP
        verify_onedir(bundle)
        subprocess.run([str(bundle / EXE), '--tk-smoke-test'], cwd=bundle, env=env, check=True)
        shutil.copyfile(HERE / 'INSTALL-WINDOWS.md', bundle / 'INSTALL-WINDOWS.md')
        archive = stage / f'{stem}.zip'
        zip_bundle(bundle, archive)
        deliverables = [archive]
        if iscc:
            run(str(iscc), '/Qp', f'/DAppVersion={args.version}', f'/DBundleDir={bundle}',
                f'/O{stage}', f'/F{stem}-setup', str(HERE / 'equine_endoscopy.iss'))
            installer = stage / f'{stem}-setup.exe'
            if not installer.is_file():
                raise ValueError(f'Installer not created: {installer}')
            deliverables.append(installer)
        publish(stage, HERE / 'dist', bundle, deliverables, stem)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', default='0.1.0', help='release version, e.g. 1.2.3 (default: %(default)s)')
    parser.add_argument('--installer', action='store_true', help='also build the optional per-user Inno Setup installer')
    parser.add_argument('--iscc', type=Path, help='custom ISCC.exe path; requires --installer')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}', args.version) or any(
        int(part) > 65535 for part in args.version.split('.')
    ):
        parser.error('--version must be three numeric components, each between 0 and 65535')
    if args.iscc and not args.installer:
        parser.error('--iscc requires --installer')
    try:
        build(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Windows packaging failed: {error}\n')


if __name__ == '__main__':
    main()
