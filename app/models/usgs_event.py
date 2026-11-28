"""Earthquake as reported by USGS. Optional values stay ``None`` when absent."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class UsgsEvent:
    id: str
    time: float
    latitude: float
    longitude: float
    depth_km: float | None
    magnitude: float | None
    magnitude_type: str = ""
    place: str = ""
    url: str = ""
    detail_url: str = ""
    updated: float = 0.0
    status: str = ""
    tsunami: bool = False
    has_shakemap: bool = False
    event_type: str = "earthquake"
