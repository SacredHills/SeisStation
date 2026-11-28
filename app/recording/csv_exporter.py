"""CSV export: one row per sample."""
from __future__ import annotations

import csv
from pathlib import Path

from app.models.waveform import merge_segments
from app.utilities.time_utils import iso


def export_csv(segments, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["nslc", "time_utc", "epoch_seconds", "value"])
        for seg in merge_segments(segments):
            for t, value in zip(seg.times(), seg.data.tolist()):
                writer.writerow([seg.nslc, iso(t), f"{t:.6f}", value])
    return path
