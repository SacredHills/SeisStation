# User guide

## First start

1. **Settings → Station**: codes, coordinates and instrument model.
2. **Settings → Raspberry Shake**: choose the acquisition mode ([setup guide](RASPBERRY_SHAKE_SETUP.md)),
   then **Connect / apply**.
3. No instrument? Choose mode `simulation`. A banner marks the mode, and **Inject test signal** creates
   impulses, tones, an earthquake-like signal, gaps, packet loss or an interruption.

## Header

Shows the page, connection state (Connected, Connecting, Disconnected, Reconnecting, Data unavailable,
Data quality warning — hover for the reason), acquisition method, station, recording and alert state and
UTC time.

The large text in the middle is the **latest earthquake** in the USGS data: magnitude and place, then its age,
UTC time, depth and distance from your station. It follows the map: the **Local** or **Worldwide** tab and the
map filters (magnitude, depth, period and region).

The menu on the left switches views; switching never interrupts acquisition, detection or recording.
**☰** at the top left (or Ctrl+B) hides or shows that menu.

## Digital Seismograph

* **Window** presets from 10 s to 1 h, or *Custom*. Dragging or scrolling a live trace changes the window.
* **Pause** freezes the display only. While paused, drag, scroll or use ◀ ▶ to look back.
* **Auto scale**, **Amp + / −**, counts or physical units, display band-pass, channel visibility.
  The band-pass only uses earlier samples, so the trace does not change after it is drawn; filtered peaks
  appear slightly later than in the raw trace.
* Move the pointer over a trace to read time and amplitude. Red lines mark triggers; shaded areas are gaps.
* **Spectrogram**: channel and palette above the plot; FFT size, overlap, window, scale, frequency and dB
  limits in Settings. Scroll to zoom frequency. **Export image** saves a PNG. The **Sensitivity** slider
  brings out weaker signals (right) or hides them (left); **Auto** fits the colours to what is on screen.
  It changes only the display.
* **Colors**: pick each trace colour, one colour or a preset for all, and the background.
* **Map**: *Local* (station, radius circle) and *Worldwide*. Filter by magnitude, depth, period and region;
  click a marker for details. Automatic zoom pauses for a while after you move the map. Marker size shows
  magnitude, colour shows depth. State, county, lake and river outlines and place names appear as you zoom
  in (offline, from Natural Earth). The **Recent earthquakes** list under the map shows the newest first:
  click to show one on the map, double-click for details. The newest earthquake shown **blinks** with a yellow
  ring on the map.
  Click it again, press **Unselect** or Esc to let it go. Online tiles are optional (Settings → Map); respect the provider's policy.

The app asks USGS every minute for all earthquakes of the past day (**Check now** asks at once). The line
under the map shows when it last asked, or why it failed. USGS lists an earthquake some minutes after it
happens, so your trace shows it first. The **Local** tab only lists events within the local map radius.

**Fault lines** above the map draws mapped active faults and plate boundaries from the GEM Global Active
Faults Database (offline, simplified to about 1 km). Coverage is incomplete, including gaps such as Canada
and Madagascar, so an area without lines is not necessarily free of faults.

Untick **Station markers** to hide the other stations' triangles (streaming carries on and your own station
stays), or **Radius circle** to hide the dashed circle on the Local map. The radius still decides which
earthquakes the Local tab lists.

**Map settings** above the map shows or hides the filter, zoom and station controls.

## Live stations and wave circles

Set your station's latitude and longitude, then tick **Live stations** above the map. The app streams the
vertical channel of open professional stations nearby that `rtserve.earthscope.org` actually streams (not
every listed station is) and shows them on the map as triangles (your own is the blue one): green is delivering data, yellow has just detected a sudden signal, grey is silent. Click a station for
its live waveform and spectrogram. Each station remembers its own
sensitivity, Auto levels and palette, separate from your own spectrogram. Other stations' data are not recorded.

When enough stations (5 by default) trigger in a pattern consistent with one source, the map marks a
**possible earthquake** and draws predicted P (blue) and S (orange) wave fronts as expanding circles.
Recent USGS reports (last 10 minutes) get solid circles if they are magnitude 2.5 or larger, or within the
live station radius of your station (counted up to 1,500 km); estimates are dashed. The *possible earthquake* text above the map goes away after two
minutes; estimated circles can continue for up to ten.

Estimates are automatic and unconfirmed, have no magnitude, assume a 10 km depth, can miss events and can be
wrong (for example blasts, or distant earthquakes placed nearby). Data arrive with some delay. **This is not
an earthquake early warning system.**

**Station panel** at the top right opens a side panel with the last two minutes of the stations you choose on one
time axis. Add them from its list or with **Add to side panel** in a station's window. Only stations
currently streamed can be shown; raise the radius or station count to offer more.

Each station in the panel can show a waveform or a spectrogram (or switch them all at once). Panel
spectrograms use the levels and palette set in that station's window (**Open** on the station). A station
you have not adjusted fits its colors to its data; after you adjust it the range stays fixed, and **Auto**
fits it again.

The circles follow your computer's clock and a travel time model, while traces arrive a little later, so
keep the clock synchronised.

Settings → Live Stations sets the radius, station count and thresholds. There is no practical cap: a radius of
20040 km covers the world, and a station count of **0** takes every streamed station in the radius. Large
numbers take longer to connect (stations are requested one at a time), use more network, processor and
memory, may be limited by the server, and can delay estimates. If the app gets slow, lower the count. Wave
circles and automatic estimates still reach only about 1,700 km from a source (the travel-time table).

