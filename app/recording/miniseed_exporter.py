"""miniSEED writing (original sample values and data type preserved)."""
from __future__ import annotations

import io
import os
from pathlib import Path

import numpy as np

from app.models.waveform import Segment, merge_segments

RECORD_LENGTH = 512


def to_trace(seg: Segment):
    from obspy import Trace, UTCDateTime
    network, station, location, channel = seg.nslc.split(".")
    data = np.ascontiguousarray(seg.data)
    if data.dtype.kind in "iu":
        data = data.astype(np.int32)
    return Trace(data=data.copy(), header={
        "network": network, "station": station, "location": location, "channel": channel,
        "sampling_rate": seg.sample_rate, "starttime": UTCDateTime(seg.start)})


def from_trace(trace, source: str = "file") -> Segment:
    return Segment(trace.id, trace.stats.starttime.timestamp, float(trace.stats.sampling_rate),
                   np.asarray(trace.data), source)


def encode(segments: list[Segment]) -> bytes:
    from obspy import Stream
    out = io.BytesIO()
    Stream([to_trace(s) for s in merge_segments(segments)]).write(out, format="MSEED", reclen=RECORD_LENGTH)
    return out.getvalue()


def append_miniseed(path: Path, segments: list[Segment]) -> None:
    """Append whole records; an interrupted write only damages the last record."""
    if not segments:
        return
    blob = encode(segments)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "ab") as handle:
        handle.write(blob)
        handle.flush()
        os.fsync(handle.fileno())


def write_miniseed(path: Path, segments: list[Segment]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode(segments))
    return path


def repair(path: Path) -> int:
    """Cut a partially written trailing record. Returns the bytes removed."""
    path = Path(path)
    excess = path.stat().st_size % RECORD_LENGTH
    if excess:
        with open(path, "r+b") as handle:
            handle.truncate(path.stat().st_size - excess)
    return excess


def read_segments(path: Path, source: str = "file") -> list[Segment]:
    from obspy import read
    if Path(path).stat().st_size == 0:
        return []
    return merge_segments([from_trace(t, source) for t in read(str(path), format="MSEED")])
