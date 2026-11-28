"""Common behaviour of acquisition backends (each runs in its own thread)."""
from __future__ import annotations

import logging
import threading
from enum import Enum

from app.acquisition.stream_validator import StreamValidator
from app.models.station import Station
from app.models.waveform import Segment

log = logging.getLogger(__name__)


class State(str, Enum):
    DISCONNECTED = "Disconnected"
    CONNECTING = "Connecting"
    CONNECTED = "Connected"
    RECONNECTING = "Reconnecting"
    NO_DATA = "Data unavailable"
    WARNING = "Data quality warning"


class Source:
    name = "source"

    def __init__(self, station: Station, channels: list[str], on_segment):
        self.station = station
        self.wanted = [c.strip().upper() for c in channels if c.strip()]
        self.on_segment = on_segment
        self.validator = StreamValidator()
        self.state = State.DISCONNECTED
        self.message = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.set_state(State.CONNECTING)
        self._thread = threading.Thread(target=self._guarded_run, name=f"acq-{self.name}", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self.interrupt()
        if self._thread:
            self._thread.join(timeout)
        self._thread = None
        self.set_state(State.DISCONNECTED, "")

    def interrupt(self) -> None:
        """Unblock any pending I/O (override)."""

    def _guarded_run(self) -> None:
        try:
            self.run()
        except Exception as exc:  # keep the application alive whatever a backend does
            log.exception("%s source failed", self.name)
            self.set_state(State.DISCONNECTED, f"{self.name} stopped: {exc}")

    def run(self) -> None:
        raise NotImplementedError

    def set_state(self, state: State, message: str | None = None) -> None:
        if message is not None:
            self.message = message
        if state != self.state:
            log.info("%s: %s %s", self.name, state.value, self.message)
            self.state = state

    def accepts(self, channel: str) -> bool:
        return not self.wanted or channel in self.wanted or "*" in self.wanted

    def emit(self, seg: Segment) -> None:
        if self.validator.check(seg) != "invalid":
            self.on_segment(self.name, seg)
