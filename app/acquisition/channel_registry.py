"""Channels actually observed on the wire (never assumed from configuration)."""
from __future__ import annotations

import threading
import time

from app.models.channel import describe_channel


class ChannelRegistry:
    def __init__(self, repository=None, save_interval: float = 30.0):
        self.repository = repository
        self.save_interval = save_interval
        self._channels: dict[str, dict] = {}
        self._lock = threading.Lock()

    def observe(self, seg) -> bool:
        """Returns True the first time a channel appears."""
        with self._lock:
            entry = self._channels.get(seg.nslc)
            new = entry is None
            if new:
                entry = self._channels[seg.nslc] = {
                    "sample_rate": seg.sample_rate, "first": seg.start, "last": seg.end, "saved": 0.0,
                    "info": describe_channel(seg.channel), "simulated": seg.simulated}
            entry["sample_rate"] = seg.sample_rate
            entry["last"] = max(entry["last"], seg.end)
            due = time.monotonic() - entry["saved"] > self.save_interval
            if due:
                entry["saved"] = time.monotonic()
        if due and self.repository and not seg.simulated:
            self.repository.seen(seg.nslc, seg.sample_rate, entry["first"], entry["last"])
        return new

    def channels(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self._channels.items()}
