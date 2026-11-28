"""Find sudden onsets (arrival picks) in one station's vertical channel."""
from __future__ import annotations

import numpy as np

from app.models.waveform import Segment
from app.processing.filtering import StreamingFilter
from app.processing.sta_lta import StaLta

STA, LTA = 0.5, 20.0
BAND = (1.5, 10.0)
REARM_RATIO = 1.5
DEAD_TIME = 20.0


class Picker:
    def __init__(self, threshold: float = 5.0):
        self.threshold = threshold
        self._rate = None
        self._next = None
        self._last_pick = -np.inf
        self._armed = True

    def _restart(self, rate: float) -> None:
        self._rate = rate
        self._filter = StreamingFilter(*BAND, rate)
        self._stalta = StaLta(STA, LTA, rate)
        self._mean = None
        self._armed = True

    def process(self, seg: Segment) -> list[float]:
        """Return the onset times found in this (next, in order) segment."""
        if seg.npts == 0 or not np.isfinite(seg.data).all():
            return []
        if self._next is not None and seg.start < self._next - 0.5 * seg.delta:
            return []                                     # late data
        if (self._rate != seg.sample_rate or self._next is None
                or seg.start > self._next + 0.5 * seg.delta):
            self._restart(seg.sample_rate)                # first data or a gap: warm up again
        self._next = seg.end
        data = seg.data.astype(float)
        if self._mean is None:
            self._mean = float(data.mean())
        ratio = self._stalta.process(self._filter(data - self._mean))
        picks, i = [], 0
        while i < len(ratio):
            if self._armed:
                hits = np.nonzero(ratio[i:] >= self.threshold)[0]
                if not len(hits):
                    break
                i += int(hits[0])
                t = seg.start + i / seg.sample_rate
                if t - self._last_pick >= DEAD_TIME:
                    picks.append(t)
                    self._last_pick = t
                self._armed = False
            else:
                quiet = np.nonzero(ratio[i:] < REARM_RATIO)[0]
                if not len(quiet):
                    break
                i += int(quiet[0])
                self._armed = True
        return picks
