"""Position of the needle for a given instant."""
from __future__ import annotations

from dataclasses import dataclass

from app.drum.drum_calibration import deflection_mm, history_seconds
from app.drum.drum_geometry import ChartGeometry


@dataclass(frozen=True)
class StylusPose:
    axial_mm: float          # position along the drum axis, including deflection
    deflection_mm: float
    writing: bool            # False when there is no data at this instant


def stylus_pose(t: float, segments, profile, drum: dict, geometry: ChartGeometry) -> StylusPose:
    axial = float(geometry.locate(t)[3])
    for segment in segments:
        if segment.start - 1e-6 <= t <= segment.end + 0.5:
            piece = segment.slice_time(t - history_seconds(drum) - 0.5, t + segment.delta)
            if piece.npts and t - piece.end < 0.5:
                mm = float(deflection_mm(piece.data, piece.sample_rate, profile, drum)[-1])
                return StylusPose(axial + mm, mm, True)
    rest = drum["zero_adjust_mm"]
    return StylusPose(axial + rest, rest, False)
