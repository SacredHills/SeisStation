"""Timeline for replaying a stored recording (drum and waveform views)."""
from __future__ import annotations

import time


class PlaybackController:
    def __init__(self, start: float, end: float, speed: float = 1.0, monotonic=time.monotonic):
        if end <= start:
            raise ValueError("empty recording")
        self.start, self.end = start, end
        self.speed = speed
        self.monotonic = monotonic
        self.playing = False
        self._position = start
        self._mark = monotonic()

    @property
    def position(self) -> float:
        if self.playing:
            now = self.monotonic()
            self._position += (now - self._mark) * self.speed
            self._mark = now
            if self._position >= self.end:
                self._position, self.playing = self.end, False
        return self._position

    def play(self) -> None:
        if self.position >= self.end:
            self._position = self.start
        self._mark = self.monotonic()
        self.playing = True

    def pause(self) -> None:
        _ = self.position
        self.playing = False

    def seek(self, t: float) -> None:
        self._position = min(max(t, self.start), self.end)
        self._mark = self.monotonic()

    def set_speed(self, speed: float) -> None:
        _ = self.position
        self.speed = speed

    @property
    def fraction(self) -> float:
        return (self.position - self.start) / (self.end - self.start)
