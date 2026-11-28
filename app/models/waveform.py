"""Timestamp aware waveform model.

A :class:`Segment` is one *continuous* run of evenly spaced samples. Gaps are
represented by having several segments; they are never concatenated.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np


@dataclass(frozen=True)
class Segment:
    nslc: str              # "AM.R0000.00.EHZ"
    start: float           # UTC time of the first sample
    sample_rate: float
    data: np.ndarray       # original acquired values (never modified in place)
    source: str = ""       # "seedlink" | "udp" | "simulation" | "file"

    def __post_init__(self):
        if self.sample_rate <= 0:
            raise ValueError("sample_rate must be positive")

    @property
    def npts(self) -> int:
        return len(self.data)

    @property
    def delta(self) -> float:
        return 1.0 / self.sample_rate

    @property
    def end(self) -> float:
        """Time just after the last sample (start of the next expected sample)."""
        return self.start + self.npts / self.sample_rate

    @property
    def channel(self) -> str:
        return self.nslc.split(".")[-1]

    @property
    def simulated(self) -> bool:
        return self.source == "simulation"

    def times(self) -> np.ndarray:
        return self.start + np.arange(self.npts) / self.sample_rate

    def slice_index(self, i0: int, i1: int) -> "Segment":
        i0 = max(0, i0)
        i1 = min(self.npts, i1)
        return replace(self, start=self.start + i0 / self.sample_rate, data=self.data[i0:i1])

    def slice_time(self, t0: float, t1: float) -> "Segment":
        """Samples with t0 <= time < t1."""
        def index(t):  # tolerant of epoch float rounding and of +/- infinity
            return int(np.ceil(np.clip((t - self.start) * self.sample_rate, -1, self.npts + 1) - 1e-3))

        i0, i1 = max(0, index(t0)), max(0, index(t1))
        return self.slice_index(i0, max(i0, i1))

    def is_followed_by(self, other: "Segment") -> bool:
        return (other.nslc == self.nslc and abs(other.sample_rate - self.sample_rate) < 1e-6
                and abs(other.start - self.end) <= 0.5 * self.delta
                and other.data.dtype == self.data.dtype)


def make_nslc(network: str, station: str, location: str, channel: str) -> str:
    return f"{network}.{station}.{location}.{channel}"


def merge_segments(segments: list[Segment]) -> list[Segment]:
    """Join exactly contiguous segments (per channel); gaps remain gaps."""
    out: list[Segment] = []
    for seg in sorted(segments, key=lambda s: (s.nslc, s.start)):
        if out and out[-1].is_followed_by(seg):
            prev = out[-1]
            out[-1] = replace(prev, data=np.concatenate([prev.data, seg.data]))
        elif seg.npts:
            out.append(seg)
    return out
