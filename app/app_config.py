"""Application settings.

Every setting has a default, a type and (optionally) limits. The settings UI is
generated from :data:`SCHEMA`, so each visible control is backed by a real value.
"""
from __future__ import annotations

import copy
import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from app.utilities.platform_utils import default_recordings_dir

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    default: object
    kind: str                      # str|int|float|bool|choice|optfloat|path|file|text|color
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None
    help: str = ""


def _f(key, label, default, kind=None, choices=(), lo=None, hi=None, help=""):
    if kind is None:
        kind = ("bool" if isinstance(default, bool) else "choice" if choices else
                "int" if isinstance(default, int) else "float" if isinstance(default, float) else "str")
    return Field(key, label, default, kind, tuple(choices), lo, hi, help)


PALETTES = ("Inferno", "Magma", "Plasma", "Viridis", "Rainbow", "Grayscale", "Blue/White", "Seismic", "Custom")
CHANNEL_COLORS = "EHZ=#5aa9ff,EHN=#a78bfa,EHE=#4fd1c5,ENZ=#f6ad55,ENN=#fc8181,ENE=#9ae6b4,HDF=#f687b3,SHZ=#5aa9ff"

SCHEMA: dict[str, tuple[str, tuple[Field, ...]]] = {
    "general": ("General", (
        _f("autoconnect", "Connect on startup", False),
        _f("start_mode", "Mode at startup", "last", choices=("last", "digital", "drum")),
        _f("log_level", "Log level", "INFO", choices=("DEBUG", "INFO", "WARNING", "ERROR")),
        _f("memory_limit_mb", "Waveform memory limit (MB)", 256, lo=16, hi=4096),
        _f("buffer_seconds", "Rolling buffer length (s)", 3600, lo=60, hi=86400),
        _f("minimize_to_tray", "Keep running in tray when window is closed", False),
    )),
    "connection": ("Raspberry Shake", (
        _f("mode", "Acquisition mode", "udp", choices=("seedlink", "udp", "failover", "both", "simulation"),
           help="'simulation' generates synthetic test data and is clearly labelled as such."),
        _f("preferred", "Preferred source", "udp", choices=("udp", "seedlink"),
           help="Primary source for failover; initially selected source for 'both'."),
        _f("failover_seconds", "Fail over after silence (s)", 10.0, lo=2, hi=600),
        _f("seedlink_host", "SeedLink host", "rs.local"),
        _f("seedlink_port", "SeedLink port", 18000, lo=1, hi=65535),
        _f("channels", "Channels (comma separated)", "EHZ,EHN,EHE,ENZ,ENN,ENE,HDF",
           help="Only channels your instrument actually sends will appear."),
        _f("timeout_seconds", "Connection timeout (s)", 10.0, lo=1, hi=300),
        _f("reconnect_seconds", "Initial reconnect delay (s)", 2.0, lo=0.1, hi=300),
        _f("udp_host", "UDP listen address", "0.0.0.0"),
        _f("udp_port", "UDP port", 8888, lo=1, hi=65535),
        _f("udp_sample_rate", "UDP sample rate (0 = detect)", 0.0, lo=0, hi=1000),
        _f("reorder_seconds", "Reorder window (s)", 1.0, lo=0, hi=30),
    )),
    "station": ("Station", (
        _f("network", "Network code", "AM"),
        _f("code", "Station code", "R0000"),
        _f("location", "Location code", "00"),
        _f("latitude", "Latitude (°)", None, kind="optfloat", lo=-90, hi=90),
        _f("longitude", "Longitude (°)", None, kind="optfloat", lo=-180, hi=180),
        _f("elevation_m", "Elevation (m)", None, kind="optfloat", lo=-500, hi=9000),
        _f("model", "Instrument model", "RS1D V7+", choices=(
            "RS1D V7+", "RS1D V6", "RS1D V4/V5", "RS3D V5+", "RS3D V3", "RS4D V6+", "RS4D V5", "RS4D V4",
            "RS&BOOM", "RBOOM", "Custom")),
        _f("velocity_sensitivity", "Custom velocity sensitivity (counts per m/s)", 3.9965e8, lo=1.0, hi=1e13),
        _f("acceleration_sensitivity", "Custom acceleration sensitivity (counts per m/s²)", 3.845e5, lo=1.0, hi=1e13),
        _f("pressure_sensitivity", "Custom pressure sensitivity (counts per Pa)", 56000.0, lo=1.0, hi=1e13),
    )),
    "waveform": ("Waveform", (
        _f("window_seconds", "Time window (s)", 60.0, lo=1, hi=86400),
        _f("units", "Display units", "counts", choices=("counts", "physical")),
        _f("autoscale", "Automatic amplitude scaling", True),
        _f("manual_amplitude", "Manual half-range (display units)", 5000.0, lo=1e-12, hi=1e12),
        _f("line_width", "Line thickness (px)", 1.0, lo=0.5, hi=6),
        _f("colors", "Channel colors (CH=#rrggbb, …)", CHANNEL_COLORS),
        _f("hidden_channels", "Hidden channels (comma separated)", ""),
        _f("remove_mean", "Remove mean (display only)", True),
        _f("filter_enabled", "Band-pass filter (display only)", False),
        _f("filter_low", "Low corner (Hz)", 0.7, lo=0.01, hi=500),
        _f("filter_high", "High corner (Hz)", 10.0, lo=0.02, hi=500),
        _f("refresh_hz", "Display refresh rate (Hz)", 10.0, lo=1, hi=60),
        _f("background", "Background color", "#0b0e14", kind="color"),
        _f("show_grid", "Show grid", True),
    )),
    "spectrogram": ("Spectrogram", (
        _f("channel", "Channel (blank = first visible)", ""),
        _f("fft_size", "FFT size (samples)", 256, kind="choice",
           choices=(64, 128, 256, 512, 1024, 2048, 4096)),
        _f("overlap", "Overlap fraction", 0.75, lo=0.0, hi=0.95),
        _f("window", "Window function", "hann", choices=("hann", "hamming", "blackman")),
        _f("scale", "Frequency scale", "linear", choices=("linear", "log")),
        _f("fmin", "Minimum frequency (Hz)", 0.0, lo=0, hi=500),
        _f("fmax", "Maximum frequency (Hz, 0 = Nyquist)", 0.0, lo=0, hi=500),
        _f("db_min", "Minimum dB", -20.0, lo=-300, hi=300),
        _f("db_max", "Maximum dB", 60.0, lo=-300, hi=300),
        _f("sensitivity_db", "Sensitivity (dB, higher shows weaker signals)", 0.0, lo=-80, hi=80),
        _f("palette", "Color palette", "Inferno", choices=PALETTES),
        _f("custom_palette", "Custom palette colors (low to high)", "#000000,#1e3a8a,#7c3aed,#f8fafc"),
        _f("station_palette", "Station windows: default color palette", "Inferno", choices=PALETTES),
    )),
    "map": ("Map", (
        _f("local_radius_km", "Local map radius (km)", 300.0, lo=1, hi=20040),
        _f("show_filters", "Show the filter and zoom controls above the map", False),
        _f("show_faults", "Show fault lines", False),
        _f("show_stations", "Show other stations on the map", True),
        _f("show_radius", "Show the local radius circle", True),
        _f("auto_zoom", "Automatic zoom", "automatic",
           choices=("off", "fit_all", "fit_selected", "fit_radius", "follow_newest", "automatic")),
        _f("suspend_seconds", "Pause auto zoom after manual interaction (s)", 60.0, lo=5, hi=3600),
        _f("use_online_tiles", "Use online map tiles", False,
           help="Off: bundled offline country map. Check your tile provider's usage policy."),
        _f("tile_url", "Tile URL template", "https://tile.openstreetmap.org/{z}/{x}/{y}.png"),
        _f("tile_attribution", "Tile attribution", "© OpenStreetMap contributors"),
        _f("tile_cache_mb", "Tile cache size (MB)", 200, lo=0, hi=4096),
        _f("renderer", "Map renderer", "auto", choices=("auto", "maplibre", "basic"),
           help="Takes effect after restart."),
    )),
    "network": ("Live Stations", (
        _f("enabled", "Follow nearby professional stations", False,
           help="Streams open real-time data from EarthScope (USGS and regional networks)."),
        _f("radius_km", "Search radius around your station (km)", 400.0, lo=1, hi=20040,
           help="20040 km reaches the whole world."),
        _f("spread_stations", "Space stations out", True,
           help="Only stations that are streaming are used. Beyond the keep-all radius, a station is used only if "
                "it is at least the spacing from every nearer one."),
        _f("spread_km", "Minimum spacing between stations (km; 10 miles is 16.1)", 16.1, lo=0, hi=20040),
        _f("keep_all_km", "Use every station within (km of your station)", 50.0, lo=0, hi=20040),
        _f("max_stations", "Number of stations (0 = all that remain)", 0, lo=0, hi=1000000,
           help="Many stations take longer to connect and use more network, processor and memory."),
        _f("min_stations", "Stations needed to estimate an earthquake", 5, lo=4, hi=1000,
           help="Fewer finds smaller events but gives more false estimates."),
        _f("trigger_ratio", "Station trigger threshold (STA/LTA)", 5.0, lo=2.5, hi=30),
        _f("show_waves", "Draw expanding wave circles", True),
        _f("notify", "Desktop notification for a new estimate", True),
        _f("server", "SeedLink server", "rtserve.earthscope.org"),
        _f("port", "SeedLink port", 18000, lo=1, hi=65535),
        _f("station_url", "Station web service", "https://service.earthscope.org/fdsnws/station/1/query"),
    )),
    "usgs": ("USGS", (
        _f("enabled", "Retrieve USGS earthquake data", True),
        _f("feed", "Recent feed", "all_day", choices=(
            "all_hour", "all_day", "all_week", "1.0_day", "2.5_day", "2.5_week", "4.5_day", "4.5_week",
            "significant_month"),
           help="Smallest magnitude and time span: all_day is every reported earthquake of the past day."),
        _f("interval_seconds", "Update interval (s)", 60.0, lo=15, hi=3600,
           help="USGS renews its lists about once a minute: checking more often only shortens the wait after a "
                "change, and uses more data."),
        _f("timeout_seconds", "Request timeout (s)", 15.0, lo=3, hi=120),
    )),
    "detection": ("Earthquake Detection", (
        _f("enabled", "Enable STA/LTA detection", True),
        _f("channels", "Channels to monitor", "EHZ,SHZ"),
        _f("sta_seconds", "STA window (s)", 1.0, lo=0.05, hi=60),
        _f("lta_seconds", "LTA window (s)", 30.0, lo=1, hi=600),
        _f("on_threshold", "Trigger threshold", 4.0, lo=1.05, hi=100),
        _f("off_threshold", "Deactivation threshold", 1.5, lo=0.1, hi=100),
        _f("min_trigger_seconds", "Minimum trigger duration (s)", 0.5, lo=0, hi=60),
        _f("min_event_seconds", "Minimum event duration (s)", 2.0, lo=0, hi=600),
        _f("max_event_seconds", "Maximum event duration (s)", 300.0, lo=5, hi=7200),
        _f("separation_seconds", "Event separation (s)", 20.0, lo=0, hi=3600),
        _f("filter_enabled", "Band-pass before detection", True),
        _f("filter_low", "Low corner (Hz)", 0.7, lo=0.01, hi=500),
        _f("filter_high", "High corner (Hz)", 9.0, lo=0.02, hi=500),
        _f("clip_level", "Clip level (counts)", 8388000, lo=1, hi=2147483647),
        _f("channel_overrides", "Per-channel overrides (JSON)", "{}", kind="text",
           help='Example: {"ENZ": {"on_threshold": 6, "sta_seconds": 0.5}}'),
        _f("coincidence_enabled", "Require multi-channel coincidence", False),
        _f("coincidence_channels", "Channels required", 2, lo=2, hi=8),
        _f("coincidence_seconds", "Coincidence window (s)", 2.0, lo=0.1, hi=60),
        _f("match_enabled", "Match detections against USGS", True),
        _f("match_p_tolerance", "P arrival tolerance (s)", 15.0, lo=1, hi=300),
        _f("match_window_extra", "Possible-match extra window (s)", 120.0, lo=0, hi=3600),
        _f("match_max_distance_km", "Maximum match distance (km)", 20000.0, lo=10, hi=20040),
    )),
    "alerts": ("Alerts", (
        _f("local_enabled", "Alerts for local detections", True),
        _f("local_min_ratio", "Local alert minimum STA/LTA ratio", 5.0, lo=1, hi=1000),
        _f("local_cooldown", "Local cooldown (s)", 60.0, lo=0, hi=86400),
        _f("usgs_enabled", "Alerts for USGS earthquakes", False),
        _f("usgs_min_magnitude", "USGS minimum magnitude", 4.5, lo=-1, hi=10),
        _f("usgs_radius_km", "USGS radius from station (km, 0 = worldwide)", 0.0, lo=0, hi=20040),
        _f("usgs_cooldown", "USGS cooldown (s)", 60.0, lo=0, hi=86400),
        _f("display_seconds", "Clear an alert from the screen after (s, 0 = until acknowledged)", 30.0,
           lo=0, hi=86400, help="The alert stays in the history. A repeating alarm stays until it stops."),
        _f("desktop", "Desktop notifications", True),
        _f("sound", "Audible alerts", True),
        _f("sound_file", "Custom alert sound (WAV)", "", kind="file"),
        _f("volume", "Alert volume", 0.8, lo=0, hi=1),
        _f("repeat", "Repeat alarm until acknowledged", False),
        _f("repeat_seconds", "Repeat interval (s)", 5.0, lo=1, hi=300),
        _f("repeat_max_seconds", "Stop repeating after (s)", 300.0, lo=5, hi=86400),
        _f("quiet_enabled", "Quiet hours (silences sound and pop-ups)", False),
        _f("quiet_start", "Quiet hours start (local HH:MM)", "22:00"),
        _f("quiet_end", "Quiet hours end (local HH:MM)", "07:00"),
    )),
    "drum": ("Drum Calibration", (
        _f("profile", "Calibration profile", "Default (raw counts)"),
        _f("channel", "Channel (blank = first available)", ""),
        _f("rpm", "Drum speed (revolutions per minute)", 1.0, lo=0.001, hi=60,
           help="Recording time scale = 60 / RPM seconds per revolution."),
        _f("circumference_mm", "Drum circumference (mm)", 600.0, lo=100, hi=3000),
        _f("width_mm", "Paper width (mm)", 300.0, lo=50, hi=1500),
        _f("advance_mm", "Paper advance per revolution (mm)", 10.0, lo=0.5, hi=200),
        _f("chart_mode", "Chart mode", "helical", choices=("helical", "stepped")),
        _f("rotation", "Rotation (front of drum moves)", "up", choices=("up", "down")),
        _f("sheet_start", "Where the needle starts", "time of day", choices=("time of day", "left edge"),
           help="Time of day: each place on the paper is a fixed UTC time. Left edge: a new sheet begins "
                "when data first arrive and whenever the speed or paper size changes."),
        _f("amplitude_gain", "Amplitude gain (display only)", 1.0, lo=0.001, hi=1000),
        _f("zero_adjust_mm", "Needle zero adjustment (mm)", 0.0, lo=-50, hi=50),
        _f("full_travel", "Full needle travel", True,
           help="Only the edges of the paper stop the needle. Switch off to use the maximum below."),
        _f("max_deflection_mm", "Maximum stylus deflection (mm)", 15.0, lo=0.5, hi=200),
        _f("auto_zero_seconds", "Auto-zero window (s, 0 = off)", 10.0, lo=0, hi=120),
        _f("damping", "Stylus damping ratio (0 = off)", 0.7, lo=0, hi=2),
        _f("pen_frequency", "Stylus natural frequency (Hz)", 15.0, lo=0.5, hi=45),
        _f("grid_minor_seconds", "Fine grid spacing (s)", 1.0, lo=0.1, hi=3600),
        _f("grid_major_seconds", "Major grid spacing (s)", 10.0, lo=0.5, hi=3600),
        _f("grid_axial_mm", "Grid spacing across paper (mm)", 5.0, lo=1, hi=100),
        _f("trace_px", "Trace thickness (px)", 2.2, lo=0.5, hi=8),
        _f("trace_color", "Trace color", "#101828", kind="color"),
        _f("playback_speed", "Playback speed", 1.0, lo=0.1, hi=1000),
        _f("renderer", "Renderer", "auto", choices=("auto", "3d", "2d")),
        _f("view", "Camera view", "perspective", choices=("perspective", "front", "side", "closeup")),
        _f("follow_needle", "Keep the needle centered", False),
        _f("rotated", "Drum turned on its side (trace runs left to right)", False),
        _f("digital_panel", "Show the drum on the digital screen", False),
        _f("panel_view", "Digital screen drum: camera view", "front",
           choices=("perspective", "front", "side", "closeup")),
        _f("panel_follow", "Digital screen drum: keep the needle centered", False),
        _f("panel_rotated", "Digital screen drum: turned on its side", False),
    )),
    "recording": ("Recording", (
        _f("continuous", "Continuous recording", False),
        _f("event_recording", "Record detected events", True),
        _f("pre_trigger_seconds", "Pre-trigger buffer (s)", 30.0, lo=0, hi=600),
        _f("post_trigger_seconds", "Post-trigger recording (s)", 60.0, lo=0, hi=3600),
        _f("flush_seconds", "Write to disk every (s)", 5.0, lo=0.2, hi=60),
        _f("retention_days", "Delete continuous data older than (days, 0 = keep)", 0, lo=0, hi=36500),
    )),
    "audio": ("Audio", (
        _f("speed", "Time compression factor", 100.0, lo=1, hi=2000),
        _f("pitch", "Additional pitch factor", 1.0, lo=0.25, hi=4),
        _f("gain", "Audio gain", 1.0, lo=0, hi=20),
        _f("loop", "Loop playback", False),
        _f("sample_rate", "Output sample rate (Hz)", 44100, kind="choice", choices=(22050, 44100, 48000)),
        _f("playback_rate", "Playback sample rate (lower is slower)", "normal", kind="choice",
           choices=("normal", "32000", "22050", "16000", "11025", "8000", "5512", "4000")),
    )),
    "storage": ("Storage", (
        _f("recordings_dir", "Recordings folder (blank = default)", "", kind="path"),
        _f("min_free_mb", "Stop continuous recording below free space (MB)", 500, lo=0, hi=1000000),
        _f("backup_on_start", "Back up database at startup", True),
        _f("backups_to_keep", "Database backups to keep", 5, lo=1, hi=100),
    )),
    "appearance": ("Appearance", (
        _f("accent", "Accent color", "#2f6fed", kind="color"),
        _f("secondary", "Secondary accent", "#7c6cf2", kind="color"),
        _f("font_size", "Interface font size (pt)", 10, lo=8, hi=20),
    )),
}


