"""Owns the acquisition sources, source selection/failover and ordered delivery.

Source threads push into one bounded queue. A dispatcher thread orders packets,
removes duplicates through the :class:`DataBuffer` and hands only new samples to
consumers (detector, recorder). Rendering reads the buffer on its own schedule.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque

from app.acquisition.channel_registry import ChannelRegistry
from app.acquisition.connection_monitor import effective_state
from app.acquisition.data_buffer import DataBuffer
from app.acquisition.seedlink_client import SeedLinkSource
from app.acquisition.simulation import SimulationSource
from app.acquisition.source import Source, State
from app.acquisition.udp_receiver import UdpSource
from app.models.station import Station
from app.models.waveform import Segment

log = logging.getLogger(__name__)


class ReorderStage:
    """Hold packets that arrive after a gap for a short while, so late ones can slot in."""

    def __init__(self, window: float = 1.0, clock=time.monotonic):
        self.window = window
        self.clock = clock
        self.expected: dict[str, float] = {}
        self.held: dict[str, list[tuple[float, Segment]]] = {}

    def push(self, seg: Segment) -> list[Segment]:
        held = self.held.setdefault(seg.nslc, [])
        held.append((self.clock(), seg))
        held.sort(key=lambda item: item[1].start)
        return self._release(seg.nslc)

    def poll(self) -> list[Segment]:
        return [s for name in list(self.held) for s in self._release(name)]

    def flush(self) -> list[Segment]:
        out = [s for items in self.held.values() for _, s in items]
        self.held.clear()
        return out

    def _release(self, name: str) -> list[Segment]:
        out = []
        held = self.held.get(name, [])
        while held:
            arrived, seg = held[0]
            expected = self.expected.get(name)
            contiguous = expected is None or seg.start <= expected + 0.5 * seg.delta
            oldest = min(item[0] for item in held)
            if not contiguous and self.clock() - oldest < self.window:
                break
            held.pop(0)
            self.expected[name] = max(expected or seg.end, seg.end)
            out.append(seg)
        return out


class AcquisitionManager:
    STANDBY_SECONDS = 120.0

    def __init__(self, buffer: DataBuffer, registry: ChannelRegistry | None = None, queue_size: int = 5000):
        self.buffer = buffer
        self.registry = registry or ChannelRegistry()
        self.sources: dict[str, Source] = {}
        self.active: str | None = None
        self.preferred: str | None = None
        self.mode = "udp"
        self.failover_seconds = 10.0
        self.switches = 0
        self.backpressure = 0
        self.consumers: list = []             # callables(list[Segment] of new samples, ordered)
        self.tickers: list = []               # callables() run periodically on the dispatcher
        self._queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self._standby: dict[str, deque] = {}
        self._reorder = ReorderStage()
        self._lock = threading.RLock()
        self._delivery = threading.RLock()    # keeps delivery ordered across threads
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._received: dict[str, float] = {}
        self._healthy_since: dict[str, float] = {}
        self._started = 0.0

    # ---- lifecycle ---------------------------------------------------------
    def build_sources(self, connection: dict, station: Station) -> dict[str, Source]:
        channels = connection["channels"].split(",")
        mode = connection["mode"]
        sources: dict[str, Source] = {}
        if mode == "simulation":
            sources["simulation"] = SimulationSource(channels, self.submit)
        if mode in ("udp", "failover", "both"):
            sources["udp"] = UdpSource(station, channels, self.submit, connection["udp_host"],
                                       connection["udp_port"], connection["udp_sample_rate"],
                                       connection["timeout_seconds"])
        if mode in ("seedlink", "failover", "both"):
            sources["seedlink"] = SeedLinkSource(station, channels, self.submit, connection["seedlink_host"],
                                                 connection["seedlink_port"], connection["timeout_seconds"],
                                                 connection["reconnect_seconds"])
        return sources

    def start(self, connection: dict, station: Station) -> None:
        self.stop()
        with self._lock:
            self.mode = connection["mode"]
            self.failover_seconds = connection["failover_seconds"]
            self._reorder = ReorderStage(connection["reorder_seconds"])
            self.sources = self.build_sources(connection, station)
            preferred = connection["preferred"]
            self.preferred = preferred if preferred in self.sources else next(iter(self.sources))
            self.active = self.preferred
            self._standby = {name: deque() for name in self.sources}
            self._received.clear()
            self._healthy_since.clear()
            self._started = time.monotonic()
        self._stop.clear()
        self._thread = threading.Thread(target=self._dispatch, name="dispatcher", daemon=True)
        self._thread.start()
        for source in self.sources.values():
            source.start()

    def stop(self) -> None:
        for source in self.sources.values():
            source.stop()
        if self._thread:
            self._stop.set()
            self._thread.join(10)
            self._thread = None
        self.sources = {}
        self.active = None

    @property
    def running(self) -> bool:
        return self._thread is not None

    # ---- data path ---------------------------------------------------------
    def submit(self, source_name: str, seg: Segment) -> None:
        """Called from source threads. Blocks (never drops) if processing falls behind."""
        while not self._stop.is_set():
            try:
                self._queue.put((source_name, seg), timeout=0.5)
                return
            except queue.Full:
                self.backpressure += 1

    def _dispatch(self) -> None:
        next_tick = 0.0
        while True:
            try:
                name, seg = self._queue.get(timeout=0.1)
            except queue.Empty:
                if self._stop.is_set():
                    break
            else:
                try:
                    self.route(name, seg)
                except Exception:
                    log.exception("Failed to process a segment from %s", name)
            if time.monotonic() >= next_tick:
                next_tick = time.monotonic() + 0.25
                try:
                    with self._delivery:
                        self._deliver(self._reorder.poll())
                    self.check_failover()
                    for tick in self.tickers:
                        tick()
                except Exception:
                    log.exception("Dispatcher housekeeping failed")
        with self._delivery:
            self._deliver(self._reorder.flush())

    def route(self, name: str, seg: Segment) -> None:
        now = time.monotonic()
        with self._lock:
            last = self._received.get(name)
            if last is None or now - last > self.failover_seconds:
                self._healthy_since[name] = now
            self._received[name] = now
            if name != self.active:
                ring = self._standby.setdefault(name, deque())
                ring.append(seg)
                while ring and ring[-1].end - ring[0].end > self.STANDBY_SECONDS:
                    ring.popleft()
                return
        with self._delivery:
            self._deliver(self._reorder.push(seg))

    def _deliver(self, segments: list[Segment]) -> None:
        new: list[Segment] = []
        for seg in segments:
            self.registry.observe(seg)
            new += self.buffer.add(seg)
        if new:
            for consumer in self.consumers:
                try:
                    consumer(new)
                except Exception:
                    log.exception("A data consumer failed")

    def select_source(self, name: str) -> None:
        with self._lock:
            if name == self.active or name not in self.sources:
                return
            backlog = list(self._standby.get(name, ()))
            self._standby.setdefault(name, deque()).clear()
            log.info("Switching active source %s -> %s", self.active, name)
            self.active = name
            self.switches += 1
        # Replaying the standby backlog fills any hole; the buffer drops duplicates.
        with self._delivery:
            for seg in sorted(backlog, key=lambda s: s.start):
                self._deliver(self._reorder.push(seg))

    def check_failover(self) -> None:
        if self.mode != "failover" or len(self.sources) < 2 or self.active is None:
            return
        now = time.monotonic()

        def fresh(name):
            return name in self._received and now - self._received[name] < self.failover_seconds

        silent_for = now - self._received.get(self.active, self._started)
        if silent_for >= self.failover_seconds:
            for name in self.sources:
                if name != self.active and fresh(name):
                    self.select_source(name)
                    return
        if (self.active != self.preferred and fresh(self.preferred)
                and now - self._healthy_since.get(self.preferred, now) >= self.failover_seconds):
            self.select_source(self.preferred)

    # ---- status --------------------------------------------------------------
    def status(self) -> dict:
        with self._lock:
            sources = dict(self.sources)
            active = self.active
        result = {"active": active, "mode": self.mode, "state": State.DISCONNECTED, "message": "",
                  "sources": {}, "switches": self.switches, "queue": self._queue.qsize(),
                  "backpressure": self.backpressure}
        for name, source in sources.items():
            state, message = effective_state(source)
            info = {"state": state, "message": message, **source.validator.totals()}
            for attribute in ("bad_packets", "foreign_packets", "sequence_jumps", "reconnects", "server_id"):
                if hasattr(source, attribute):
                    info[attribute] = getattr(source, attribute)
            result["sources"][name] = info
        if active in result["sources"]:
            result["state"] = result["sources"][active]["state"]
            result["message"] = result["sources"][active]["message"]
        return result
