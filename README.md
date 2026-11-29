# SeisStation

A native desktop seismograph for **Raspberry Shake** instruments, for Windows 10/11, Linux and macOS.

> **Status: 0.1.0, early release.** It has been tested with synthetic data and protocol test servers, and
> **not yet with a physical Raspberry Shake**. See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for what
> is verified and what is not.

## Features

* UDP DATACAST and SeedLink acquisition, with failover or manual source selection
* Live multi-channel waveforms and STFT spectrogram
* Mechanical drum recorder in 3D (Qt Quick 3D) with a 2D fallback, driven by the real waveform
* STA/LTA detection with optional multi-channel coincidence, desktop and sound alerts
* Continuous, manual and triggered recording; replay; SAC, miniSEED, CSV and WAV export
* USGS earthquake catalogue, local and worldwide maps, tentative matching of detections
* Sonification of recorded ground motion
* A clearly labelled **simulation mode** for trying it without hardware

## Install

Installers are produced by the *Test and build* workflow on GitHub (Actions → latest run → Artifacts):
a Windows x64 setup program, a `.deb`, an AppImage and macOS disk images. See [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Run from source

Python 3.11 or newer (developed on 3.13):

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.main              # add --simulate to try it without a Shake
```

## Documentation

| | |
|---|---|
| [Installation](docs/INSTALLATION.md) | packages, building, uninstalling, data locations |
| [User guide](docs/USER_GUIDE.md) | every page of the application and troubleshooting |
| [Raspberry Shake setup](docs/RASPBERRY_SHAKE_SETUP.md) | DATACAST and SeedLink |
| [Calibration](docs/CALIBRATION.md) | counts, physical units, drum scaling |
| [Recording and SAC export](docs/SAC_EXPORT.md) | file layout and headers |
| [Architecture](docs/ARCHITECTURE.md) | design and development |

## Important limitations

* A local detection is **not** a confirmed earthquake. No magnitude is computed from your data.
* Matches with USGS events are automatic estimates.
* Physical units use nominal sensitivities and a flat-band conversion, not instrument deconvolution.
* This is not an early-warning or safety system.

## Licence

No licence has been chosen yet; see [LICENSE](LICENSE). Third-party components are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Not affiliated with Raspberry Shake or the USGS.
