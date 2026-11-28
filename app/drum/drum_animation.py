"""The live drum clock.

Rotation follows elapsed (monotonic) time, never frame counts. The drum runs a
short, stable lag behind the newest sample so the stylus moves continuously
between packets; the lag is only re-synchronised when it drifts noticeably.
"""
from __future__ import annotations

import time

MARGIN = 0.4
RESYNC = 3.0


class DrumClock:
    def __init__(self, wall=time.time, monotonic=time.monotonic):
        self.wall, self.monotonic = wall, monotonic
        self._anchor: tuple[float, float] | None = None     # (monotonic, drum time)

    def now(self, data_end: float | None) -> float:
        mono = self.monotonic()
        recent = data_end is not None and self.wall() - data_end < 60
        if self._anchor is None:
            start = data_end - MARGIN if recent else self.wall()
            self._anchor = (mono, start)
        t = self._anchor[1] + (mono - self._anchor[0])
        if recent:
            lead = t - data_end          # > 0: the drum is ahead of the data
            fresh = self.wall() - data_end < RESYNC
            if lead < -RESYNC - MARGIN or (fresh and lead > RESYNC):
                self._anchor = (mono, data_end - MARGIN)
                t = data_end - MARGIN
        return t

    def reset(self) -> None:
        self._anchor = None
