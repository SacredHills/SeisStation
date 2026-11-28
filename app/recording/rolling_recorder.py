"""Continuous recording into hourly miniSEED files (one per channel)."""
from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path

from app.models.recording import Recording
from app.models.waveform import Segment, merge_segments
from app.recording.miniseed_exporter import append_miniseed, read_segments, repair
from app.utilities.time_utils import to_datetime

log = logging.getLogger(__name__)


class RollingRecorder:
    def __init__(self, root: Path, repository=None, flush_seconds: float = 5.0, min_free_mb: int = 0):
        self.root = Path(root)
        self.repository = repository
        self.flush_seconds = flush_seconds
        self.min_free_mb = min_free_mb
        self.error = ""
        self._pending: list[Segment] = []
        self._open: dict[Path, Recording] = {}
        self._last_flush = time.monotonic()

    def path_for(self, seg: Segment) -> Path:
        t = to_datetime(seg.start)
        top = "continuous_SIMULATED" if seg.nslc.startswith("XX.SIMUL") else "continuous"
        return (self.root / top / f"{t:%Y}" / f"{t:%m}" / f"{t:%d}" / f"{seg.nslc}.{t:%Y%m%dT%H}.mseed")

    def add(self, segments: list[Segment]) -> None:
        for seg in segments:  # split at hour boundaries so each file covers one hour
            while seg.npts:
                boundary = (seg.start // 3600 + 1) * 3600
                head = seg.slice_time(seg.start, boundary)
                if head.npts == 0:
                    head = seg.slice_index(0, 1)
                self._pending.append(head)
                seg = seg.slice_index(head.npts, seg.npts)
        if time.monotonic() - self._last_flush >= self.flush_seconds:
            self.flush()

    def flush(self) -> None:
        self._last_flush = time.monotonic()
        if not self._pending:
            return
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            if self.min_free_mb and shutil.disk_usage(self.root).free < self.min_free_mb * 1024 * 1024:
                raise OSError(f"less than {self.min_free_mb} MB free")
            groups: dict[Path, list[Segment]] = {}
            for seg in self._pending:
                groups.setdefault(self.path_for(seg), []).append(seg)
            for path, parts in groups.items():
                append_miniseed(path, merge_segments(parts))
                self._index(path, parts)
            self._pending.clear()
            self.error = ""
        except OSError as exc:
            self.error = f"Continuous recording failed: {exc}"
            log.error(self.error)
            # keep up to ten minutes of data to write once the disk is usable again
            newest = max(s.end for s in self._pending)
            self._pending = [s for s in self._pending if newest - s.end < 600]

    def _index(self, path: Path, parts: list[Segment]) -> None:
        start, end = min(s.start for s in parts), max(s.end for s in parts)
        rec = self._open.get(path)
        if rec is None:
            rec = self._open[path] = Recording(None, "continuous", str(path), start, end, [parts[0].nslc],
                                               simulated=parts[0].nslc.startswith("XX.SIMUL"))
            if self.repository:
                old = next((r for r in self.repository.all(kind="continuous") if r.path == str(path)), None)
                if old:
                    rec.id, rec.start = old.id, min(old.start, start)
                    rec.end = max(old.end or end, end)
        rec.start, rec.end = min(rec.start, start), max(rec.end or end, end)
        if self.repository:
            self.repository.save(rec)
        # close entries for earlier hours
        for other, old in list(self._open.items()):
            if other != path and old.channels == rec.channels and old.end <= rec.start:
                self._finish(other)

    def _finish(self, path: Path) -> None:
        rec = self._open.pop(path)
        rec.status = "complete"
        if self.repository:
            self.repository.save(rec)

    def close(self) -> None:
        self.flush()
        for path in list(self._open):
            self._finish(path)

    def recover(self) -> int:
        """Mark files left open by a crash, trimming any half written record."""
        if not self.repository:
            return 0
        count = 0
        for rec in self.repository.all(status="recording", kind="continuous"):
            path = Path(rec.path)
            try:
                repair(path)
                segments = read_segments(path)
                rec.start = min(s.start for s in segments)
                rec.end = max(s.end for s in segments)
                rec.status = "interrupted"
            except Exception as exc:
                log.warning("Cannot recover %s: %s", path, exc)
                rec.status = "failed"
            self.repository.save(rec)
            count += 1
        return count

    def apply_retention(self, days: int, now: float | None = None) -> int:
        if not days or not self.repository:
            return 0
        cutoff = (now or time.time()) - days * 86400
        removed = 0
        for rec in self.repository.all(kind="continuous"):
            if rec.status != "recording" and rec.end is not None and rec.end < cutoff:
                Path(rec.path).unlink(missing_ok=True)
                self.repository.delete(rec.id)
                removed += 1
        return removed