def defaults() -> dict:
    return {section: {f.key: f.default for f in fields} for section, (_, fields) in SCHEMA.items()}


def coerce(field: Field, value):
    """Validate a value against its field; raises ValueError when unusable."""
    if field.kind == "optfloat":
        if value in (None, ""):
            return None
        value = float(value)
    elif field.kind == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{field.key}: expected true/false")
        return value
    elif field.kind == "int":
        value = int(value)
    elif field.kind == "float":
        value = float(value)
    elif field.kind == "choice":
        if value not in field.choices:
            raise ValueError(f"{field.key}: {value!r} is not one of {field.choices}")
        return value
    else:
        if not isinstance(value, str):
            raise ValueError(f"{field.key}: expected text")
        return value
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"{field.key}: not a finite number")
    if field.minimum is not None:
        value = max(value, type(value)(field.minimum))
    if field.maximum is not None:
        value = min(value, type(value)(field.maximum))
    return value


# stored by earlier versions; now kept per station, so older profiles may still contain them
RETIRED = {("spectrogram", name) for name in ("station_db_min", "station_db_max", "station_sensitivity_db")}


class Settings:
    """Thread safe settings store, saved automatically on every change."""

    def __init__(self, preferences=None):
        self._prefs = preferences
        self._lock = threading.RLock()
        self._data = defaults()
        self._listeners: list = []
        if preferences is not None:
            for section in SCHEMA:
                stored = preferences.get(f"settings.{section}", {})
                self._apply(section, stored, strict=False)

    def _field(self, section: str, key: str) -> Field:
        for field in SCHEMA[section][1]:
            if field.key == key:
                return field
        raise KeyError(f"{section}.{key}")

    def _apply(self, section: str, values: dict, strict: bool = True) -> list[str]:
        changed = []
        for key, value in values.items():
            try:
                value = coerce(self._field(section, key), value)
            except (KeyError, ValueError, TypeError) as exc:
                if strict:
                    raise ValueError(str(exc)) from exc
                log.warning("Ignoring stored setting %s.%s: %s", section, key, exc)
                continue
            if self._data[section][key] != value:
                self._data[section][key] = value
                changed.append(key)
        return changed

    def get(self, section: str, key: str):
        with self._lock:
            return self._data[section][key]

    def section(self, section: str) -> dict:
        with self._lock:
            return dict(self._data[section])

    def set(self, section: str, **values) -> None:
        with self._lock:
            changed = self._apply(section, values)
            if changed and self._prefs is not None:
                self._prefs.set(f"settings.{section}", self._data[section])
        if changed:
            for listener in list(self._listeners):
                listener(section, changed)

    def subscribe(self, listener) -> None:
        self._listeners.append(listener)

    def restore_defaults(self, section: str) -> None:
        self.set(section, **defaults()[section])

    def recordings_dir(self) -> Path:
        text = self.get("storage", "recordings_dir")
        return Path(text).expanduser() if text else default_recordings_dir()

    def export_profile(self, path: Path) -> None:
        with self._lock:
            payload = {"application": "SeisStation", "version": 1, "settings": copy.deepcopy(self._data)}
        Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def import_profile(self, path: Path) -> None:
        """Validate the whole file first so a bad profile changes nothing."""
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            if payload.get("application") not in ("SeisStation", "SEISMOGRAPH"):   # old name too
                raise ValueError("not a SeisStation configuration profile")
            incoming = payload["settings"]
            for section, values in incoming.items():
                if section not in SCHEMA:
                    raise ValueError(f"unknown section {section}")
                for key, value in list(values.items()):
                    if (section, key) in RETIRED:
                        del values[key]
                        continue
                    coerce(self._field(section, key), value)
        except (OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid configuration profile: {exc}") from exc
        for section, values in incoming.items():
            self.set(section, **values)
