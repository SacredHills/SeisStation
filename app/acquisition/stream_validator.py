"""Per source quality statistics: gaps, duplicates, ordering and latency."""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from app.models.waveform import Segment


@dataclass
class ChannelStats:
    packets: int = 0
    samples: int = 0
    duplicates: int = 0
    out_of_order: int = 0
    gaps: int = 0
    missing_seconds: float = 0.0
    overlaps: int = 0
    sample_rate: float = 0.0
    latency: float = 0.0
    last_end: float = 0.0
    last_received: float = 0.0
    recent_starts: deque = field(default_factory=lambda: deque(maxlen=512))
    open_gaps: list = field(default_factory=list)


class StreamValidator:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.channels: dict[str, ChannelStats] = {}
        self.rejected = 0
        self.last_problem = 0.0
        self._lock = threading.Lock()

    def check(self, seg: Segment) -> str:
        """Classify a segment: ok | gap | duplicate | out_of_order | overlap | invalid."""
        with self._lock:
            now = self.clock()
            if seg.npts == 0 or not np.isfinite(seg.start) or not np.all(np.isfinite(seg.data)):
                self.rejected += 1
                self.last_problem = now
                return "invalid"
            st = self.channels.setdefault(seg.nslc, ChannelStats())
            st.packets += 1
            st.sample_rate = seg.sample_rate
            st.last_received = now
            half = 0.5 * seg.delta
            key = round(seg.start, 3)
            if key in st.recent_starts:
                st.duplicates += 1
                return "duplicate"
            st.recent_starts.append(key)
            result = "ok"
            if st.last_end:
                if seg.start > st.last_end + half:
                    st.gaps += 1
                    st.missing_seconds += seg.start - st.last_end
                    st.open_gaps.append([st.last_end, seg.start])
                    del st.open_gaps[:-100]
                    self.last_problem = now
                    result = "gap"
                elif seg.start < st.last_end - half:
                    gap = next((g for g in st.open_gaps
                                if seg.start >= g[0] - half and seg.end <= g[1] + half), None)
                    if gap:  # a late packet fills (part of) an earlier gap
                        st.out_of_order += 1
                        st.missing_seconds = max(0.0, st.missing_seconds - seg.npts * seg.delta)
                        result = "out_of_order"
                    else:
                        st.overlaps += 1
                        result = "overlap"
            if seg.end > st.last_end:
                st.last_end = seg.end
                st.latency = now - seg.end
            st.samples += seg.npts
            return result

    def totals(self) -> dict:
        with self._lock:
            values = list(self.channels.values())
            return {
                "packets": sum(c.packets for c in values),
                "samples": sum(c.samples for c in values),
                "gaps": sum(c.gaps for c in values),
                "missing_seconds": sum(c.missing_seconds for c in values),
                "duplicates": sum(c.duplicates for c in values),
                "out_of_order": sum(c.out_of_order for c in values),
                "overlaps": sum(c.overlaps for c in values),
                "latency": max((c.latency for c in values), default=0.0),
                "last_received": max((c.last_received for c in values), default=0.0),
                "rejected": self.rejected,
            }
