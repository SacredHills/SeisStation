"""Geographic and unit helpers."""
from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088
KM_PER_DEGREE = math.pi * EARTH_RADIUS_KM / 180.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great circle distance on a spherical Earth (adequate for catalogue matching)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def format_amplitude(value: float, units: str) -> str:
    """Human readable amplitude; velocity/acceleration are shown with SI prefixes."""
    if units == "counts":
        return f"{value:,.0f} counts"
    magnitude = abs(value)
    for scale, prefix in ((1.0, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n")):
        if magnitude >= scale:
            return f"{value / scale:.3g} {prefix}{units}"
    return f"{value / 1e-9:.3g} n{units}"
