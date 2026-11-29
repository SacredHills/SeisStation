"""The live drum clock.

Rotation follows elapsed (monotonic) time, never frame counts. The stylus can
only write where there are data, so the drum runs behind the newest sample by as
much as the arrivals need: packet length, network delay and jitter are measured
as data come in. The computer's clock does not have to agree with the instrument's.
"""
from __future__ import annotations

import time
from collections import deque

MARGIN = 0.4        # spare data kept ahead of the stylus (s)
STALL = 20.0        # without new data for this long the drum turns on by itself (s)
MEMORY = 60.0       # how long a late arrival keeps the drum further behind (s)
JUMP = 30.0         # a larger error is corrected at once (s)
SLOWEST, FASTEST = 0.5, 0.15     # rate corrections: at most 50 % slower or 15 % faster


class DrumClock:
    def __init__(self, wall=time.time, monotonic=time.monotonic):
        self.wall, self.monotonic = wall, monotonic
        self.stall = STALL
        self.reset()

    def reset(self) -> None:
        self._time: float | None = None      # drum time at the previous call
        self._mono = 0.0
        self._lag: float | None = None       # monotonic time minus drum time while following data
        self._end: float | None = None       # newest sample seen
        self._arrived: float | None = None   # when it was first seen
        self._needs: deque = deque()         # (when, lag that arrival required)

    def now(self, data_end: float | None) -> float:
        mono = self.monotonic()
        step = mono - self._mono if self._time is not None else 0.0
        self._mono = mono
        if data_end is not None and (self._end is None or abs(data_end - self._end) > 1e-6):
            self._arrival(mono, data_end)
        if self._arrived is not None and mono - self._arrived < self.stall:
            t = self._follow(mono, step, self._end)
        else:                                 # no data: keep turning from where it is
            self._lag = None
            t = self.wall() if self._time is None else self._time + step
        self._time = t
        return t

    def _arrival(self, mono: float, data_end: float) -> None:
        previous, since = self._end, self._arrived
        self._end = data_end
        if previous is None:
            # data already in the buffer count only if they are current
            self._arrived = mono if abs(self.wall() - data_end) < 60 else None
            return
        self._arrived = mono
        if data_end < previous or since is None or mono - since >= self.stall:
            self._lag = None                  # a new stream or the end of an outage
            self._needs.clear()
        else:
            self._needs.append((mono, mono - previous))     # the older data had to last until now

    def _follow(self, mono: float, step: float, data_end: float) -> float:
        while self._needs and mono - self._needs[0][0] > MEMORY:
            self._needs.popleft()
        wanted = max([mono - data_end] + [need for _, need in self._needs]) + MARGIN
        if self._lag is None or abs(wanted - self._lag) > JUMP:
            self._lag = wanted
            return mono - wanted
        change = wanted - self._lag
        self._lag += min(change, SLOWEST * step) if change > 0 else max(change, -FASTEST * step)
        t = max(self._time, min(mono - self._lag, data_end))     # never backwards, never past the data
        self._lag = mono - t
        return t
