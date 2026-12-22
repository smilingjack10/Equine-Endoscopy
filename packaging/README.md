# Equine Endoscopy release builds

Windows, Linux, and macOS are distributed as native PyInstaller **onedir** bundles from the project-root `main.py`. Onedir launches from its installed/extracted files, without the one-file bootloader's unpacking step. Each bundle includes Python, Tcl/Tk, NumPy, Pillow, and headless OpenCV with FFmpeg support. Build each release on its target operating system and CPU architecture; these scripts do not cross-compile.

## Build on a Windows machine

Install [CPython 3.12 for Windows x64](https://www.python.org/downloads/windows/) with **Tcl/Tk** and the Python launcher enabled. Use Windows 10 or 11 x64 and a local checkout with a reasonably short path (e.g., `C:\src\EndoscopyProgram`). Open PowerShell in the project root and run:

```powershell
py -3.12 .\packaging\build_windows.py --version 0.1.0
```

If the launcher is not installed, use the full path to your x64 CPython 3.12 `python.exe` in place of `py -3.12`. The script creates a temporary, isolated build environment under `packaging\build`, installs the pinned Windows wheels, freezes the app, and checks the architecture and presence of Tcl/Tk, NumPy, Pillow and OpenCV. A build needs access to PyPI; running the built application does not need Python or pip installed.

Outputs under `packaging\dist`:

- `Equine Endoscopy\Equine Endoscopy.exe` and its `_internal` directory.
- `Equine-Endoscopy-0.1.0-windows-x64.zip` — the complete portable release.
- `Equine-Endoscopy-0.1.0-windows-x64-SHA256.txt` — SHA-256 for the release archive and, when built, the installer.

Extract the **whole ZIP** before launching `Equine Endoscopy.exe`. Do not move the `.exe` on its own or delete `_internal`.

### Optional per-user installer

Install [Inno Setup 6.3 or newer](https://jrsoftware.org/isinfo.php) and run:

```powershell
py -3.12 .\packaging\build_windows.py --version 0.1.0 --installer
```

If `ISCC.exe` is not detected, append `--iscc 'C:\path\to\ISCC.exe'`. This also produces `Equine-Endoscopy-0.1.0-windows-x64-setup.exe`. By default the installer installs in `%LOCALAPPDATA%\Programs\Equine Endoscopy`, creates a Start menu shortcut for the current user, and registers an uninstaller; it does not request administrator rights. It does not install Python or any machine-wide prerequisites. If running a rebuild for the same version, share only the files listed in the new SHA-256 manifest; the output folder can also contain files from prior builds.

## Before publishing

Follow [the Windows install and smoke-test checklist](INSTALL-WINDOWS.md) on a clean Windows x64 machine without Python before distributing the build.

Inspect the bundled notices and any applicable license obligations before publishing. Outputs are unsigned by default; Windows SmartScreen may warn. For public releases consider signing the application and installer, then regenerate SHA-256 checksums.

If the application gains bundled resources or dynamic imports, list them in `equine_endoscopy.spec`. For build issues, rerun from a short local path and capture the full PyInstaller output. To verify a received archive:

```powershell
Get-FileHash .\packaging\dist\Equine-Endoscopy-0.1.0-windows-x64.zip -Algorithm SHA256
```

## Build environment status

The Linux/WSL workspace has no usable native Windows interop or Wine; Linux PyInstaller cannot produce a supported Windows x64 bundle. No Windows binary was built or launch-tested there. Run the same command on a Windows x64 workstation or hosted Windows x64 runner and upload the resulting ZIP (and optional installer) from `packaging\dist`.

## Linux and macOS

Use CPython 3.12 with Tcl/Tk on the native build machine and run:

```sh
python3.12 packaging/build_native.py --version 0.1.0
```

The script builds an isolated environment from `requirements-native.txt` and creates a checksum. Linux produces `Equine-Endoscopy-<version>-linux-<architecture>.tar.gz`; macOS produces `Equine-Endoscopy-<version>-macos-<architecture>.zip` containing an `.app` bundle. macOS packaging uses the system `ditto` tool to preserve bundle metadata and includes a camera-usage privacy description. Packages are unsigned and, on macOS, not notarized. The app does not install camera drivers or system dependencies.

For the Dell Latitude 5540, Ubuntu 26.04 LTS 64-bit is the recommended Linux desktop; if the laptop is an older Latitude E5540, use Xubuntu 26.04 LTS for a lighter desktop. Build the Linux release on Ubuntu 24.04 or an older supported baseline, then test on the target system. Install, hardware compatibility, smoke-test, and data-location instructions are in [INSTALL-LINUX-MAC.md](INSTALL-LINUX-MAC.md). Linux and macOS builds have not been produced or hardware-tested in this workspace.

## Publishing a GitHub Release

Push a version tag such as `v0.1.0` to trigger [the release workflow](../.github/workflows/release.yml). It builds native Windows x64, Linux x86_64, and macOS bundles on GitHub-hosted runners, then creates the GitHub Release with each archive and its SHA-256 manifest attached. The automated macOS archive targets Intel x86_64; Apple silicon can run it with Rosetta 2. To produce an Apple-silicon-native archive, run the native builder on an arm64 Mac.
