"""Event and manual recordings with pre-trigger data.

Data are appended to ``waveform.mseed.part`` as they arrive, so a crash loses at
most the last few seconds. Finalisation writes ``waveform.mseed`` (original
samples), one SAC file per channel and ``event_info.json``.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from app.models.waveform import Segment, merge_segments
from app.recording import miniseed_exporter as mseed
from app.recording.recording_metadata import read_json, write_json
from app.recording.sac_exporter import export_sac
from app.utilities.time_utils import iso, to_datetime

log = logging.getLogger(__name__)
PART, META, INFO = "waveform.mseed.part", "recording.json", "event_info.json"


def event_folder(root: Path, start: float, simulated: bool, kind: str = "event") -> Path:
    t = to_datetime(start)
    name = f"{'SIM_' if simulated else ''}{kind.title()}_{t:%Y-%m-%d_%H%M%S}"
    base = Path(root) / f"{t:%Y}" / f"{t:%m}"
    folder, n = base / name, 2
    while folder.exists():
        folder = base / f"{name}_{n}"
        n += 1
    return folder


class ActiveRecording:
    def __init__(self, folder: Path, meta: dict, flush_seconds: float = 2.0):
        self.folder, self.meta = folder, meta
        self.flush_seconds = flush_seconds
        self.deadline: float | None = None          # data time at which to finalise
        self.deadline_wall: float | None = None
        self.last_data = time.monotonic()
        self._pending: list[Segment] = []
        self._flushed = time.monotonic()
        self.watermarks: dict[str, float] = {}
        folder.mkdir(parents=True, exist_ok=True)
        write_json(folder / META, meta)

    def add(self, segments: list[Segment]) -> None:
        for seg in segments:
            seg = seg.slice_time(self.meta["window_start"], self.deadline or float("inf"))
            if seg.npts:
                self._pending.append(seg)
        for seg in segments:
            self.watermarks[seg.nslc] = max(self.watermarks.get(seg.nslc, 0), seg.end)
        self.last_data = time.monotonic()
        if time.monotonic() - self._flushed >= self.flush_seconds:
            self.flush()

    def flush(self) -> None:
        self._flushed = time.monotonic()
        mseed.append_miniseed(self.folder / PART, self._pending)
        self._pending.clear()

    def stop_at(self, end: float, grace: float = 20.0) -> None:
        self.deadline = end
        self.deadline_wall = time.monotonic() + max(0.0, end - time.time()) + grace

    @property
    def due(self) -> bool:
        if self.deadline is None:
            return False
        complete = bool(self.watermarks) and min(self.watermarks.values()) >= self.deadline
        return complete or time.monotonic() >= self.deadline_wall


def finalize(folder: Path, status: str = "complete", extra: dict | None = None) -> dict:
    """Turn a recording folder into its final files; returns the info document."""
    folder = Path(folder)
    meta = read_json(folder / META)
    meta.update(extra or {})
    part = folder / PART
    segments: list[Segment] = []
    if part.exists():
        mseed.repair(part)
        segments = mseed.read_segments(part)
    window_end = meta.get("window_end")
    if window_end:
        segments = [s.slice_time(meta["window_start"], window_end) for s in segments]
    segments = merge_segments([s for s in segments if s.npts])
    files = []
    if segments:
        mseed.write_miniseed(folder / "waveform.mseed", segments)
        files.append("waveform.mseed")
        usgs = meta.get("usgs_origin")
        files += [p.name for p in export_sac(segments, folder, station=meta.get("station"), event=usgs,
                                             sensitivities=meta.get("sensitivities"), overwrite=True)]
    else:
        status = "failed"
    info = {**meta, "status": status, "files": files,
            "channels": sorted({s.nslc for s in segments}),
            "data_start": iso(min(s.start for s in segments)) if segments else None,
            "data_end": iso(max(s.end for s in segments)) if segments else None,
            "segments": [{"nslc": s.nslc, "start": iso(s.start), "samples": s.npts,
                          "sample_rate": s.sample_rate} for s in segments],
            "start_epoch": min((s.start for s in segments), default=meta["window_start"]),
            "end_epoch": max((s.end for s in segments), default=meta["window_start"])}
    write_json(folder / INFO, info)
    part.unlink(missing_ok=True)
    (folder / META).unlink(missing_ok=True)
    return info


def find_unfinished(root: Path) -> list[Path]:
    return sorted(p.parent for p in Path(root).glob(f"*/*/*/{META}"))
