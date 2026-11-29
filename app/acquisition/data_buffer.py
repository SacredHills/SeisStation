"""Bounded, timestamp aware rolling buffer.

Samples are stored in continuous runs. Adding data never overwrites samples that
are already held: duplicates are removed (and compared, to detect conflicting
streams), late packets fill their gap, and gaps stay gaps.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np

from app.models.waveform import Segment


class _Run:
    """Growable array of one continuous stretch (amortised O(1) append)."""

    def __init__(self, seg: Segment):
        self.start0 = seg.start
        self.rate = seg.sample_rate
        self.source = seg.source
        self.buf = np.array(seg.data, copy=True)
        self.head = 0
        self.tail = len(seg.data)

    @property
    def n(self):
        return self.tail - self.head

    @property
    def start(self):
        return self.start0 + self.head / self.rate

    @property
    def end(self):
        return self.start0 + self.tail / self.rate

    def append(self, data):
        need = self.tail + len(data)
        if need > len(self.buf):
            live = self.n
            size = max(2 * (live + len(data)), 256)
            new = np.empty(size, dtype=self.buf.dtype)
            new[:live] = self.buf[self.head:self.tail]
            self.start0 = self.start
            self.buf, self.head, self.tail = new, 0, live
            need = live + len(data)
        self.buf[self.tail:need] = data
        self.tail = need

    def segment(self, nslc, i0=0, i1=None) -> Segment:
        i1 = self.n if i1 is None else i1
        data = self.buf[self.head + i0:self.head + i1].copy()
        return Segment(nslc, self.start + i0 / self.rate, self.rate, data, self.source)


@dataclass
class BufferStats:
    duplicate_samples: int = 0
    conflicting_samples: int = 0     # overlapping data whose values differ
    misaligned_overlaps: int = 0     # overlapping data on a shifted sample grid
    expired_samples: int = 0


class DataBuffer:
    def __init__(self, seconds: float = 3600.0, memory_limit_bytes: int = 256 * 1024 * 1024):
        self.seconds = seconds
        self.memory_limit = memory_limit_bytes
        self.stats = BufferStats()
        self._runs: dict[str, list[_Run]] = {}
        self._lock = threading.RLock()
        self.revision = 0
        self._since_trim = 0

    def add(self, seg: Segment) -> list[Segment]:
        """Store a segment and return only the portions that were new."""
        if seg.npts == 0:
            return []
        with self._lock:
            runs = self._runs.setdefault(seg.nslc, [])
            half = 0.5 * seg.delta
            # fast path: strictly newer than everything held
            if not runs or seg.start >= runs[-1].end - half:
                pieces = [seg]
            else:
                pieces = [seg]
                for run in runs:
                    if run.end - half <= seg.start or run.start - half >= seg.end:
                        continue
                    self._compare(run, seg)
                    remaining = []
                    for p in pieces:
                        # samples of p whose time falls inside [run.start - half, run.end - half)
                        i0 = int(np.ceil((run.start - half - p.start) * p.sample_rate - 1e-3))
                        i1 = int(np.ceil((run.end - half - p.start) * p.sample_rate - 1e-3))
                        i0, i1 = min(max(i0, 0), p.npts), min(max(i1, 0), p.npts)
                        if i1 <= i0:
                            remaining.append(p)
                            continue
                        self.stats.duplicate_samples += i1 - i0
                        if i0 > 0:
                            remaining.append(p.slice_index(0, i0))
                        if i1 < p.npts:
                            remaining.append(p.slice_index(i1, p.npts))
                    pieces = remaining
            for piece in pieces:
                self._insert(runs, piece)
            if pieces:
                self.revision += 1
                self._trim()
            return pieces

    def _compare(self, run: _Run, seg: Segment) -> None:
        offset = (seg.start - run.start) * run.rate
        if abs(run.rate - seg.sample_rate) > 1e-6 or abs(offset - round(offset)) > 0.25:
            self.stats.misaligned_overlaps += 1
            return
        k = int(round(offset))
        a0, a1 = max(k, 0), min(k + seg.npts, run.n)
        if a1 > a0:
            held = run.buf[run.head + a0:run.head + a1]
            self.stats.conflicting_samples += int(np.count_nonzero(held != seg.data[a0 - k:a1 - k]))

    def _insert(self, runs: list[_Run], piece: Segment) -> None:
        index = len(runs)
        while index and runs[index - 1].start > piece.start:
            index -= 1
        half = 0.5 * piece.delta
        prev = runs[index - 1] if index else None
        if (prev and abs(prev.rate - piece.sample_rate) < 1e-6 and abs(piece.start - prev.end) <= half
                and prev.buf.dtype == piece.data.dtype and prev.source == piece.source):
            prev.append(piece.data)
        else:
            runs.insert(index, _Run(piece))

    def _trim(self) -> None:
        # looking through every channel on every packet is too slow for thousands of channels
        self._since_trim += 1
        if self._since_trim < len(self._runs) // 50:
            return
        self._since_trim = 0
        bytes_per_second = sum(r[-1].rate * r[-1].buf.dtype.itemsize for r in self._runs.values() if r)
        seconds = self.seconds
        if bytes_per_second:
            # factor 2 covers the growth headroom of the arrays
            seconds = min(seconds, self.memory_limit / (2 * bytes_per_second))
        for runs in self._runs.values():
            if not runs:
                continue
            cutoff = runs[-1].end - seconds
            while runs and runs[0].end <= cutoff:
                self.stats.expired_samples += runs.pop(0).n
            if runs and runs[0].start < cutoff:
                run = runs[0]
                drop = int((cutoff - run.start) * run.rate)
                if drop > 0:
                    run.head += drop
                    self.stats.expired_samples += drop
                    if run.head > run.n:  # compact once more than half is dead space
                        run.start0 = run.start
                        run.buf = run.buf[run.head:run.tail].copy()
                        run.tail -= run.head
                        run.head = 0

    # ---- queries ---------------------------------------------------------
    def channels(self) -> list[str]:
        with self._lock:
            return sorted(k for k, v in self._runs.items() if v)

    def get(self, nslc: str, t0: float = -np.inf, t1: float = np.inf) -> list[Segment]:
        with self._lock:
            out = []
            for run in self._runs.get(nslc, []):
                if run.end <= t0 or run.start >= t1:
                    continue
                i0 = 0 if t0 <= run.start else int(np.ceil((t0 - run.start) * run.rate - 1e-3))
                i1 = run.n if t1 >= run.end else int(np.ceil((t1 - run.start) * run.rate - 1e-3))
                if i1 > i0:
                    out.append(run.segment(nslc, i0, min(i1, run.n)))
            return out

    def snapshot(self, t0: float = -np.inf, t1: float = np.inf) -> list[Segment]:
        with self._lock:
            return [s for c in self.channels() for s in self.get(c, t0, t1)]

    def bounds(self, nslc: str | None = None) -> tuple[float, float] | None:
        with self._lock:
            names = [nslc] if nslc else list(self._runs)
            runs = [self._runs[n] for n in names if self._runs.get(n)]
            if not runs:
                return None
            return min(r[0].start for r in runs), max(r[-1].end for r in runs)

    def sample_rate(self, nslc: str) -> float | None:
        with self._lock:
            runs = self._runs.get(nslc)
            return runs[-1].rate if runs else None

    def gaps(self, nslc: str, t0: float = -np.inf, t1: float = np.inf) -> list[tuple[float, float]]:
        with self._lock:
            runs = self._runs.get(nslc, [])
            out = []
            for a, b in zip(runs, runs[1:]):
                if b.start - a.end > 0.5 / a.rate and b.start > t0 and a.end < t1:
                    out.append((a.end, b.start))
            return out

    @property
    def nbytes(self) -> int:
        with self._lock:
            return sum(r.buf.nbytes for runs in self._runs.values() for r in runs)

    def clear(self) -> None:
        with self._lock:
            self._runs.clear()
            self.revision += 1