## Showing another station on the main display

With live stations on, the **Station** list in the header puts any streamed station on the main waveform,
spectrogram and both drums (the station window also has **Show on main display**). Choose the entry marked
**(mine)** to go back.

* **Delay:** other stations arrive over the Internet in packets. The header shows how far behind the newest data
  are. The waveform moves in steps as packets arrive. The drum writes smoothly, so it runs a further packet
  behind.
* Recording, detection, alerts and **Export** keep using your own station. The other station is not recorded.
* Only its vertical channel is streamed, in raw counts. Its sensor sensitivity is not applied.
* The drum chooses a trace size from the station's first few seconds of data; **Amplitude gain** and **Needle
  sensitivity** still apply. Choose the station again to re-size it.
* Red lines on the waveform mark sudden signals at that station.
* History starts with what was already received (a few minutes at most) and grows while the station stays chosen.
* Turning live stations off returns to your station.

## Mechanical Drum

Live, the drum runs just behind the newest data (further behind when data arrive in long or late packets),
so the needle always has something to write. If data stop for 20 seconds the drum turns on with the pen lifted.

The **Drum** button on the digital screen shows the drum above the waveform. It uses the same paper and
settings, follows what that screen shows (live or replay), freezes with **Pause**, and has its own camera view.

One revolution takes 60/RPM seconds and the stylus advances along the paper by the set amount. A full sheet
is replaced by a new one. Position depends on UTC time, so the drum cannot drift from the data. To have the
needle begin at the left instead, set **Where the needle starts** to *left edge*; a new sheet then starts when
data first arrive and whenever the speed or paper size changes. The pen is
lifted where there are no data. The front of the drum moves up (**Rotation** reverses it). In 3D, drag to
turn the camera, right-drag (or middle-drag, or Shift-drag) to move it, and scroll to zoom; in 2D, drag to
move and scroll to zoom. **Center needle** puts the stylus in the middle and **Keep needle centered** holds
it there as it advances; **Reset camera** returns to the chosen view.
Amplitude gain and needle sensitivity only change the drawing; see [calibration](CALIBRATION.md).
The paper is drawn from the live buffer, so after a restart it begins empty; replay a recording to see
older data.

## Earthquake Events

* **Local detections**: search and sort; open details to add a review status and notes, compare with USGS,
  view waveform, spectrogram or drum replay, export, or delete (this also deletes the event's files).
* **USGS catalogue**: query by time, magnitude, depth, distance or latitude/longitude box. Results are
  cached for offline use. Details include the official page and ShakeMap links when available.
* **Alert history**.

"Potential match" means the trigger time agrees with the predicted P arrival and the magnitude is plausible
at that distance; "Possible match" is weaker. Neither is a confirmation. Earthquakes far too small to be felt
at their distance are not listed (a rough rule: at 100 km about magnitude 1.9 or more, at 1,000 km 3.6, at
10,000 km 5.3).

## Detection and alerts

The STA/LTA detector needs one LTA window of data after start-up or a gap before it can trigger. Raise the
trigger threshold if traffic or footsteps trigger it. Alerts have separate local and USGS settings,
cooldowns, quiet hours (silence sound and pop-ups) and optional repetition. **Acknowledge** silences an
alert and never stops recording. An alert also leaves the screen by itself after 30 seconds and stays
in the history; change this in *Settings → Alerts* (0 keeps it until acknowledged). A repeating alarm stays
until it stops. To keep running with the window closed, enable
*Settings → General → Keep running in tray* (needs a system tray; some Linux desktops have none).
Alerts are not delivered while the computer sleeps or the application is not running.

## Recordings and audio

See [recording and export](SAC_EXPORT.md). The **Audio Playback** page turns recorded ground motion into
sound by time compression (100× turns 10 minutes into 6 seconds), with optional pitch, gain and loop, and
exports WAV. To **slow it down**, pick a lower **Playback sample rate**: against the 44100 Hz output, 22050 is
2× slower and one octave lower, 11025 is 4× slower. *normal* plays at the output rate, and a choice above
the output rate counts as normal. The WAV export is slowed the same way. Very deep results may be inaudible on
small speakers; raise the time compression or pitch factor if so. It is not a microphone recording.

## Settings

Changes are saved immediately. *General* exports and imports all settings as a file. Each page can restore
its defaults.

## Troubleshooting

| Problem | What to check |
|---|---|
| Data unavailable (UDP) | DATACAST destination and port, firewall, another program using the port |
| Reconnecting (SeedLink) | host (try the IP address), port 18000, channel list, station codes |
| Data quality warning | gaps or late data; check Wi-Fi and the diagnostics on the Raspberry Shake page |
| No detections | channel list under Detection; wait for the LTA warm-up; lower the threshold |
| No USGS events | Internet access; *Settings → USGS → Update now* shows the error |
| Basic map instead of MapLibre | no WebGL, or running as root on Linux; the message under the map says why |
| 2D drum instead of 3D | no 3D graphics support; the message above the drum says why |
| No sound | output device; alert volume; quiet hours |

If the application closes by itself, send `crash.log` and `seisstation.log` from the logs folder
(on Windows `%LOCALAPPDATA%\SeisStation\logs`, or `%LOCALAPPDATA%\SEISMOGRAPH\logs` if you used the app
under its earlier name). Logs are in the `logs` folder of the data directory; set *Log level* to DEBUG for more detail. If the
database is damaged, the newest good backup is restored automatically at start-up.
