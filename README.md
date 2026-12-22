# Equine Endoscopy
Desktop capture for the Tele-View Equine USB Veterinary Endoscope and Gastroscope, using its standard webcam interface. Native Windows, Linux, and macOS builds are supported. No cloud service or network connection is required to capture.

## For clinicians

1. Connect the USB endoscope and open **Equine Endoscopy**. Check that the live image is from the scope, not the PC's webcam. If needed, open **Settings** and try another camera number. This only changes the app's camera selection; it does not configure the scope itself.
2. Enter the **owner name** or choose a recent owner from the dropdown. Add **horse name** and **patient ID** if available. Always confirm all three fields before capturing. **New exam** clears the fields and custom text. The app starts with an empty exam; it does not auto-select the previous owner.
3. Leave **Embed text** unchecked for a clean saved image, or choose any combination of owner, horse, patient ID, timestamp, and custom text. The text is permanently embedded in the lower-left of that saved file. It isn't shown over the live image. Set it before recording; the exam details and text choices are locked during recording.
4. Use **Start recording / Stop recording** (**F8**) or **Take photo** (**F9**). You can take photos during recording. Look for the red **REC** timer when recording and the **Saved locally** message afterward. The app prevents capture without an owner. Use **F11** or double-click the picture for full screen; **Esc** exits. The warnings stay below, not over, the preview.
5. **Local captures** opens the most recent capture's folder, or the library if you have not saved anything in this session. For FFV1 playback, use an approved player with FFV1 support (e.g. VLC). In **Settings**, choose **High-quality MP4** when you need the broadly supported `.mp4` container; MP4V compression is lossy, so FFV1 remains the choice when preserving every captured pixel matters. To finish a video normally, stop the recording and wait for the save message. An interrupted, unfinalized video may be left in the `Work` folder and may not be playable.

## Where files go

On Windows, local files live in `%LOCALAPPDATA%\Equine Endoscopy\Captures`. Video is stored as `.avi` by default, or `.mp4` when selected in Settings; snapshots are `.png`. An example relative path (also used on the share):

```text
2026/Jansen/2026-12-18/2026-12-18_143209_015__Jansen__Atlas__H-037__258d91d79c14.avi
```

Names use local date/time and a unique suffix. The app removes invalid filename characters and shortens long fields for filesystem compatibility. Use consistent owner spelling and a patient ID to distinguish cases. Owners in the recent list are a local convenience, not a patient registry.

### One-time setup for the clinic share

- In **Settings**, enter or browse to an **existing approved folder** on a mapped drive (`S:\Endoscopy`) or UNC path (`\\server\clinic\Endoscopy`). While reachable, tick **Enable this folder for network copies** and save. The app places a small marker file at the destination so an empty fallback path isn't silently used when the intended share is unavailable. Check for **Share ready**. Leave the field blank for local-only operation.
- Finished files are queued on disk. With the app open, it retries automatically (normally within about 15 seconds of connectivity returning, plus copy time). Closing the app pauses transfers; reopening resumes them. The app verifies the copied bytes before publishing and doesn't overwrite a conflicting file. Local originals are never automatically deleted. Changing the destination sends still-queued captures to the new configured share, not already-completed copies. Verify the destination before enabling it.
- Keep ample free space on the recording PC, especially for lossless video. The app will refuse new captures or stop an active recording if local space becomes low. Keep a clinic-managed backup and retention policy. Owner details are present in filenames, recent-owner history, and any embedded text you select; use access-controlled Windows accounts, storage, and shares. The app does not add its own encryption or authenticate to the share separately from Windows.

## What “unprocessed” means here

The app applies no colour correction, enhancement, or sharpening. Preview is scaled to fit without cropping or stretching. PNG and the default **Lossless FFV1** preserve the webcam frames *as delivered to the app* (except selected text and one row or column of padding if the video dimensions are odd). The scope, camera driver, and display can still affect what you see: this is not a sensor-raw format or a colour calibration tool. Video is silent and uses a fixed frame rate; frames may be repeated or skipped to match timing. **MP4V in MP4** provides a broadly supported, compressed option but is lossy; keep FFV1 when pixel-exact preservation is required. **MJPEG** remains an optional lossy fallback for machines that can't encode FFV1 in real time. Validate the intended mode, resolution, colour appearance, and a representative long recording on your clinical PC before use.

## Build or run
- **Windows distribution:** On Windows x64 with CPython 3.12, run `py -3.12 packaging\build_windows.py` from this source directory. This builds a portable, folder-based release for fast launch without self-extraction. No Python is needed on the recipient PC. The optional Inno Setup installer and checks are described in [packaging/README.md](packaging/README.md) and [packaging/INSTALL-WINDOWS.md](packaging/INSTALL-WINDOWS.md).
- **Linux/macOS distribution:** On the target OS with native CPython 3.12 and Tcl/Tk, run `python3.12 packaging/build_native.py` from the project root. Linux builds produce a `.tar.gz`; macOS builds produce a `.zip` with an `.app`. Builds are native to the OS and CPU architecture, not cross-compiled. See [packaging/INSTALL-LINUX-MAC.md](packaging/INSTALL-LINUX-MAC.md).
- **Recommended Linux for the Latitude 5540:** Ubuntu 26.04 LTS, standard 64-bit Intel/AMD desktop image. If you mean the much older **Latitude E5540**, choose Xubuntu 26.04 LTS for its lighter desktop. Both use the `linux-x86_64` app package. Hardware varies by configuration; test Wi-Fi and the exact USB scope in the live session before installing.
- **Alternative build:** If clinic IT uses GitHub, put the source in an approved private repository and run **Actions → Build Windows portable app → Run workflow**. This builds on Windows and uploads the portable ZIP and its checksum. Upload only the source, never the capture library. This workflow has not been run from this workspace.
- **From source:** `python -m pip install -r requirements.txt`, then `python main.py` (requires Python with Tk). Use `python main.py --demo` for a synthetic test feed and an isolated library; no demo files are sent to a share. Run automated tests with `python -m unittest discover -v`.
- **Before rollout:** Test the exact Tele-View unit on the target operating system, including camera selection, recording/playback, a snapshot with and without text, capture with the share offline, automatic copy after reconnect, and local disk usage. USB scope hardware can require an OS-specific driver.
