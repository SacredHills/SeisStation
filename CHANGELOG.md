# Changelog

## 0.1.0 – unreleased

First version: UDP DATACAST and SeedLink acquisition, simulation mode, waveform and spectrogram, 3D and 2D
mechanical drum, STA/LTA detection and alerts, recording with SAC/miniSEED/CSV export and import,
sonification, USGS catalogue, maps and tentative matching, settings, Windows and Linux packaging.

* Possible earthquakes: an estimate must now be within 100 km of the nearest station that picked it and have stations on at least a side-and-a-half of it (no gap over 200°), so a source far outside the network is no longer reported; each estimate is logged with its station count.
* Map (Follow / Automatic zoom): a possible earthquake takes the view for a minute, then the usual view returns; a listed report of it takes over at once.
* Live stations: offline stations are no longer listed - a station must have sent data in the last 15 minutes (the server remembers quiet streams for a long time); fixes the list showing every station.
* Live stations: only streaming stations are used; beyond a keep-all radius (default 50 km) a station is used only if it is at least 16.1 km (10 miles) from every nearer one (Settings → Live Stations); the station count now defaults to all that remain.
* Drum turns the other way by default, free camera movement, needle centering, clearer paper lines.
* Fixed newly written trace being invisible in some 3D drum views.
* Spectrogram sensitivity control and waveform colour menu.
* Map: states, counties, lakes, rivers, place names and a recent-earthquake list.
* Live professional stations on the map with waveform view, automatic earthquake estimates and expanding
  P/S wave circles.
* Optional left-edge needle start; close-up view no longer follows the needle.
* Fixed crashes on Windows consoles and at process exit.
* Stations are drawn as triangles on the map.
* The station popup has its own spectrogram sensitivity, levels and palette.
* Faster builds with quicker (somewhat larger) installer compression.
* A Drum button shows the drum above the waveform on the digital screen.
* A Rotate drum button shows either drum turned on its side.
* Map filter and zoom controls fold away behind a Map settings button.
* Renamed to SeisStation. Existing settings and recordings carry over.
* Alerts float over the bottom of the window instead of resizing the views, and resizing keeps the drum zoom.
* The left menu can be hidden and shown.
* Fixed the live needle stopping when data arrived unevenly, in long packets, or when the computer clock\n  differed from the instrument.\n* Station panel for watching several stations; a more compact station window.
* Watched stations can show a waveform or a spectrogram.
* Each station keeps its own spectrogram sensitivity, levels and palette, also used by the side panel.
* Earthquake list: all magnitudes by default, checked every minute, with a Check now button; failed
  updates are now shown under the map.
* The USGS update interval can be as short as 15 seconds, and a new interval applies straight away.
* A selected earthquake can be unselected.
* Full needle travel: strong shaking swings the drum's needle until the edges of the paper stop it. Switch it
  off under Mechanical Drum to use a maximum deflection instead.
* Detections are no longer matched to earthquakes far too small for their distance, including old matches.
* Checkboxes to hide the station markers and the radius circle on the map.
* Any live station can be shown on the main waveform, spectrogram and drum.
* Fault lines checkbox on the map (GEM Global Active Faults, CC BY-SA 4.0).
* Fixed estimated wave circles looking solid on the basic map.
* Alerts clear from the screen after 30 seconds; the possible earthquake text lasts two minutes.
* Crashes now leave a report in logs/crash.log; memory use is logged every minute; Python memory cleanup
  runs on the interface thread only (a precaution against one known kind of Qt crash).
* Fixed a likely cause of a Windows crash: trigger and gap markers on live plots are now reused instead
  of recreated on every redraw. The red marker no longer has a "trigger" caption.
* Fixed the band-pass filtered waveform waving at its newest edge: the display now uses a filter that
  only looks backwards, so drawn samples stay put (peaks appear slightly later than in the raw trace).
* The latest earthquake is shown in large text in the top bar, following the map's Local or
  Worldwide view and filters, replacing the Digital and Mechanical Drum
  buttons (the left menu switches views).
* The newest earthquake blinks on the map.
* The estimated and reported wave circles move smoothly (20 times a second).
* Audio playback has a Playback sample rate setting to slow the sound down.
* macOS disk images (Apple silicon and Intel; not notarized).
* No station-count, radius, side-panel or earthquake-list caps; a station count of 0 takes all in range.
* Fixed the macOS build closing shortly after start.
