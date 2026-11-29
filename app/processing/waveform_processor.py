"""Prepare display copies of buffered data. Source samples are never modified."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.processing.filtering import StreamingFilter, warmup_seconds
from app.processing.resampling import minmax_envelope


@dataclass
class Trace:
    nslc: str
    x: np.ndarray            # time (UTC seconds); NaN in y breaks the line at gaps
    y: np.ndarray
    units: str
    gaps: list
    peak: float              # largest absolute displayed value
    sample_rate: float


def prepare(segments, t0: float, t1: float, *, max_points: int = 4000, remove_mean: bool = True,
            band: tuple[float, float] | None = None, scale: float = 1.0, units: str = "counts") -> Trace | None:
    """``scale`` multiplies counts into display units (1/sensitivity for physical)."""
    pad = warmup_seconds(band[0]) if band else 0.0
    parts = [s for s in segments if s.end > t0 - pad and s.start < t1 + pad]
    if not parts:
        return None
    visible = [s.slice_time(t0, t1) for s in parts]
    total = sum(v.npts for v in visible)
    if not total:
        return None
    mean = sum(float(np.sum(v.data, dtype=np.float64)) for v in visible) / total if remove_mean else 0.0
    xs, ys, gaps, previous_end = [], [], [], None
    for seg, view in zip(parts, visible):
        if not view.npts:
            continue
        if band:
            piece = seg.slice_time(t0 - pad, t1 + pad)
            filtered = StreamingFilter(band[0], band[1], seg.sample_rate)(piece.data)
            first = int(round((view.start - piece.start) * seg.sample_rate))
            values = filtered[first:first + view.npts]
        else:
            values = view.data.astype(float) - mean
        budget = max(16, int(max_points * view.npts / total))
        x, y = minmax_envelope(view.times(), values * scale, budget)
        if previous_end is not None:
            if view.start - previous_end > 0.5 * view.delta:
                gaps.append((previous_end, view.start))
                xs.append(np.array([previous_end]))
                ys.append(np.array([np.nan]))
        xs.append(x)
        ys.append(y)
        previous_end = view.end
    if not xs:
        return None
    x, y = np.concatenate(xs), np.concatenate(ys)
    return Trace(parts[0].nslc, x, y, units, gaps, float(np.nanmax(np.abs(y))), parts[-1].sample_rate)
