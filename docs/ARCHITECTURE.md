# Architecture

```
UDP / SeedLink / simulation threads
        │  bounded queue (blocks, never drops inside the application)
        ▼
AcquisitionManager ── reorder, failover ──► DataBuffer (bounded; duplicates removed)
        │ new samples only
        ├──► RecordingManager (own thread) ──► miniSEED, SAC, SQLite index
        └──► EventDetector ──► events ──► notifications, USGS matching (own thread)

UsgsService (own thread) ──► SQLite cache

Qt user interface: reads the DataBuffer on timers; heavy work in a thread pool.
Worker threads reach the UI only through queued Qt signals (ui/main_window.Bridge).
```

* `AppController` owns everything above and has no Qt dependency.
* Drum: `ChartGeometry` maps UTC time to paper; `trace_renderer` paints a texture; Qt Quick 3D or the
  painter fallback only display it.
* Map: MapLibre GL JS (bundled in `assets/maps`) in Qt WebEngine, talking to Qt through the page title;
  `BasicMap` is the fallback. The offline basemap is Natural Earth.
* SeedLink: a small SeedLink v3 client decodes miniSEED with ObsPy, which gives explicit control of
  timeouts, reconnection and sequence resumption. Tests check it against a test server that ObsPy's own
  client can also read.
* SQLite stores settings, profiles, events, catalogue entries, associations, alerts and a recording index,
  never waveform samples. Schema changes go in `app/database/migrations`.
* Settings: `app_config.SCHEMA` defines every setting; the settings pages are generated from it.

## Development

```bash
pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q
pyflakes app tests tools
python -m app.main --selftest
python tools/live_usgs_check.py     # needs Internet access
python tools/make_icons.py          # regenerate icons
```
When running the web map as root on Linux (containers only), Chromium requires
`QTWEBENGINE_DISABLE_SANDBOX=1`; do not do this for normal use.
