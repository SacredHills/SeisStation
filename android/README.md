# SeisStation for Android

A phone and tablet companion to the SeisStation desktop program. It runs on its own: no computer has to
be on.

## What it does

- **Live:** waveform and spectrogram of your Raspberry Shake, or of a professional station near you.
- **Drum:** a flat drum chart (lines of 5, 15, 30 or 60 minutes, the newest at the bottom) or a rotating
  **3D drum** with its pen. Drag to turn it, use two fingers to move it, pinch to zoom.
- **Incoming waves:** the app watches stations near home. When enough of them move at the right times it
  marks a **possible earthquake** and draws the expected P and S wave fronts spreading on the map. Recent
  USGS earthquakes get circles too.
- **Quakes:** the latest earthquake in large letters, a map, and the last 24 hours from USGS. The newest
  quake blinks on the map. Optional fault lines, station markers and radius circle.
- **Stations:** stations streaming right now within your radius, from EarthScope. Tap one to watch it.
- **Alerts:** optional notifications for new earthquakes.

Phones show one of these per tab. Tablets show the drum, waveform, spectrogram, map and list together on
one dashboard, and have **Drum** and **Map** tabs in the side bar that give the whole screen to one of
them, plus a **Watch** tab for stations you pick. Android 8.0 or newer is needed.

## Install

1. On GitHub open **Actions**, then **Android app**, and the newest run with a green tick.
2. Under **Artifacts** download **SeisStation-android** (you must be signed in to GitHub). It is a zip
   file holding `SeisStation.apk`.
3. Open the zip on the phone or tablet and tap the APK. Android asks you to allow installs from the app
   you opened it with (your browser or file manager).

The APK is signed with a throw-away development key, not a store key. GitHub keeps that key only while
builds keep happening. If Android refuses to install a newer APK over an older one, uninstall the old one
first (its settings are lost).

## Set up

1. **Home location:** in Settings type latitude and longitude (west is negative), or long-press the map.
2. **Your Shake** (same Wi-Fi network only): in Settings choose **SeedLink**, enter the Shake's IP
   address and press **Save and connect**. The station code and channels are found automatically.
   Alternatively choose **UDP datacast** and add a datacast on the Shake that points at the address and
   port the app shows.
3. **Alerts:** switch them on and allow notifications.

## Incoming waves

Detection is on once a home location is set (Settings, **Incoming wave detection**). It watches up to 30
stations within the local radius (0 means all of them), plus the vertical channel of your Shake.

- **Dashed** circles belong to the app's own estimate; **solid** circles to earthquakes USGS has reported
  (magnitude 2.5 and up, or near home, from the last 10 minutes).
- The circles show where a wave front should be by now according to a standard Earth model (IASP91). They
  are predictions, not measurements.
- A station triangle turns **orange** when motion is detected on it and grey when it sends nothing.
- An estimate is automatic and **unconfirmed**. It has no magnitude, can be false (noise, blasts) and can
  miss events, especially small ones or ones far outside the watched area. It needs several stations to be
  reached by the waves first, so it appears some tens of seconds after an earthquake starts.
- The defaults (5 stations, trigger ratio 5) are the desktop program's. Raise them if you see false ones.
- Watching streams data the whole time the app is open, which matters on mobile data.

## 3D drum

Everything about the drum is under **Settings, Drum**; the drum screens show only the drum. Choose **3D**
there. By default a new sheet starts at the left edge when data arrive. **Fill with earlier data** draws
what the app already holds onto the sheet. The pen writes only where there are data. The sheet and the way
you turned, moved and zoomed the drum are kept while you use other tabs, and start again if the app is
closed.

The settings follow the desktop program: speed, drum and paper size, paper advance, helical or stepped
chart, direction, start position, channel, amplitude gain, pen zero, limit, auto-zero and damping, grid,
trace thickness and colour, camera view, needle following, a second drum on the phone's Live screen (or
hiding it on a tablet's dashboard) and calibration profiles. The desktop's playback speed is not there,
because the app has no playback. Calibration, pen and grid settings apply to the 3D drum; the flat drum
uses the channel, gain, filter, colour, thickness, line length and hours.

## Screens

On a tablet, **«** at the top of the side bar folds it away and **»** brings it back. The map stays where
you left it. **Follow** above the map (or the switch in **Settings, General**) turns following the newest
earthquake off or on. Moving the map yourself also pauses following until you press **Latest** or
**Follow**.
**Settings, General** has the spectrogram colours, including **Rainbow**.

- **Full screen:** press **⛶** (side bar, station line or map corner). The tabs, station line and system
  bars go away; **✕** or the Back button brings them back.
- **Dividers:** drag the grey bars to give the map, drum or traces more room (dashboard and Quakes tab).
  Double tap a bar to put it back. The places are saved.
- **Watch** (tablet side bar): add up to 10 stations and see each one's last 2 minutes as a waveform or a
  spectrogram, with its own sensitivity. A card gets an orange frame when motion is detected. These stations
  stream only while the tab is open.
- **Full needle travel** (on by default): strong shaking swings the needle until the paper's edges stop it,
  on both drums. Switch it off in **Settings, Drum** to use a maximum instead.
- **Grid opacity:** **Settings, Drum** fades the ruled lines of both drums; the lettering stays.

## Limits

- Data are collected only while the app is on screen. When opened, it asks the server for the hours the
  drum shows; a UDP datacast has no history.
- While the app is closed, alerts check about every 15 minutes and Android may delay that. This is not an
  early warning system.
- Amplitudes are raw counts.
- Not in this version (the desktop program has them): recording, export and audio.
- Detection runs only while the app is on screen and sends no notification when it is closed.
- Some phones block connections between Wi-Fi devices ("guest" or "isolated" networks). The Shake cannot
  be reached there.

## Building and testing

GitHub builds the app (`.github/workflows/android.yml`). With the Android SDK installed, from this folder:

    gradle :core:test :app:assembleRelease

`core/` is plain Kotlin: the data connections, miniSEED decoding, filtering, spectrogram, drum layout,
wave detection and USGS and station parsing. Its tests compare against files made by ObsPy, SciPy and the desktop program
(`tools/make_fixtures.py`). `tools/smoke_test.py` installs the APK on an emulator and checks the phone and
tablet screens with live data.
It is slow, so GitHub runs it only when started by hand or when a commit message contains `[emulator]`.

Data: U.S. Geological Survey, EarthScope. Maps: Natural Earth. Faults: GEM Global Active Faults
(CC BY-SA 4.0).
