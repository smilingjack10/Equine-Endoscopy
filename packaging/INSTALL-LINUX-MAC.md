# Equine Endoscopy on Linux and macOS

The Linux and macOS releases are native PyInstaller bundles. Build each release on its target operating system; PyInstaller does not cross-compile between Windows, Linux, and macOS. A release archive includes the Python runtime and dependencies, but camera hardware and system drivers remain the operating system's responsibility.

## Linux

For the Latitude 5540, use Ubuntu 26.04 LTS Desktop. If the machine is actually the older **Latitude E5540**, Xubuntu 26.04 LTS is a lighter alternative. Both use the `linux-x86_64` archive on an Intel/AMD 64-bit installation. Linux packages must be built on Ubuntu 24.04 or another distribution with an equal-or-older glibc than the computers they will run on; packages built on a newer Linux release may not run on older releases.

### Install Ubuntu on a Latitude 5540

1. Back up the laptop first, including its recovery key if Windows device encryption/BitLocker is enabled. Installing with **Erase disk** deletes the existing operating system and files.
2. Download the Ubuntu 26.04 LTS Desktop image from [ubuntu.com/download/desktop](https://ubuntu.com/download/desktop). If installing Xubuntu on an E5540, use its official [download page](https://xubuntu.org/download/). On another computer, use [Rufus](https://rufus.ie/) or an equivalent trusted tool to write the image to an 8 GB or larger USB drive.
3. Connect the laptop to power, insert the USB, turn it on, and tap **F12** at the Dell logo to open the one-time boot menu. Select the UEFI USB device.
4. Choose **Try Ubuntu** before installing. Check Wi-Fi, display scaling, keyboard/touchpad, and whether Linux detects the USB endoscope. If you already have the Linux app bundle, launch it from the live session and confirm its preview. Do not erase the existing system until the hardware you need works.
5. Start **Install Ubuntu**. Choose the normal interactive install and accept the standard updates and third-party driver options offered by the installer. On the disk layout page, select **Erase disk and install Ubuntu** only if you intend this to be a Linux-only laptop and your backup is complete. Otherwise, stop and choose a dual-boot plan that preserves your existing system.
6. Finish setup, remove the USB when prompted, sign in, and install the available Ubuntu updates. Then download and extract the matching `linux-x86_64` app archive and launch it using the commands above.

Keep the firmware boot mode and storage settings at their defaults unless Dell's model-specific documentation or IT support tells you otherwise. Latitude 5540 configurations vary, so validate the actual laptop and scope before installing over Windows or using it for clinical work.

1. Download `Equine-Endoscopy-<version>-linux-x86_64.tar.gz` and its matching SHA-256 manifest from a trusted release.
2. Verify the archive if required by your IT policy:

   ```sh
   sha256sum -c Equine-Endoscopy-<version>-linux-x86_64-SHA256.txt
   ```

3. Extract the complete archive and launch the executable:

   ```sh
   tar -xzf Equine-Endoscopy-<version>-linux-x86_64.tar.gz
   cd "Equine Endoscopy"
   ./Equine\ Endoscopy
   ```

If the camera is unavailable, confirm that it is detected by Linux and that your logged-in user can access it. Most USB endoscopes that expose a standard UVC webcam interface work with Linux's V4L2 camera backend; proprietary capture devices may need a vendor Linux driver. Test live preview and a sample recording with the exact scope before relying on it clinically.

## Build a Linux release

Use CPython 3.12 with Tk installed on the Linux build computer. Ubuntu 24.04 provides CPython 3.12 packages and is a good build baseline for archives that should run on newer Ubuntu releases. Install the build prerequisites and run from the project root:

```sh
sudo apt update
sudo apt install python3.12 python3.12-venv python3-tk xvfb
python3.12 packaging/build_native.py --version 0.1.0
```

The script creates an isolated build environment and writes the archive and checksum under `packaging/dist`. Build on the oldest Linux release you intend to support, and test the archive on a clean target installation.

## macOS

The automated release is an Intel x86_64 `.zip` containing an `.app` bundle and its install guide; Apple silicon can run it with Rosetta 2. For a native Apple-silicon build, use an arm64 Mac with CPython 3.12 and Tcl/Tk, then run `python3.12 packaging/build_native.py --version 0.1.0` from the project root. The bundle is unsigned and not notarized; macOS may require your organization's approved process to open it.

On first launch, grant camera access when macOS prompts. Confirm camera permission and the intended USB device in **System Settings → Privacy & Security → Camera**. Test the exact camera, recording format, and a long recording before clinical use.

## Run from source

Install CPython 3.12, Tk, and the dependencies in the project-root `requirements.txt`, then run `python3.12 main.py`. Use `python3.12 main.py --demo` to check the interface without connecting a camera; demo mode uses a separate local library and does not test camera hardware or network copying.

Captures are stored under the platform's user data folder: `~/.local/share/Equine Endoscopy` on Linux by default, or `~/Library/Application Support/Equine Endoscopy` on macOS. On Linux, an absolute `XDG_DATA_HOME` overrides the default.

## Smoke test

- Launch the program and confirm that the window opens.
- Connect the intended USB endoscope and verify the live preview shows that device.
- Save a PNG, record a short FFV1 AVI, then play the AVI in a player with FFV1 support (such as VLC). Also test the optional MP4 format if it will be used.
- If network copying is configured, test it with an approved test destination, including the offline queue and reconnect behavior.
- Keep a separate backup of captures. The application stores files locally and does not encrypt them.
