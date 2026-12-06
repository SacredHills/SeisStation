"""Name of the nearest town to a station, from GeoNames populated places (CC BY 4.0, geonames.org)."""
from __future__ import annotations

import functools

import numpy as np

from app.network.associator import distances_km
from app.utilities.platform_utils import asset_path


@functools.lru_cache(maxsize=1)
def _places() -> tuple[list[tuple[str, str, str]], np.ndarray, np.ndarray]:
    names, lats, lons = [], [], []
    for line in asset_path("maps", "places.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        name, region, country, lat, lon = line.split("\t")
        names.append((name, region, country))
        lats.append(float(lat))
        lons.append(float(lon))
    return names, np.array(lats), np.array(lons)


def nearest(latitude: float, longitude: float):
    """(name, region, country, km) of the closest listed town, or None."""
    names, lats, lons = _places()
    if not names:
        return None
    # a cheap flat-earth search over the whole list, then the exact distance for the winner
    dlon = (lons - longitude + 180.0) % 360.0 - 180.0
    i = int(np.argmin((lats - latitude) ** 2 + (dlon * np.cos(np.radians(latitude))) ** 2))
    km = float(distances_km(np.array([latitude]), np.array([longitude]), lats[i:i + 1], lons[i:i + 1])[0][0])
    return (*names[i], km)


@functools.lru_cache(maxsize=4096)
def label(latitude: float, longitude: float) -> str:
    """For example ``near Riverside, California · 12 km``; the list holds places of about 500 people and more."""
    found = nearest(latitude, longitude)
    if found is None:
        return ""
    name, region, country, km = found
    where = region if region and region != name else country
    return f"near {name}, {where} · {km:,.0f} km" if where else f"near {name} · {km:,.0f} km"
