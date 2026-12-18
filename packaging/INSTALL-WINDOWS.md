# Equine Endoscopy: install and smoke-test on Windows x64

Use a Windows 10/11 x64 standard-user account. You do not need Python, pip or administrator rights. For a release test, use a clean PC without Python installed and a scope or USB webcam pointed at a non-sensitive test target. The portable ZIP and optional installer are alternative ways to run the same app.

## Portable ZIP

1. Download `Equine-Endoscopy-<version>-windows-x64.zip` and its SHA-256 manifest from the release you trust. If verifying the download, run `Get-FileHash 'C:\path\to\release.zip' -Algorithm SHA256` in PowerShell and compare the result with the manifest entry for that ZIP.
2. Right-click the ZIP in File Explorer, choose **Extract All**, and extract to a location you can write to, preferably one with a space in the path for testing.
3. Inside the extracted `Equine Endoscopy` folder, double-click `Equine Endoscopy.exe`. Do not run it from within the ZIP or move the `.exe` away from its `_internal` directory.

## Optional per-user installer

1. Run `Equine-Endoscopy-<version>-windows-x64-setup.exe` as the current user, not as administrator. The default destination is `%LOCALAPPDATA%\Programs\Equine Endoscopy`.
2. Launch **Equine Endoscopy** from the Start menu. To remove it, use **Settings → Apps → Installed apps** (on Windows 10, **Apps & features**). Verify the shortcut is removed. Keep a separate backup of your recordings before any uninstall or upgrade.

Unsigned builds may trigger SmartScreen. Verify the origin and checksum, and follow your organization's policy; do not disable Windows security controls.

## Smoke test

- **Launch:** The GUI opens without a separate console window or missing-DLL message. Close and reopen it normally.
- **Live preview:** Connect the intended USB endoscope (or a test webcam), select its camera number in **Settings**, and confirm that the preview is from the right device. If the device is not visible, check Windows camera privacy settings and close other applications using it. For a synthetic feed without a camera, run `& '.\Equine Endoscopy.exe' --demo` in PowerShell from the app folder. Demo uses a separate local library and cannot test network copying or hardware compatibility. The app does not accept video files as inputs.
- **Local recording and snapshots:** With the optional share unset, enter a fictional owner and other test exam details. Start recording (**F8**), take a photo during recording (**F9**), then stop (**F8**). Look for **Saved locally** and open **Local captures**. Confirm that the `.avi` plays in an approved player supporting the selected codec (e.g., VLC for FFV1), and that the `.png` opens. Take two additional photos with **Embed text** off and on and confirm that only the latter contains the selected test details. On Windows, normal captures are under `%LOCALAPPDATA%\Equine Endoscopy\Captures`.
- **Optional share and offline retry:** In the normal app, not demo, enable an existing approved test share in **Settings** while it is reachable and confirm **Share ready**. Make the test share temporarily unreachable without changing its configured path. Record and take a photo; confirm that both save locally and are queued. Reopen the app while the share is still unavailable to verify that the queue persists. Restore access and keep the app open; verify that the files copy automatically (normally within about 15 seconds, plus copy time), the queue clears, and the local originals remain.
- **Installer only:** Confirm installation succeeds without elevation, the Start menu entry launches the app, and uninstall removes the app and shortcut. Check that recordings saved outside the application directory remain accessible.

If testing fails, report the Windows version and edition, app version, ZIP versus installer, operation that failed, and any exact error text. Windows N editions may require Microsoft's Media Feature Pack for some OpenCV video functions. Capture hardware may need an approved vendor driver; neither package installs drivers.
