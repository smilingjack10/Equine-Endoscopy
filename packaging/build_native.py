"""Build a native Linux or macOS Equine Endoscopy portable release."""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP = 'Equine Endoscopy'
GUIDE = HERE / 'INSTALL-LINUX-MAC.md'


def target():
    machine = platform.machine().lower()
    architectures = {'amd64': 'x86_64', 'x86_64': 'x86_64', 'arm64': 'arm64', 'aarch64': 'arm64'}
    architecture = architectures.get(machine)
    if not architecture:
        raise ValueError(f'Unsupported build architecture: {machine}')
    if sys.platform == 'linux':
        return f'linux-{architecture}', 'tar.gz'
    if sys.platform == 'darwin':
        return f'macos-{architecture}', 'zip'
    raise ValueError('Run this builder natively on Linux or macOS.')


def build(args):
    target_name, archive_format = target()
    if sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 12):
        raise ValueError('Use CPython 3.12 with Tcl/Tk enabled.')
    if not (ROOT / 'main.py').is_file():
        raise ValueError(f'Application entry point is missing: {ROOT / "main.py"}')
    if not GUIDE.is_file():
        raise ValueError(f'Install guide is missing: {GUIDE}')

    stem = f'Equine-Endoscopy-{args.version}-{target_name}'
    work = HERE / 'build'
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f'{target_name}-', dir=work) as directory:
        stage = Path(directory)
        env = {
            **os.environ,
            'PYINSTALLER_CONFIG_DIR': str(stage / 'pyinstaller-cache'),
        }
        for name in ('PYTHONHOME', 'PYTHONPATH', 'TCL_LIBRARY', 'TK_LIBRARY'):
            env.pop(name, None)

        def run(*command):
            subprocess.run(command, cwd=ROOT, env=env, check=True)

        venv_dir = stage / 'venv'
        run(sys.executable, '-I', '-m', 'venv', str(venv_dir))
        python = venv_dir / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        run(str(python), '-I', '-c',
            'import tkinter; print("Tcl", tkinter.Tcl().eval("info patchlevel"), flush=True)')
        run(str(python), '-I', '-m', 'pip', '--isolated', 'install', '--no-cache-dir',
            '--disable-pip-version-check', '--only-binary=:all:', '-r',
            str(HERE / 'requirements-native.txt'))
        run(str(python), '-I', '-m', 'PyInstaller', '--noconfirm', '--clean',
            '--distpath', str(stage), '--workpath', str(stage / 'freeze'),
            str(HERE / 'equine_endoscopy_native.spec'))

        bundle = stage / (f'{APP}.app' if sys.platform == 'darwin' else APP)
        if not bundle.exists():
            raise ValueError(f'PyInstaller bundle was not created: {bundle}')
        if sys.platform == 'linux':
            xvfb_run = shutil.which('xvfb-run')
            if not xvfb_run:
                raise ValueError('Install xvfb to run the bundled Tk image-bridge smoke test.')
            subprocess.run(
                [xvfb_run, '--auto-servernum', str(bundle / APP), '--tk-smoke-test'],
                cwd=ROOT,
                env=env,
                check=True,
            )
        if sys.platform == 'darwin':
            resources = bundle / 'Contents' / 'Resources'
            resources.mkdir(exist_ok=True)
            shutil.copyfile(GUIDE, resources / GUIDE.name)
        else:
            shutil.copyfile(GUIDE, bundle / GUIDE.name)

        dist = HERE / 'dist'
        dist.mkdir(exist_ok=True)
        archive = stage / f'{stem}.{archive_format}'
        if archive_format == 'tar.gz':
            with tarfile.open(archive, 'w:gz') as output:
                output.add(bundle, arcname=bundle.name)
        else:
            subprocess.run(
                ['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', str(bundle), str(archive)],
                cwd=ROOT,
                env=env,
                check=True,
            )
        if not archive.is_file():
            raise ValueError(f'Release archive was not created: {archive}')
        checksum = stage / f'{stem}-SHA256.txt'
        with archive.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        checksum.write_text(f'{digest}  {archive.name}\n', encoding='ascii', newline='\n')
        archive.replace(dist / archive.name)
        checksum.replace(dist / checksum.name)
        print(f'Output: {dist / archive.name}')
        print(f'Output: {dist / checksum.name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', default='0.1.0', help='release version, e.g. 1.2.3 (default: %(default)s)')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}', args.version) or any(
        int(part) > 65535 for part in args.version.split('.')
    ):
        parser.error('--version must be three numeric components, each between 0 and 65535')
    try:
        build(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Native packaging failed: {error}\n')


if __name__ == '__main__':
    main()
