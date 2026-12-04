"""Application core shared by every view. Has no Qt dependency.

Views only read from the controller; switching visualisation modes therefore
cannot affect acquisition, detection or recording.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from pathlib import Path

from app.acquisition.acquisition_manager import AcquisitionManager
from app.acquisition.channel_registry import ChannelRegistry
from app.acquisition.data_buffer import DataBuffer
from app.app_config import Settings
from app.database.database import Database
from app.database.repositories import Repositories
from app.integrations.usgs_client import UsgsClient, UsgsError
from app.integrations.usgs_service import UsgsService
from app.network.monitor import NetworkMonitor
from app.models.calibration_profile import CalibrationProfile
from app.models.station import Station
from app.notifications.notification_manager import NotificationManager
from app.processing import event_matcher
from app.processing.calibration import sensitivity_for
from app.processing.event_detector import EventDetector
from app.recording.recording_manager import RecordingManager
from app.utilities.platform_utils import data_dir

log = logging.getLogger(__name__)
REMATCH_AGE = 6 * 3600.0


class AppController:
    def __init__(self, home: Path | None = None, usgs_client: UsgsClient | None = None):
        self.home = Path(home) if home else data_dir()
        self.db = Database(self.home / "seismograph.db")
        self.repos = Repositories(self.db)
        self.settings = Settings(self.repos.preferences)
        self.db.backups_to_keep = self.settings.get("storage", "backups_to_keep")
        if self.settings.get("storage", "backup_on_start"):
            try:
                self.db.backup()
            except Exception:
                log.exception("Database backup failed")
        self._listeners: list = []
        self._ensure_calibration_profiles()
        general = self.settings.section("general")
        self.buffer = DataBuffer(general["buffer_seconds"], general["memory_limit_mb"] * 1024 * 1024)
        self.registry = ChannelRegistry(self.repos.channels)
        self.acquisition = AcquisitionManager(self.buffer, self.registry)
        self.recorder = RecordingManager(self.settings.recordings_dir(), self.repos,
                                         self._recording_config(), self._recording_finished)
        self.detector = EventDetector(self.settings.section("detection"), self._detector_event)
        self._pending_detection: dict | None = None
        self._cancelled: set[int] = set()
        self.network = NetworkMonitor(lambda: self.settings.section("network"), self.station,
                                      lambda estimate, new: self.publish("network_estimate", (estimate, new)))
        self.acquisition.consumers += [self.recorder.submit, self._detect, self._share_with_network]
        self.acquisition.tickers += [self._tick]
        self.notifications = NotificationManager(self.repos.alerts, self.settings)
        self.usgs = UsgsService(self.repos.usgs, self.settings, usgs_client, self._usgs_updated)
        self._match_queue: queue.Queue = queue.Queue()
        self._match_thread = threading.Thread(target=self._matcher, name="matcher", daemon=True)
        self._match_thread.start()
        self.settings.subscribe(self._settings_changed)
        self.show_station(self.repos.preferences.get("ui.main_station", ""))
        self.recorder.recover()
        self._drop_implausible_matches()
        self._closed = False

    # ---- events to the user interface (called from worker threads) -------
    def subscribe(self, listener) -> None:
        self._listeners.append(listener)

    def publish(self, topic: str, payload=None) -> None:
        for listener in list(self._listeners):
            try:
                listener(topic, payload)
            except Exception:
                log.exception("Listener failed for %s", topic)

    # ---- configuration -----------------------------------------------------
    def station(self) -> Station:
        s = self.settings.section("station")
        if self.settings.get("connection", "mode") == "simulation":
            return Station("XX", "SIMUL", "00", s["latitude"], s["longitude"], s["elevation_m"], s["model"])
        return Station(s["network"].strip().upper(), s["code"].strip().upper(), s["location"].strip(),
                       s["latitude"], s["longitude"], s["elevation_m"], s["model"])

    def sensitivity(self, channel: str) -> float | None:
        return sensitivity_for(channel, self.settings.section("station"))

    def _recording_config(self) -> dict:
        return {**self.settings.section("recording"),
                "min_free_mb": self.settings.get("storage", "min_free_mb")}

    def _ensure_calibration_profiles(self) -> None:
        if self.repos.calibrations.load_profile(CalibrationProfile().name) is None:
            self.repos.calibrations.save_profile(CalibrationProfile())
            self.repos.calibrations.save_profile(CalibrationProfile(
                name="Ground velocity (RS1D V7+ nominal)", input_units="physical",
                sensitivity=3.9965e8, mm_per_unit=8.0e5))

    def calibration(self) -> CalibrationProfile:
        return self.repos.calibrations.load_profile(self.settings.get("drum", "profile")) or CalibrationProfile()

    def _settings_changed(self, section: str, keys: list[str]) -> None:
        if section == "detection" and any(not k.startswith("match_") for k in keys):
            self._reconfigure_detector = True
            if not self.acquisition.running:
                self._tick()
        if section == "recording" or (section == "storage" and {"recordings_dir", "min_free_mb"} & set(keys)):
            self.recorder.configure(self.settings.recordings_dir(), self._recording_config())
        if section == "connection" and "preferred" in keys and self.acquisition.mode == "both":
            # switch live between configured sources; acquired data are kept
            preferred = self.settings.get("connection", "preferred")
            self.acquisition.preferred = preferred
            self.acquisition.select_source(preferred)
        if section == "general":
            self.buffer.seconds = self.settings.get("general", "buffer_seconds")
            self.buffer.memory_limit = self.settings.get("general", "memory_limit_mb") * 1024 * 1024
        if section == "storage":
            self.db.backups_to_keep = self.settings.get("storage", "backups_to_keep")
        if section == "network" and "enabled" in keys and not self.settings.get("network", "enabled"):
            self.show_station("")
        restart = {"enabled", "radius_km", "max_stations", "spread_stations", "spread_km", "keep_all_km", "trigger_ratio", "server", "port", "station_url"}
        moved = section == "station" and {"latitude", "longitude"} & set(keys)
        if (section == "network" and restart & set(keys)) or (moved and self.settings.get("network", "enabled")):
            self.apply_network()
        self.publish("settings", (section, keys))

    _reconfigure_detector = False

    # ---- live stations ---------------------------------------------------
    def apply_network(self) -> None:
        """Start, restart or stop following other stations according to the settings."""
        if self.settings.get("network", "enabled"):
            self.network.start()
        else:
            self.network.stop()

    # ---- the station on the main display ---------------------------------
    main_station = ""            # "" = the user's own station, otherwise "NET.STA" of a live station

    def show_station(self, key: str) -> None:
        """Choose whose data the main waveform, spectrogram and drum show.

        Only the display changes: recording, detection and alerts stay with the
        user's own station. Other stations need live stations to be on.
        """
        if not self.settings.get("network", "enabled"):
            key = ""
        changed = key != self.main_station
        self.main_station = key
        self.network.focus(key, self.buffer.seconds)
        self.repos.preferences.set("ui.main_station", key)
        if changed:
            self.publish("main_station", key)

    def live_source(self) -> tuple[DataBuffer, bool]:
        """The data for the live displays, and whether they come from a network station."""
        if self.main_station:
            return self.network.focus_buffer, True
        return self.buffer, False

    def _share_with_network(self, segments) -> None:
        for seg in segments:
            self.network.add_home_segment(seg)

    # ---- connection ------------------------------------------------------
    def connect_station(self) -> None:
        connection = self.settings.section("connection")
        station = self.station()
        self.detector.finish()
        self.detector.configure(self.settings.section("detection"))
        simulating = connection["mode"] == "simulation"
        # Simulated and real data must never share a buffer.
        if any(c.startswith("XX.SIMUL") != simulating for c in self.buffer.channels()):
            self.buffer.clear()
        self.repos.connections.save("last", connection)
        self.repos.stations.save(station.label, self.settings.section("station"))
        self.acquisition.start(connection, station)
        self.publish("connection", True)

    def disconnect_station(self) -> None:
        self.acquisition.stop()
        self.detector.finish()
        self.publish("connection", False)

    @property
    def simulating(self) -> bool:
        return self.acquisition.running and self.acquisition.mode == "simulation"

    # ---- detection -------------------------------------------------------
    def _detect(self, segments) -> None:
        if self._reconfigure_detector:
            self._reconfigure_detector = False
            self.detector.configure(self.settings.section("detection"))
        for seg in segments:
            self.detector.process(seg)

    def _tick(self) -> None:
        if self._reconfigure_detector:
            self._reconfigure_detector = False
            self.detector.configure(self.settings.section("detection"))
        self.detector.tick()
        self.notifications.tick()
        event = self._pending_detection
        if event is not None:
            current = self.detector.event
            if current is not None and current.id == event.id:
                self._maybe_alert(current)

    def _metadata(self) -> dict:
        station = self.station()
        channels = {c.split(".")[-1] for c in self.buffer.channels()}
        return {"station": {"network": station.network, "code": station.code, "location": station.location,
                            "latitude": station.latitude, "longitude": station.longitude,
                            "elevation_m": station.elevation_m, "model": station.model},
                "sensitivities": {c: self.sensitivity(c) for c in channels},
                "sensitivity_note": "nominal values in counts per SI unit; samples are raw counts"}

    def _detector_event(self, kind: str, event) -> None:
        if kind == "start":
            self.repos.events.save(event)
            pre = self.settings.get("recording", "pre_trigger_seconds")
            folder = self.recorder.start_event(event, self.buffer.snapshot(event.start - pre), self._metadata())
            if folder:
                event.recording_path, event.recording_status = str(folder), "recording"
                self.repos.events.save(event)
            self._pending_detection = event
            self._maybe_alert(event)
            self.publish("event_start", event)
            return
        stored = self.repos.events.get(event.id)
        if stored:  # keep review edits and recording state
            event.review_status, event.notes = stored.review_status, stored.notes
            event.recording_path = stored.recording_path or event.recording_path
            event.recording_status = stored.recording_status
        self._maybe_alert(event)
        self._pending_detection = None
        if kind == "cancel":
            # Too short to count as an event: the data stay recorded but are marked.
            event.review_status = "short trigger"
        self.repos.events.save(event)
        details = {"detection": {"start_epoch": event.start, "end_epoch": event.end,
                                 "peak_amplitude_counts": event.peak_amplitude,
                                 "peak_sta_lta": event.peak_ratio, "channels": event.channels,
                                 "clipped": event.clipped, "data_gap": event.data_gap,
                                 "below_minimum_duration": kind == "cancel"}}
        self.recorder.end_event(event, details)
        if kind == "end" and self.settings.get("detection", "match_enabled"):
            self._match_queue.put((event.id, True))
        self.publish("event_end", event)

    _alerted: int | None = None

    def _maybe_alert(self, event) -> None:
        if event.id != self._alerted and self.notifications.local_event(event):
            self._alerted = event.id
            self.publish("alert", None)

    def _recording_finished(self, key, info: dict, folder: Path) -> None:
        self.publish("recording_finished", (key, str(folder)))

    # ---- manual recording -----------------------------------------------
    @property
    def manual_recording(self) -> bool:
        return self._manual

    _manual = False

    def start_manual_recording(self) -> Path:
        now = time.time()
        bounds = self.buffer.bounds()
        latest = bounds[1] if bounds and now - bounds[1] < 60 else now
        self._manual = True
        return self.recorder.start_manual([], latest, self._metadata(), self.simulating)

    def stop_manual_recording(self) -> None:
        bounds = self.buffer.bounds()
        self._manual = False
        self.recorder.stop_manual(bounds[1] if bounds else time.time())

    # ---- USGS matching -----------------------------------------------------
    def _usgs_updated(self, new, updated, from_feed) -> None:
        if from_feed:
            if self.notifications.usgs_events(new, self.station()):
                self.publish("alert", None)
        if (new or updated) and from_feed and self.settings.get("detection", "match_enabled"):
            # catalogue entries usually appear minutes after a detection
            for event in self.repos.events.search(start=time.time() - REMATCH_AGE, limit=50):
                if event.end is not None:
                    self._match_queue.put((event.id, False))
        self.publish("usgs", (len(new), updated))

    def match_event(self, event_id: int, query_catalogue: bool = False) -> list:
        event = self.repos.events.get(event_id)
        station = self.station()
        if event is None or not station.has_coordinates:
            return []
        cfg = self.settings.section("detection")
        window = dict(start=event.start - event_matcher.MAX_TRAVEL - cfg["match_window_extra"],
                      end=event.start + cfg["match_p_tolerance"])
        if query_catalogue and self.settings.get("usgs", "enabled") and not event.simulated:
            try:
                self.usgs.query_now(min_magnitude=1.0, limit=2000, **window)
            except UsgsError as exc:
                log.warning("Catalogue refresh for matching failed: %s", exc)
        matches = [] if event.simulated else event_matcher.match_event(
            event.start, station.latitude, station.longitude, self.repos.usgs.search(**window),
            p_tolerance=cfg["match_p_tolerance"], extra=cfg["match_window_extra"],
            max_distance_km=cfg["match_max_distance_km"])
        if self.repos.events.get(event_id):
            self.repos.associations.replace(event_id, matches)
        self.publish("matches", event_id)
        return matches

    def _drop_implausible_matches(self) -> None:
        """Earlier versions also stored matches with quakes too small for their distance."""
        quakes: dict = {}
        stale = []
        for row in self.repos.associations.all():
            key = row["usgs_id"]
            if key not in quakes:
                quakes[key] = self.repos.usgs.get(key)
            if quakes[key] and event_matcher.too_small(quakes[key].magnitude, row["distance_km"]):
                stale.append((row["event_id"], key))
        if stale:
            self.repos.associations.remove(stale)
            log.info("Removed %d USGS matches with quakes too small for their distance", len(stale))

    def request_match(self, event_id: int) -> None:
        self._match_queue.put((event_id, True))

    def _matcher(self) -> None:
        while True:
            item = self._match_queue.get()
            if item is None:
                return
            try:
                self.match_event(*item)
            except Exception:
                log.exception("Event matching failed")

    # ---- deletion ----------------------------------------------------------
    def delete_event(self, event_id: int, delete_files: bool = True) -> None:
        event = self.repos.events.get(event_id)
        if not event:
            return
        if self.detector.event and self.detector.event.id == event_id:
            raise ValueError("This event is still in progress")
        if delete_files and event.recording_path and Path(event.recording_path).exists():
            self.recorder.delete(event.recording_path)
        if delete_files:
            for rec in self.repos.recordings.all():
                if rec.path == event.recording_path:
                    self.repos.recordings.delete(rec.id)
        self.repos.events.delete(event_id)
        self.publish("events_changed", None)

    def delete_recording(self, recording) -> None:
        self.recorder.delete(recording.path)
        self.repos.recordings.delete(recording.id)
        if recording.event_id is not None and self.repos.events.get(recording.event_id):
            self.repos.events.update_fields(recording.event_id, recording_path="", recording_status="none")
        self.publish("events_changed", None)

    def shutdown(self) -> None:
        self.network.stop()
        if self._closed:
            return
        self._closed = True
        log.info("Shutting down")
        self.usgs.stop()
        self.acquisition.stop()
        self.detector.finish()
        self.recorder.close()
        self._match_queue.put(None)
        self._match_thread.join(5)
        self.db.close()
