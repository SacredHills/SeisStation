CREATE TABLE preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE station_profiles (name TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE channels (nslc TEXT PRIMARY KEY, sample_rate REAL NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL);
CREATE TABLE connection_profiles (name TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE calibration_profiles (name TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nslc TEXT NOT NULL,
    start REAL NOT NULL,
    end REAL,
    peak_amplitude REAL NOT NULL DEFAULT 0,
    peak_ratio REAL NOT NULL DEFAULT 0,
    channels TEXT NOT NULL DEFAULT '[]',
    clipped INTEGER NOT NULL DEFAULT 0,
    data_gap INTEGER NOT NULL DEFAULT 0,
    simulated INTEGER NOT NULL DEFAULT 0,
    recording_path TEXT NOT NULL DEFAULT '',
    recording_status TEXT NOT NULL DEFAULT 'none',
    review_status TEXT NOT NULL DEFAULT 'unreviewed',
    notes TEXT NOT NULL DEFAULT ''
);
CREATE INDEX events_start ON events(start);
CREATE TABLE usgs_events (
    id TEXT PRIMARY KEY, time REAL NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL,
    depth_km REAL, magnitude REAL, magnitude_type TEXT, place TEXT, url TEXT, detail_url TEXT,
    updated REAL NOT NULL DEFAULT 0, status TEXT, tsunami INTEGER NOT NULL DEFAULT 0,
    has_shakemap INTEGER NOT NULL DEFAULT 0, event_type TEXT
);
CREATE INDEX usgs_time ON usgs_events(time);
CREATE TABLE associations (
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    usgs_id TEXT NOT NULL,
    category TEXT NOT NULL,
    score REAL NOT NULL,
    distance_km REAL NOT NULL,
    predicted_p REAL,
    explanation TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (event_id, usgs_id)
);
CREATE TABLE recordings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, path TEXT NOT NULL, start REAL NOT NULL,
    end REAL, channels TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL,
    event_id INTEGER REFERENCES events(id) ON DELETE SET NULL, simulated INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX recordings_path ON recordings(path);
CREATE TABLE alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, time REAL NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
    message TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '', delivered TEXT NOT NULL DEFAULT '',
    acknowledged REAL
);
CREATE INDEX alerts_ref ON alerts(kind, reference);
