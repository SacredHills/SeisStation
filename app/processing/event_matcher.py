"""Associate local detections with USGS catalogue events (always tentative).

Expected P and S arrival times come from ObsPy TauP with the IASP91 model. A
candidate is a *Potential match* when the detection starts within the P arrival
tolerance and the magnitude is plausible at that distance; a *Possible match*
when it merely falls in the wider P-to-S window. Neither is a confirmation.
An earthquake far too small to be felt that far away is not listed at all,
however well its timing agrees.

The plausibility rule  M >= 1.7*log10(distance_km) - 0.5  is a rough screening
heuristic for a small ground-coupled sensor, not a detection-threshold model.
Quakes up to ``TOO_SMALL_MARGIN`` below it can still be a *Possible match*.
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass

from app.models.usgs_event import UsgsEvent
from app.utilities.unit_conversion import KM_PER_DEGREE, haversine_km

POTENTIAL, POSSIBLE, NONE = "Potential match", "Possible match", "No match found"
P_PHASES = ["p", "P", "Pn", "Pg", "Pdiff", "PKP", "PKIKP"]
S_PHASES = ["s", "S", "Sn", "Sg", "Sdiff", "SKS", "SKIKS"]
MAX_TRAVEL = 2000.0
TOO_SMALL_MARGIN = 1.0       # magnitude units below the plausibility rule


@dataclass
class Match:
    usgs_id: str
    category: str
    score: float
    distance_km: float
    predicted_p: float
    predicted_s: float | None
    explanation: str


@functools.lru_cache(maxsize=1)
def _model():
    from obspy.taup import TauPyModel
    return TauPyModel("iasp91")


@functools.lru_cache(maxsize=4096)
def travel_times(distance_deg: float, depth_km: float) -> tuple[float | None, float | None]:
    arrivals = _model().get_travel_times(source_depth_in_km=depth_km, distance_in_degree=distance_deg,
                                         phase_list=P_PHASES + S_PHASES)
    p = min((a.time for a in arrivals if a.name in P_PHASES), default=None)
    s = min((a.time for a in arrivals if a.name in S_PHASES), default=None)
    return p, s


def _needed(distance_km: float) -> float:
    return 1.7 * math.log10(max(distance_km, 10.0)) - 0.5


def plausible(magnitude: float | None, distance_km: float) -> bool | None:
    if magnitude is None:
        return None
    return magnitude >= _needed(distance_km)


def too_small(magnitude: float | None, distance_km: float) -> bool:
    """True when the quake cannot sensibly explain a signal at this distance."""
    return magnitude is not None and magnitude < _needed(distance_km) - TOO_SMALL_MARGIN


def match_event(start: float, latitude: float, longitude: float, candidates: list[UsgsEvent], *,
                p_tolerance: float = 15.0, extra: float = 120.0, max_distance_km: float = 20040.0,
                limit: int = 5) -> list[Match]:
    matches = []
    for quake in candidates:
        lead = start - quake.time
        if lead < -p_tolerance or lead > MAX_TRAVEL + extra:
            continue
        distance = haversine_km(latitude, longitude, quake.latitude, quake.longitude)
        if distance > max_distance_km or lead > distance / 3.0 + extra + 60:
            continue  # too slow for any body wave
        if too_small(quake.magnitude, distance):
            continue
        depth = min(max(quake.depth_km or 10.0, 0.0), 700.0)
        p, s = travel_times(round(distance / KM_PER_DEGREE, 2), round(depth, 0))
        if p is None:
            continue
        residual = start - (quake.time + p)
        late_limit = ((s - p) if s else 0.0) + extra
        if residual < -2 * p_tolerance or residual > late_limit:
            continue
        fits = plausible(quake.magnitude, distance)
        timing = max(0.0, 1.0 - abs(residual) / max(late_limit, 2 * p_tolerance))
        score = timing * {True: 1.0, None: 0.6, False: 0.3}[fits]
        category = POTENTIAL if abs(residual) <= p_tolerance and fits is True else POSSIBLE
        notes = [f"detection {residual:+.1f} s from predicted P (IASP91)",
                 f"{distance:,.0f} km from station"]
        if quake.depth_km is None:
            notes.append("depth unknown; 10 km assumed for travel time")
        if fits is False:
            notes.append("magnitude is small for this distance")
        if fits is None:
            notes.append("magnitude not available")
        matches.append(Match(quake.id, category, round(score, 3), distance, quake.time + p,
                             quake.time + s if s else None, "; ".join(notes)))
    matches.sort(key=lambda m: (m.category != POTENTIAL, -m.score))
    return matches[:limit]
