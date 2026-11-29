"""Alert policy: thresholds, cooldown, quiet hours, repetition and history.

Delivery is delegated (desktop pop-up and sound callables), so the policy works
identically in every visualisation mode and when minimised. Alerts never affect
recording.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime

from app.notifications.alert_history import AlertHistory
from app.utilities.time_utils import display
from app.utilities.unit_conversion import haversine_km

log = logging.getLogger(__name__)
USGS_MAX_AGE = 3600.0


def in_quiet_hours(start: str, end: str, now: datetime) -> bool:
    try:
        a, b = (datetime.strptime(x.strip(), "%H:%M").time() for x in (start, end))
    except ValueError:
        log.warning("Quiet hours must be written HH:MM")
        return False
    current = now.time()
    if a <= b:
        return a <= current < b
    return current >= a or current < b


class NotificationManager:
    def __init__(self, repository, settings, clock=time.time):
        self.repository = repository
        self.history = AlertHistory(repository)
        self.settings = settings
        self.clock = clock
        self.desktop = None        # callable(title, message)
        self.sound = None          # callable() plays the alert sound once
        self.silence = None        # callable() stops any sound
        self.active: dict | None = None
        self._last: dict[str, float] = {}
        self._next_repeat = 0.0
        self._lock = threading.RLock()

    def local_event(self, event) -> bool:
        cfg = self.settings.section("alerts")
        if not cfg["local_enabled"] or event.peak_ratio < cfg["local_min_ratio"]:
            return False
        sim = "SIMULATION – " if event.simulated else ""
        message = (f"{display(event.start)} on {event.nslc}, STA/LTA {event.peak_ratio:.1f}. "
                   "Local detection; not a confirmed earthquake.")
        return self._raise("local", f"{sim}Local seismic detection", message, str(event.id), cfg["local_cooldown"])

    def usgs_events(self, events, station) -> int:
        cfg = self.settings.section("alerts")
        if not cfg["usgs_enabled"]:
            return 0
        sent = 0
        for event in sorted(events, key=lambda e: e.magnitude or 0, reverse=True):
            if event.magnitude is None or event.magnitude < cfg["usgs_min_magnitude"]:
                continue
            if self.clock() - event.time > USGS_MAX_AGE or self.history.contains("usgs", event.id):
                continue
            if cfg["usgs_radius_km"] > 0:
                if not station.has_coordinates:
                    continue
                if haversine_km(station.latitude, station.longitude, event.latitude,
                                event.longitude) > cfg["usgs_radius_km"]:
                    continue
            sent += self._raise("usgs", f"USGS: M {event.magnitude:.1f} earthquake",
                                f"{event.place} at {display(event.time)}", event.id, cfg["usgs_cooldown"])
        return sent

    def _raise(self, kind, title, message, reference, cooldown) -> bool:
        with self._lock:
            now = self.clock()
            if now - self._last.get(kind, -1e18) < cooldown:
                return False
            self._last[kind] = now
            cfg = self.settings.section("alerts")
            quiet = cfg["quiet_enabled"] and in_quiet_hours(
                cfg["quiet_start"], cfg["quiet_end"], datetime.fromtimestamp(now))
            delivered = []
            if not quiet and cfg["desktop"] and self.desktop:
                self._call(self.desktop, title, message)
                delivered.append("desktop")
            if not quiet and cfg["sound"] and self.sound:
                self._call(self.sound)
                delivered.append("sound")
            if quiet:
                delivered.append("quiet hours")
            self.repository.add(now, kind, title, message, reference, ", ".join(delivered))
            self.active = {"title": title, "message": message, "since": now,
                           "repeat": cfg["repeat"] and "sound" in delivered}
            self._next_repeat = now + cfg["repeat_seconds"]
            return True

    def tick(self) -> None:
        with self._lock:
            alarm = self.active
            if not alarm:
                return
            cfg = self.settings.section("alerts")
            now = self.clock()
            if not alarm["repeat"]:
                shown = cfg["display_seconds"]
                if shown and now - alarm["since"] >= shown:      # the history keeps it
                    self.active = None
                return
            if now - alarm["since"] > cfg["repeat_max_seconds"] or not cfg["sound"]:
                alarm["repeat"] = False
            elif now >= self._next_repeat and self.sound:
                self._call(self.sound)
                self._next_repeat = now + cfg["repeat_seconds"]

    def acknowledge(self) -> None:
        with self._lock:
            self.active = None
            self.repository.acknowledge_all(self.clock())
            if self.silence:
                self._call(self.silence)

    @staticmethod
    def _call(function, *args) -> None:
        try:
            function(*args)
        except Exception:
            log.exception("Alert delivery failed")
