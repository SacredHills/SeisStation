"""Follows nearby professional stations and estimates arriving waves (no Qt)."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

import numpy as np

from app.acquisition.data_buffer import DataBuffer
from app.models.waveform import Segment
from app.network import associator
from app.network.picker import Picker
from app.network.seedlink import NetworkSource
from app.network.stations import spread_out, choose, fetch_stations, live_streams
from app.utilities.unit_conversion import KM_PER_DEGREE, haversine_km

log = logging.getLogger(__name__)
LIVE_SECONDS = 90.0          # a station is "live" if data newer than this arrived
ESTIMATE_LIFETIME = 600.0
TRIGGER_SHOWN = 30.0
BUFFER_BYTES = 64 * 1024 * 1024
BYTES_PER_STATION = 160 * 1024       # room for a few minutes of one station's recent data
FOCUS_BYTES = 64 * 1024 * 1024       # longer history for the station on the main display
LOCATE_SECONDS = 0.5                 # longest one pass spends searching for sources
# picks farther apart than the travel time table reaches cannot be placed together
GROUP_KM = associator.MAX_DISTANCE_DEG * KM_PER_DEGREE


def station_key(seg: Segment) -> str:
    return ".".join(seg.nslc.split(".")[:2])


class NetworkMonitor:
    def __init__(self, config, home_station, on_estimate=None, clock=time.time,
                 fetch=fetch_stations, source_factory=NetworkSource, lookup=live_streams):
        """``config()`` returns the "network" settings; ``home_station()`` the user's station."""
        self.config, self.home_station = config, home_station
        self.on_estimate = on_estimate or (lambda estimate, new: None)
        self.clock, self.fetch, self.source_factory = clock, fetch, source_factory
        self.lookup = lookup
        self.buffer = DataBuffer(600.0, BUFFER_BYTES)
        self.focus_key = ""                  # the station shown on the main display
        self.focus_buffer = DataBuffer(3600.0, FOCUS_BYTES)
        self.stations: list = []
        self.estimates: list = []
        self.status = "Live stations are off"
        self.running = False
        self.source = None
        self._lock = threading.RLock()
        self._pickers: dict = {}
        self._picks: deque = deque(maxlen=100_000)
        self._index: dict = {}               # key -> station, rebuilt when the list is replaced
        self._indexed = None
        self._tried: set = set()             # pick groups already searched without a result
        self._last_data: dict[str, float] = {}
        self._last_pick: dict[str, float] = {}
        self._stop = threading.Event()
        self._thread = None
        self._counter = 0
        self._home = None

    # ---- life cycle ----------------------------------------------------------
    def start(self) -> None:
        self.stop()
        home = self.home_station()
        if not home.has_coordinates:
            self.status = "Set your station latitude and longitude in Settings → Station first."
            return
        self._stop = threading.Event()
        self._home = home
        self.running = True
        self.status = "Looking for nearby stations…"
        self._thread = threading.Thread(target=self._run, args=(self._stop,), name="network", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.running = False
        source, self.source = self.source, None
        if source:
            source.stop()
        if self._thread:
            self._thread.join(0.5)       # a slow download is abandoned; it checks the stop flag
        self._thread = None
        with self._lock:
            self.stations = []
            self.estimates = []
            self._pickers.clear()
            self._picks.clear()
            self._last_data.clear()
            self._last_pick.clear()
            self._tried.clear()
        self.buffer.clear()
        self.focus_buffer.clear()
        self.status = "Live stations are off"

    def _run(self, stop: threading.Event) -> None:
        delay = 10.0
        stations = None
        while not stop.is_set():
            cfg = self.config()
            try:
                try:
                    available = self.lookup(cfg["server"], cfg["port"]) or None
                except Exception as exc:     # still usable: stations without data show as silent
                    log.warning("The server's stream list is unavailable: %s", exc)
                    available = None
                found = self.fetch(cfg["station_url"], self._home.latitude, self._home.longitude,
                                   cfg["radius_km"], self.clock(), available)
                if cfg["spread_stations"]:
                    found = spread_out(found, cfg["spread_km"], cfg["keep_all_km"])
                stations = choose(found, cfg["max_stations"], cfg["radius_km"])
                if stations:
                    break
                self.status = "No open stations were found. Try a larger radius in Settings → Live stations."
            except Exception as exc:
                log.warning("Station list unavailable: %s", exc)
                self.status = f"Station list unavailable: {exc}. Retrying."
            stop.wait(delay)
            delay = min(delay * 2, 300.0)
        if stop.is_set():
            return
        try:
            self.status = "Preparing travel times…"
            associator.travel_table()
            with self._lock:
                if stop.is_set():
                    return
                self.stations = stations
                self.buffer.memory_limit = max(BUFFER_BYTES, len(stations) * BYTES_PER_STATION)
                self._pickers = {s.key: Picker(cfg["trigger_ratio"]) for s in stations}
                self.source = self.source_factory(stations, self._segment, cfg["server"], cfg["port"])
                self.source.start()
            while not stop.wait(1.0):
                self.tick()
        except Exception:
            log.exception("Station monitoring failed")
            self.status = "Station monitoring stopped after an error; see the log."

    # ---- data ------------------------------------------------------------------
    def _segment(self, _source, seg: Segment) -> None:
        key = station_key(seg)
        with self._lock:
            if self._indexed is not self.stations:
                self._indexed, self._index = self.stations, {s.key: s for s in self.stations}
            station = self._index.get(key)
            if station is None or seg.channel != station.channel:
                return
            for piece in self.buffer.add(seg):
                self._last_data[key] = max(self._last_data.get(key, 0.0), piece.end)
                if key == self.focus_key:
                    self.focus_buffer.add(piece)
                for t in self._pickers[key].process(piece):
                    self._add_pick(associator.Pick(key, station.latitude, station.longitude, t))

    def add_home_segment(self, seg: Segment) -> None:
        """The user's own vertical channel takes part in the estimate."""
        home = self._home
        if not self.running or home is None or not seg.channel.endswith("HZ") or seg.nslc.startswith("XX."):
            return
        key = station_key(seg)
        with self._lock:
            if any(s.key == key for s in self.stations) or not self.stations:
                return
            picker = self._pickers.setdefault(seg.nslc, Picker(self.config()["trigger_ratio"]))
            self._last_data[key] = max(self._last_data.get(key, 0.0), seg.end)
            for t in picker.process(seg):
                self._add_pick(associator.Pick(key, home.latitude, home.longitude, t))

    def _add_pick(self, pick) -> None:
        self._picks.append(pick)
        self._last_pick[pick.station] = pick.time

    # ---- estimation ----------------------------------------------------------
    def _active(self, now: float) -> list:
        active = [(s.key, s.latitude, s.longitude) for s in self.stations
                  if now - self._last_data.get(s.key, 0.0) < LIVE_SECONDS]
        home = self._home
        if home:
            key = f"{home.network}.{home.code}"
            if now - self._last_data.get(key, 0.0) < LIVE_SECONDS and all(a[0] != key for a in active):
                active.append((key, home.latitude, home.longitude))
        return active

    @staticmethod
    def _explains(estimate, pick) -> bool:
        """True if a pick belongs to the waves of an existing estimate."""
        d = haversine_km(estimate.latitude, estimate.longitude, pick.latitude, pick.longitude)
        lag = pick.time - estimate.origin
        return -3.0 <= lag - associator.travel_time(d, "P") and lag <= associator.travel_time(d, "S") + 30.0

    def tick(self) -> None:
        now = self.clock()
        changed = []
        with self._lock:
            self.estimates = [e for e in self.estimates if now - e.origin < ESTIMATE_LIFETIME]
            while self._picks and now - self._picks[0].time > ESTIMATE_LIFETIME:
                self._picks.popleft()
            active = self._active(now)
            # add later stations to known events, and set their picks aside
            free = []
            for pick in sorted(self._picks, key=lambda p: p.time):
                owner = next((e for e in self.estimates if self._explains(e, pick)), None)
                if owner is None:
                    if now - pick.time <= associator.WINDOW + 60:
                        free.append(pick)
                elif all(p.station != pick.station for p in owner.picks):
                    d = haversine_km(owner.latitude, owner.longitude, pick.latitude, pick.longitude)
                    if abs(pick.time - owner.origin - associator.travel_time(d)) <= associator.TOLERANCE:
                        owner.picks.append(pick)
                        changed.append((owner, False))
            minimum = int(self.config()["min_stations"])
            found = self._locate_one(free, active, minimum)
            if found:
                self._counter += 1
                found.ident, found.updated = f"estimate-{self._counter}", now
                self.estimates.append(found)
                changed.append((found, True))
            live = len(active)
        if self.source:
            self.status = (f"{live} of {len(self.stations)} stations live" if live else
                           f"Waiting for station data ({self.source.message or self.source.state.value})")
        for estimate, new in changed:
            self.on_estimate(estimate, new)

    def _locate_one(self, free: list, active: list, minimum: int):
        """The first source that explains picks close in both time and place, or None.

        With many stations there are many unrelated picks, so each group is made
        of neighbours, is searched once, and a pass has a time budget.
        """
        if len(free) < minimum:
            return None
        times = np.array([p.time for p in free])
        lats = np.array([p.latitude for p in free])
        lons = np.array([p.longitude for p in free])
        if len(self._tried) > 50_000:
            self._tried.clear()
        deadline = time.monotonic() + LOCATE_SECONDS
        for i, first in enumerate(free):
            end = int(np.searchsorted(times, first.time + associator.WINDOW, side="right"))
            if end - i < minimum:
                continue
            near = associator.distances_km(lats[i:i + 1], lons[i:i + 1], lats[i:end], lons[i:end])[0] <= GROUP_KM
            group = [free[i + k] for k in np.nonzero(near)[0]]
            key = (first.station, first.time, len(group), minimum)
            if key in self._tried or len({p.station for p in group}) < minimum:
                continue
            estimate = associator.locate(group, active, minimum)
            if estimate:
                log.info("Possible earthquake near %.2f, %.2f from %d stations (%d picks in the group, %d stations active)",
                         estimate.latitude, estimate.longitude, estimate.stations, len(group), len(active))
                return estimate
            self._tried.add(key)
            if time.monotonic() > deadline:
                break                       # the rest are searched on the next pass
        return None

    # ---- queries for the interface ----------------------------------------------
    def focus(self, key: str, seconds: float = 3600.0) -> None:
        """Keep a longer history of one station, starting with what is already held."""
        with self._lock:
            if key == self.focus_key:
                return
            buffer = DataBuffer(seconds, FOCUS_BYTES)
            station = next((s for s in self.stations if s.key == key), None)
            if station:
                for seg in self.buffer.get(station.nslc):
                    buffer.add(seg)
            self.focus_key, self.focus_buffer = key, buffer

    def station(self, key: str):
        with self._lock:
            return next((s for s in self.stations if s.key == key), None)

    def delay(self, key: str) -> float | None:
        """Seconds the newest data of a station are behind real time."""
        with self._lock:
            last = self._last_data.get(key)
        return None if last is None else max(0.0, self.clock() - last)

    def station_states(self) -> list[tuple]:
        """(station, "triggered" | "live" | "silent", seconds behind real time or None)."""
        now = self.clock()
        with self._lock:
            out = []
            for s in self.stations:
                last = self._last_data.get(s.key)
                delay = None if last is None else max(0.0, now - last)
                if now - self._last_pick.get(s.key, -1e18) < TRIGGER_SHOWN:
                    state = "triggered"
                else:
                    state = "live" if delay is not None and delay < LIVE_SECONDS else "silent"
                out.append((s, state, delay))
            return out

    def picks_for(self, key: str) -> list[float]:
        with self._lock:
            return [p.time for p in self._picks if p.station == key]

    def current_estimates(self) -> list:
        with self._lock:
            return list(self.estimates)
