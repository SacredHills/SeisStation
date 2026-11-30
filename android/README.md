# SeisStation for Android

A phone and tablet companion to the SeisStation desktop program. It runs on its own: no computer has to
be on.

## What it does

- **Live:** waveform and spectrogram of your Raspberry Shake, or of a professional station near you.
- **Drum:** a flat drum chart. Each line is 5, 15, 30 or 60 minutes, the newest at the bottom.
- **Quakes:** the latest earthquake in large letters, a map, and the last 24 hours from USGS. The newest
  quake blinks on the map. Optional fault lines, station markers and radius circle.
- **Stations:** stations streaming right now within your radius, from EarthScope. Tap one to watch it.
- **Alerts:** optional notifications for new earthquakes.

Phones show one of these per tab. Tablets show the drum, waveform, spectrogram, map and list together on
one dashboard. Android 8.0 or newer is needed.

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

## Limits

- Data are collected only while the app is on screen. When opened, it asks the server for the hours the
  drum shows; a UDP datacast has no history.
- While the app is closed, alerts check about every 15 minutes and Android may delay that. This is not an
  early warning system.
- Amplitudes are raw counts.
- Not in this version (the desktop program has them): the 3D drum, local event detection, wave circles,
  recording, export and audio.
- Some phones block connections between Wi-Fi devices ("guest" or "isolated" networks). The Shake cannot
  be reached there.

## Building and testing

GitHub builds the app (`.github/workflows/android.yml`). With the Android SDK installed, from this folder:

    gradle :core:test :app:assembleRelease

`core/` is plain Kotlin: the data connections, miniSEED decoding, filtering, spectrogram, drum layout and
USGS and station parsing. Its tests compare against files made by ObsPy, SciPy and the desktop program
(`tools/make_fixtures.py`). `tools/smoke_test.py` installs the APK on an emulator and checks the phone and
tablet screens with live data.

Data: U.S. Geological Survey, EarthScope. Maps: Natural Earth. Faults: GEM Global Active Faults
(CC BY-SA 4.0).
