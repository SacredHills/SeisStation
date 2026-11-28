from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Station:
    network: str = "AM"
    code: str = "R0000"
    location: str = "00"
    latitude: float | None = None
    longitude: float | None = None
    elevation_m: float | None = None
    model: str = "RS1D V7+"

    @property
    def has_coordinates(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    @property
    def label(self) -> str:
        return f"{self.network}.{self.code}"
