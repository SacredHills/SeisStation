# Development status

Version 0.1.0 · last updated 2026-11-29

## Current phase

All specified subsystems have a first implementation. Current phase: finalisation — platform builds,
hardware and live-service verification. **The acceptance criteria are not all met yet.**

## Seen on the owner's Windows PC (29 Nov 2026)

Screenshots show the installed app receiving a Raspberry Shake over UDP DATACAST, local detections recorded and
compared with live USGS results, the 3D drum, the interactive map, live stations (including one on the main
display) and audio playback of a recorded detection. This updates rows 1, 4, 10 and 14 of the table below.
SeedLink from a Shake, audible output and exported-data comparison are still unverified.

## Completed features

Foundation (settings, logging, database with migrations/backup/recovery); UDP DATACAST and SeedLink
acquisition, reconnection, failover, source selection, diagnostics; simulation mode; waveform and
spectrogram; 3D drum and 2D fallback, calibration profiles, replay; STA/LTA detection, coincidence, alerts;
recording, SAC/miniSEED/CSV export, SAC/miniSEED import; sonification and WAV; USGS feeds, queries, detail
products, cache and tentative matching; MapLibre and basic maps with automatic zoom; settings pages;
PyInstaller, Inno Setup, .deb and AppImage scripts; GitHub Actions workflow; documentation.

## Tests performed (locally on Ubuntu 24.04, Python 3.13, virtual display with software OpenGL)

* `pytest`: 148 tests pass. They include real UDP sockets, a SeedLink test server (also read by ObsPy's
  client), spectrogram accuracy on known tones, detection, calibration, drum mapping, SAC round trips,
  recording recovery, database, USGS parsing of synthetic documents, and off-screen interface tests.
* `--selftest` from source, from the PyInstaller bundle and from the installed `.deb`.
* `.deb` installed, launched in simulation mode, and removed.
* Screens inspected visually with simulated data, including the Qt Quick 3D drum, the 2D drum and the
  MapLibre map (software WebGL).

## Acceptance criteria (specification §27)

| # | Criterion | State |
|---|---|---|
| 1 | Installs and launches on Windows | Installer built, installed, self-tested, launched and uninstalled on the `windows-2022` Actions runner (basic map there: no WebGL). Not tried on a desktop PC |
| 2 | Installs and launches on Linux | `.deb` installed, launched and removed locally (24.04) and on the `ubuntu-22.04` runner; AppImage built and self-tested on the runner |
| 3 | SeedLink with a Raspberry Shake | **Not verified** (test server only) |
| 4 | UDP DATACAST from a Raspberry Shake | **Not verified** with hardware (documented format, real sockets) |
| 5–7 | Recovery, de-duplication, live waveform | Tested with test servers and simulation |
| 8–9 | Spectrogram, palettes | Tested |
| 10–13 | Maps and automatic zoom | Logic tested; both maps inspected, including outlines, names and the earthquake list. Online tiles not tried; mouse interaction not exercised by a person |
| 14 | USGS retrieval | Feed, query and detail requests verified against the live service by the `live-usgs` job (28 Nov 2026); display of live results in the application not observed |
| 15–17 | Detection, alerts, triggered recording | Tested with synthetic data; audible and tray alerts not heard/seen |
| 18–21 | Drum | Tested and inspected |
| 22–24 | SAC export/reopen, data unchanged | Tested |
| 25–26 | Sonification, WAV | Generation and WAV tested; **audio output not heard** (no sound device) |
| 27 | Settings persist | Tested |
| 28 | Responsive | One hour × 7 channels: drum frame ≈0.1 ms, heavy processing off the UI thread. No long soak test |
| 29–30 | Mode switching, error handling | Tested |

## Added after the specification: live stations and wave estimates

Tested with synthetic data (picking, locating, monitor, SeedLink handshake, map drawing). The `live-network`
workflow job checks the real EarthScope services: on commit `165bddf`, near central California, all 30 chosen
stations delivered data with a median delay of about 5 s over a three-minute run. The station service lists
many streams the server does not carry, so only streamed ones are chosen. No estimate was made in that run,
although 7 stations showed as triggered at its end. Detection quality on real earthquakes, and the false
trigger and false estimate rates with real noise, are **not yet measured**.

## Platform compatibility

Linux x86-64 tested as above; the workflow passes on `ubuntu-22.04` and `windows-2022` (commit `165bddf`).
macOS disk images (Apple and Intel) are built, installed and launched by the workflow, but not tried by a
person. Debian and Linux desktop environments not tried by hand.

## Known issues and limitations

* No automated test uses recorded data from a real instrument.
* The size-versus-distance screen for USGS matches is a rough rule, not tuned on real detections; matches can
  still be coincidences, and a real weak one can be left out.
* Physical units are a nominal flat-band conversion; no instrument-response removal; no magnitudes.
* UDP loss cannot be repaired; SeedLink resumes only what the server still holds.
* The live drum starts empty after a restart (replay recordings to see older data).
* Installers are unsigned. The bundle is large (about 800 MB unpacked) mainly because of Qt WebEngine.
* The `.deb` dependency list was verified only on Ubuntu 24.04.
* Per-channel detector settings are edited as JSON.
* The project has no licence yet, and Qt Quick 3D is GPL-3.0 or commercial (see THIRD_PARTY_NOTICES.md).

## Remaining work / next steps

1. Connect a real Raspberry Shake over UDP and SeedLink; compare exported SAC with the Shake's own data.
2. Install on Windows 10/11 and on Debian; check 3D, map, sound, tray alerts and firewall behaviour.
3. Run continuously for several days and watch memory and recordings.
4. Choose a licence; sign installers; publish a release.
5. Add recorded sample data to the integration tests.
