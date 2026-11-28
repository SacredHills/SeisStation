"""Open SAC (and miniSEED) files."""
from __future__ import annotations

from pathlib import Path

from app.models.waveform import Segment, merge_segments
from app.recording.miniseed_exporter import from_trace


def load_files(paths) -> list[Segment]:
    from obspy import read
    segments = []
    for path in paths:
        try:
            stream = read(str(path))
        except Exception as exc:
            raise ValueError(f"Cannot read {Path(path).name}: {exc}") from exc
        segments += [from_trace(t) for t in stream]
    return merge_segments(segments)


def sac_headers(path: Path) -> dict:
    """Every header that is actually set in a SAC file."""
    from obspy.io.sac import SACTrace
    try:
        sac = SACTrace.read(str(path), headonly=True)
    except Exception as exc:
        raise ValueError(f"Not a SAC file: {exc}") from exc
    return _headers(sac)


def _headers(sac) -> dict:
    from obspy.io.sac import header as hd
    found = {}
    for key in (*hd.FLOATHDRS, *hd.INTHDRS, *hd.STRHDRS):
        if key.startswith("unused") or key.startswith("internal"):
            continue
        try:
            value = getattr(sac, key)
        except (AttributeError, KeyError, ValueError):
            continue
        if value is not None:
            found[key] = value
    return found
