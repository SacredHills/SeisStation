# SeisStation

A desktop seismograph for **Raspberry Shake** instruments, for Windows 10/11, Linux and macOS. See your own
ground motion live, watch professional stations around you, and compare what you detect with the USGS
earthquake catalogue.

![The digital seismograph screen with the drum, waveform, spectrogram, map and station panel](docs/images/main-screen.png)

*The main screen on Windows. Here it is showing another live station (CI.RPV) instead of the user's own.*

> **Status: 0.1.0, early release.** It is in use on Windows with a Raspberry Shake over UDP DATACAST. SeedLink
> from a Shake has only been tried against test servers. It is **not an early-warning or safety system**.
> See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md).

## Contents

[Install](#install) · [Connect your Shake](#connect-your-shake) · [The main screen](#the-main-screen) ·
[Live stations](#live-stations) · [Mechanical drum](#mechanical-drum) · [Earthquakes](#earthquakes) ·
[Recordings and audio](#recordings-and-audio) · [Troubleshooting](#troubleshooting)

## Install

1. Sign in to GitHub and open this repository's **Actions** tab.
2. Open the latest successful **Test and build** run on `main`.
3. Under **Artifacts**, download the one for your computer and unzip it.

| Computer | Artifact | Then |
|---|---|---|
| Windows 10/11 | `seisstation-windows` | Run the `setup.exe`. SmartScreen may warn you because it is unsigned |
| Mac, Apple chip | `seisstation-macos-arm64` | Open the `.dmg`, drag SeisStation to Applications (macOS 14 or newer) |
| Mac, Intel | `seisstation-macos-x86_64` | Same as above |
| Linux | `seisstation-linux` | Install the `.deb`, or run the AppImage |

On a Mac the first launch is blocked: open **System Settings → Privacy & Security** and click **Open Anyway**.
The Mac version has been built and tested automatically, not yet by a person on a Mac.
Details: [installation guide](docs/INSTALLATION.md).

## Connect your Shake

![The Raspberry Shake settings page, in simulation mode](docs/images/settings-connection.png)

1. **Settings → Station**: enter your network code (normally `AM`), station code, latitude, longitude,
   elevation and model. The coordinates are needed for the map, distances and live stations.
2. On your Shake's web page (`http://rs.local/`), open **Settings → DATACAST** and add your computer's IP
   address with a port, for example `8888`.
3. In SeisStation open **Settings → Raspberry Shake**, set **Acquisition mode** to `udp`, and set **UDP port**
   to the same number.
4. Press **Connect / apply**. If Windows asks, allow the program on private networks.

The header shows **Connected** when data are arriving. For SeedLink and failover between the two, see the
[setup guide](docs/RASPBERRY_SHAKE_SETUP.md).

**No Shake yet?** Set the acquisition mode to `simulation`. A banner marks the data as synthetic, and
**Inject test signal** creates impulses, an earthquake-like signal, gaps and more.

## The main screen

**Earthquake updates.** USGS is checked every minute. **Settings → USGS → Update interval** accepts 15
seconds to an hour. USGS renews its lists about once a minute, so a shorter interval only shortens the wait
after a change.

**Header.** The large yellow text is the latest earthquake from USGS, following the map's tab and filters.
Below it are the connection state, the station on display, recording and alert state, and UTC time.
**Station panel**, **Record** and **Connect** are at the top right. **☰** (or Ctrl+B) hides or shows the menu.

**Waveform.**

* **Window** sets how much time is shown. **Pause** freezes the picture so you can look back; recording goes on.
* **Auto scale**, **Amp +** and **Amp −** set the height. Choose counts or physical units.
* **Band-pass** filters the display only. Set its frequencies in **Settings → Waveform**.
* **Channels** and **Colors** choose what is drawn and how.
* Red lines mark triggers. Shaded areas are gaps in the data.

**Spectrogram.** Choose the channel and palette. Move **Sensitivity** right to bring out weak signals, or press
**Auto**. Scroll to zoom in frequency.

**Drum.** The **Drum** button shows the mechanical drum above the waveform.

**Map.** **Local** shows your area and **Worldwide** the globe. The newest earthquake blinks. Click one in the
list to find it, double-click for details, and press Esc to let it go. **Map settings** holds the filters.
**Fault lines** adds mapped faults (coverage is incomplete). **Station markers** and **Radius circle** show or
hide the other stations and the dashed circle.

## Live stations

Tick **Live stations** above the map to follow open professional stations streamed by EarthScope.

* **Triangles:** blue is you, green is delivering data, yellow just detected a sudden signal, grey is silent.
  Click one to see its waveform and spectrogram.
* **Station panel:** watch several stations side by side, as waveforms or spectrograms.
* **Show another station on the main screen:** pick it in the **Station** list in the header. The waveform,
  spectrogram and both drums switch to it. Pick the entry ending in **(mine)** to return.
* **Wave circles:** recent USGS earthquakes get expanding P (blue) and S (orange) circles. When enough
  stations trigger together, the app draws a dashed **possible earthquake** estimate.
* **How many:** **Settings → Live Stations** sets the radius and station count (`0` means every station in the
  radius). Very large numbers connect slowly and use more of your computer.

Other stations arrive a few seconds late, sometimes more. They show raw counts from the vertical channel and
are **not recorded**. Recording, detection and alerts always use your own station. Estimates are automatic,
unconfirmed, have no magnitude and can be wrong.

## Mechanical drum

![The 3D mechanical drum in close-up view with its settings](docs/images/mechanical-drum.png)

* **Move the camera:** drag to turn, right-drag or Shift-drag to move, scroll to zoom. **Center needle**,
  **Keep needle centered** and **Reset camera** help you find your place.
* **Rotate drum** turns the drum a quarter turn, so that the trace runs left to right. With the drum turning
  up, newer lines are added above older ones; set **Rotation** to *down* to add them below.
* **Speed and paper:** set the drum speed (or seconds per revolution), paper advance, rotation direction, and
  whether the needle starts by time of day or at the left edge.
* **Size of the trace:** **Amplitude gain** and **Needle sensitivity** change only the drawing, not your data.
* **No data:** the needle never draws a line without data. The drum waits briefly, then turns with the pen
  lifted.

## Earthquakes

![The list of local detections with USGS comparisons](docs/images/earthquake-events.png)

The app detects sudden signals on your station, records them, and compares them with the USGS catalogue.
On **Earthquake Events** you can open a detection, view its waveform, spectrogram or drum replay, add a review
status and notes, export it, or delete it.

**Matches are tentative.** A "Potential match" or "Possible match" means the timing fits and the earthquake is
not far too small to reach you. Some are still coincidences; open the details to check distance and size. A
detection is not a confirmed earthquake, and no magnitude is calculated from your data.

Adjust the trigger in **Settings → Earthquake Detection** if traffic or footsteps set it off. Alert sounds,
pop-ups and quiet hours are in **Settings → Alerts**.

## Recordings and audio

Event recording is on by default and continuous recording is off (turn it on in Settings → Recording); **Record** starts a manual recording. The **Recordings** page
exports SAC, miniSEED, CSV or WAV and imports SAC and miniSEED files.

![Audio Playback turning a recorded earthquake into sound](docs/images/audio-playback.png)

**Audio Playback** speeds recorded ground motion up until you can hear it. Open a detection with **Export
WAV…** or load a file, set the **Time compression factor**, and press **Play**. Choose a lower **Playback
sample rate** to slow it down. **Export WAV…** saves the sound. More in
[recording and export](docs/SAC_EXPORT.md).

## Troubleshooting

| Problem | What to check |
|---|---|
| No data over UDP | The DATACAST address and port, your firewall, whether your computer's IP changed |
| Main screen shows another station | Pick the **(mine)** entry in the **Station** list |
| No detections | Wait 30 s after connecting; check the channels under Earthquake Detection; lower the threshold |
| Earthquake list not updating | Press **Check now**; the line under the map says why an update failed |
| 2D drum or basic map | Your graphics driver does not support the 3D versions |
| No sound | Output device, alert volume, quiet hours |

If the app closes by itself, `crash.log` and `seisstation.log` in the logs folder show why (on Windows
`%LOCALAPPDATA%\SeisStation\logs`, or `%LOCALAPPDATA%\SEISMOGRAPH\logs` if you used the earlier name).

## Run from source

Python 3.11 or newer (developed on 3.13):

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.main              # add --simulate to try it without a Shake
```

## More documentation

| | |
|---|---|
| [User guide](docs/USER_GUIDE.md) | every page in more detail |
| [Installation](docs/INSTALLATION.md) | packages, building, uninstalling, data locations |
| [Raspberry Shake setup](docs/RASPBERRY_SHAKE_SETUP.md) | DATACAST and SeedLink |
| [Calibration](docs/CALIBRATION.md) | counts, physical units, drum scaling |
| [Recording and SAC export](docs/SAC_EXPORT.md) | file layout and headers |
| [Architecture](docs/ARCHITECTURE.md) | design and development |

## Licence and credits

No licence has been chosen yet; see [LICENSE](LICENSE). Third-party components are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Earthquake data: U.S. Geological Survey. Live station data:
EarthScope Data Services and the contributing networks. Fault lines: GEM Global Active Faults Database.
Map outlines: Natural Earth. Not affiliated with Raspberry Shake, EarthScope or the USGS.
