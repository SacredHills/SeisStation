"""SAC export through ObsPy.

* One file per channel per continuous stretch (gaps are never filled).
* SAC stores 32-bit floats; Raspberry Shake 24-bit counts are represented
  exactly. Integers beyond ±2²⁴ would be rounded and are reported.
* Only headers with known values are written.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from app.models.waveform import Segment, merge_segments
from app.recording.miniseed_exporter import to_trace

log = logging.getLogger(__name__)
EXACT_LIMIT = 2 ** 24


def export_sac(segments: list[Segment], folder: Path, *, station: dict | None = None, event: dict | None = None,
               sensitivities: dict | None = None, overwrite: bool = False) -> list[Path]:
    """``station``: latitude/longitude/elevation_m. ``event``: any of origin_time,
    latitude, longitude, depth_km, magnitude, id, confirmed."""
    from obspy.io.sac import SACTrace
    segments = merge_segments(segments)
    if not segments:
        raise ValueError("no data in the selected range")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names: dict[str, int] = {}
    written = []
    stations = {s.nslc.split(".")[1] for s in segments}
    for seg in segments:
        channel = seg.channel if len(stations) == 1 else seg.nslc.replace("..", ".").replace(".", "_")
        names[channel] = names.get(channel, 0) + 1
        stem = channel if names[channel] == 1 else f"{channel}_{names[channel]:02d}"
        path = folder / f"{stem}.sac"
        if not overwrite:
            n = 2
            while path.exists():
                path = folder / f"{stem}-{n}.sac"
                n += 1
        if seg.data.dtype.kind in "iu" and np.abs(seg.data.astype(np.int64)).max() > EXACT_LIMIT:
            log.warning("%s: values exceed 2^24 and are rounded in SAC float32", seg.nslc)
        trace = to_trace(seg)
        trace.data = np.require(seg.data, dtype=np.float32)
        sac = SACTrace.from_obspy_trace(trace)
        if station:
            for header, key in (("stla", "latitude"), ("stlo", "longitude"), ("stel", "elevation_m")):
                if station.get(key) is not None:
                    setattr(sac, header, float(station[key]))
        if sensitivities is not None and not seg.simulated:
            sac.kuser0 = "COUNTS"
            value = sensitivities.get(seg.channel)
            if value:
                sac.user0 = float(value)      # nominal counts per SI unit
                sac.kuser1 = "CNTPERSI"
        if seg.simulated or seg.nslc.startswith("XX.SIMUL"):
            sac.kuser2 = "SIMULATD"
        if event:
            from obspy import UTCDateTime
            if event.get("origin_time") is not None:
                sac.o = UTCDateTime(event["origin_time"]) - sac.reftime
            for header, key in (("evla", "latitude"), ("evlo", "longitude"), ("evdp", "depth_km"),
                                ("mag", "magnitude")):
                if event.get(key) is not None:
                    setattr(sac, header, float(event[key]))
            if event.get("id"):
                sac.kevnm = str(event["id"])[:16]
                if not event.get("confirmed"):
                    sac.kuser2 = "UNCONFRM"
        sac.write(str(path))
        written.append(path)
    return written
