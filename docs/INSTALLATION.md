# Installation

## Requirements

* Windows 10 or 11, 64-bit; 64-bit Linux with glibc 2.35 or newer (Ubuntu 22.04+, Debian 12+); or macOS 14
  (Sonoma) or newer.
* About 1 GB of disk space for the application, plus space for recordings.
* The 3D drum and interactive map need working OpenGL / Direct3D drivers. Without them the application
  uses the 2D drum and a basic map.

## Getting the installers

Open the repository on GitHub → **Actions** → the latest successful *Test and build* run → **Artifacts**.
The installers are not code-signed, so Windows SmartScreen may warn you.

## Windows

Run `SeisStation-<version>-windows-x64-setup.exe`. Choose per-user or all-users installation and
optionally a desktop shortcut. A start-menu entry for simulation mode (with its own data folder) is added.
Allow the firewall prompt on private networks if you use UDP DATACAST.
Uninstall from *Settings → Apps*.

## macOS

Pick the disk image for your processor ( menu → **About This Mac**): `-arm64.dmg` for an Apple chip (M1 or
later), `-x86_64.dmg` for an Intel processor. Open it and drag **SeisStation** onto **Applications**.

The app is not signed with an Apple Developer ID or notarized, so macOS blocks it the first time:

1. Open SeisStation once and dismiss the warning.
2. Open  menu → **System Settings → Privacy & Security**, scroll to **Security** and click **Open Anyway**.

macOS may ask to let SeisStation find devices on your local network, or to accept incoming connections; allow
it to receive data from a Raspberry Shake. To uninstall, move the app from Applications to the Trash.

## Linux: .deb

```bash
sudo apt install ./seisstation_<version>_amd64.deb
seisstation
sudo apt remove seisstation      # uninstall
```

## Linux: AppImage

```bash
chmod +x SeisStation-<version>-x86_64.AppImage
./SeisStation-<version>-x86_64.AppImage
```
Without FUSE, set `APPIMAGE_EXTRACT_AND_RUN=1`. The host needs the usual desktop libraries Qt uses
(OpenGL/EGL, xcb, NSS, ALSA/PulseAudio).

## Building the packages

PyInstaller does not cross-compile: build Windows packages on Windows, Linux packages on Linux
(use the oldest distribution you want to support) and each Mac disk image on a Mac with that processor.

```bash
pip install -r requirements-dev.txt
pyinstaller --noconfirm installers/seisstation.spec
```
* Windows: install [Inno Setup 6](https://jrsoftware.org/isinfo.php), then
  `iscc /DAppVersion=0.1.0 installers\windows\seisstation.iss`
* Debian package: `installers/linux/build_deb.sh`
* AppImage: obtain [appimagetool](https://github.com/AppImage/appimagetool), then
  `APPIMAGETOOL=/path/to/appimagetool installers/linux/build_appimage.sh`
* macOS: `installers/macos/build_dmg.sh` (it runs PyInstaller itself)

Results are written to `dist/installers`. `seisstation --selftest` checks an installation using
simulated data in a temporary folder (`--report file.txt` saves the results, useful on Windows).

## Where data are stored

| | Database, logs, map cache | Recordings (default) |
|---|---|---|
| Windows | `%LOCALAPPDATA%\SeisStation` | `%USERPROFILE%\SeisStation\Recordings` |
| Linux | `~/.local/share/seisstation` | `~/SeisStation/Recordings` |
| macOS | `~/Library/Application Support/SeisStation` | `~/SeisStation/Recordings` |

`--home FOLDER` (or the `SEISSTATION_HOME` variable) keeps everything in one folder.

The app was first called SEISMOGRAPH. If that version's data or recordings folder exists and there is no
SeisStation one yet, SeisStation keeps using the old folder, so settings and recordings carry over. On
Windows the firewall may ask again to allow the renamed program; allow it to keep receiving UDP data.
Uninstalling does not delete your data.
