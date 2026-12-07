"""Turn arrival picks from several stations into a possible earthquake.

A grid search looks for a place and origin time from which P waves (IASP91
travel times, 10 km depth) would reach several stations when they triggered.
The result is an automatic estimate, not a confirmed earthquake, and carries no
magnitude.
"""
from __future__ import annotations

import functools
from dataclasses import dataclass, field

import numpy as np

from app.utilities.unit_conversion import EARTH_RADIUS_KM, KM_PER_DEGREE

DEPTH_KM = 10.0
MAX_DISTANCE_DEG = 15.0
WINDOW = 100.0          # picks of one event arrive within this many seconds
MAX_NEAREST_KM = 100.0   # the closest station that picked must be this near the source
MAX_GAP_DEGREES = 200.0  # largest empty angle around the source, seen from the stations that picked
TOLERANCE = 1.8         # largest accepted travel time residual (s)
MAX_RMS = 1.2


@dataclass(frozen=True)
class Pick:
    station: str
    latitude: float
    longitude: float
    time: float


@dataclass
class Estimate:
    origin: float
    latitude: float
    longitude: float
    rms: float
    picks: list = field(default_factory=list)
    ident: str = ""
    updated: float = 0.0

    @property
    def stations(self) -> int:
        return len(self.picks)


@functools.lru_cache(maxsize=1)
def travel_table() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(distance km, P seconds, S seconds) for a shallow source."""
    from obspy.taup import TauPyModel
    model = TauPyModel("iasp91")
    degrees = np.concatenate([np.arange(0, 2, 0.2), np.arange(2, MAX_DISTANCE_DEG + 0.01, 0.5)])
    times = []
    for phases in (["p", "P", "Pn"], ["s", "S", "Sn"]):
        column = []
        for d in degrees:
            arrivals = model.get_travel_times(source_depth_in_km=DEPTH_KM, distance_in_degree=float(d),
                                              phase_list=phases)
            column.append(min((a.time for a in arrivals), default=np.nan))
        column = np.array(column)
        known = np.isfinite(column)
        times.append(np.maximum.accumulate(np.interp(degrees, degrees[known], column[known])))
    return degrees * KM_PER_DEGREE, times[0], times[1]


def wave_radius_km(elapsed: float, phase: str = "P") -> float | None:
    """How far a wave has travelled along the surface; None beyond the table."""
    distance, p, s = travel_table()
    times = p if phase == "P" else s
    if elapsed > times[-1]:
        return None
    if elapsed <= times[0]:
        return 0.0
    return float(np.interp(elapsed, times, distance))


def travel_time(distance_km, phase: str = "P"):
    distance, p, s = travel_table()
    return np.interp(distance_km, distance, p if phase == "P" else s)


def distances_km(lat, lon, lats, lons):
    """Great circle distances; lat/lon of shape (n,) against stations (m,) -> (n, m)."""
    a, b = np.radians(lat)[:, None], np.radians(lats)[None, :]
    dl = np.radians(lons[None, :] - lon[:, None])
    h = np.sin((b - a) / 2) ** 2 + np.cos(a) * np.cos(b) * np.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def _search(lats, lons, times, centre, half, step):
    """Best grid node: most picks explained, then smallest residual."""
    la = np.arange(centre[0] - half, centre[0] + half + step / 2, step)
    stretch = max(0.2, np.cos(np.radians(centre[0])))
    lo = np.arange(centre[1] - half / stretch, centre[1] + half / stretch + step / 2, step / stretch)
    grid_la, grid_lo = (g.ravel() for g in np.meshgrid(np.clip(la, -89, 89), lo))
    origins = times[None, :] - travel_time(distances_km(grid_la, grid_lo, lats, lons))
    # try each pick's implied origin time as the reference: outliers cannot drag it
    residual = origins[:, None, :] - origins[:, :, None]         # (node, reference, pick)
    inlier = np.abs(residual) <= TOLERANCE
    counts = inlier.sum(axis=2)
    cost = np.where(inlier, residual ** 2, 0).sum(axis=2) / np.maximum(counts, 1)
    score = counts - np.minimum(np.sqrt(cost) / (2 * TOLERANCE), 0.99)
    node, ref = np.unravel_index(int(np.argmax(score)), score.shape)
    keep = inlier[node, ref]
    origin = float(origins[node, keep].mean())
    keep = np.abs(origins[node] - origin) <= TOLERANCE
    if not keep.any():
        return None
    origin = float(origins[node, keep].mean())
    rms = float(np.sqrt(np.mean((origins[node, keep] - origin) ** 2)))
    return float(grid_la[node]), float(grid_lo[node]), origin, rms, keep


def locate(picks: list[Pick], active: list[tuple[str, float, float]], min_stations: int = 5) -> Estimate | None:
    """Estimate a source from picks. ``active`` lists (station, lat, lon) now delivering data."""
    first = {}
    for pick in sorted(picks, key=lambda p: p.time):
        first.setdefault(pick.station, pick)
    picks = list(first.values())[:24]                     # earliest pick of each station
    if len(picks) < min_stations:
        return None
    lats = np.array([p.latitude for p in picks])
    lons = np.array([p.longitude for p in picks])
    times = np.array([p.time for p in picks])
    # start around the earliest arrivals: the source is usually near them
    centre = (float(lats[:3].mean()), float(lons[:3].mean()))
    found = _search(lats, lons, times, centre, 4.0, 0.25)
    if found is None or found[4].sum() < min_stations:
        return None
    found = _search(lats, lons, times, found[:2], 0.3, 0.03) or found
    lat, lon, origin, rms, keep = found
    if keep.sum() < min_stations or rms > MAX_RMS:
        return None
    used = [p for p, k in zip(picks, keep) if k]
    # a real wave front triggers most of the stations it has passed
    la, lo = np.array([lat]), np.array([lon])
    own = np.sort(distances_km(la, lo, np.array([p.latitude for p in used]),
                               np.array([p.longitude for p in used]))[0])
    reach = own[min_stations - 1]                          # distance covered by the core stations
    if active:
        d = distances_km(la, lo, np.array([a[1] for a in active]), np.array([a[2] for a in active]))[0]
        inside = {a[0] for a, dist in zip(active, d) if dist <= reach}
        triggered = inside & {p.station for p in used}
        if inside and len(triggered) / len(inside) < 0.6:
            return None
    if own[0] > MAX_NEAREST_KM:
        return None                                        # no nearby station: too poorly constrained
    # a source outside the network, with the stations all on one side, is only a guess
    bearings = np.sort(np.arctan2(
        (np.array([p.longitude for p in used]) - lon) * np.cos(np.radians(lat)),
        np.array([p.latitude for p in used]) - lat))
    gap = float(np.degrees(np.max(np.diff(np.concatenate([bearings, [bearings[0] + 2 * np.pi]])))))
    if gap > MAX_GAP_DEGREES:
        return None
    return Estimate(origin, lat, lon, rms, used)
