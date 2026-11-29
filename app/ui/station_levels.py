"""Each network station's own spectrogram colors, shared by its window and the side panel."""
from __future__ import annotations

import numpy as np

PREFERENCE = "ui.station_spectrograms"        # {station: {setting: value}}
NAMES = ("db_min", "db_max", "sensitivity_db", "palette")


def auto_range(values) -> tuple[float, float] | None:
    """A dB range fitting the data shown; None when there is nothing to fit."""
    values = values[np.isfinite(values)]
    if not values.size:
        return None
    low, high = np.percentile(values, (5, 99.5))
    return float(np.floor(low)), float(max(np.ceil(high), np.floor(low) + 10))


class StationLevels:
    """Until the station is adjusted, ``db_min``/``db_max`` are None: the range follows the data."""

    def __init__(self, preferences, settings, key: str):
        self.preferences, self.settings, self.key = preferences, settings, key

    def values(self) -> dict:
        defaults = {"db_min": None, "db_max": None, "sensitivity_db": 0.0,
                    "palette": self.settings.get("spectrogram", "station_palette")}
        return defaults | self.preferences.get(PREFERENCE, {}).get(self.key, {})

    def set(self, **values) -> None:
        stored = self.preferences.get(PREFERENCE, {})
        stored[self.key] = stored.get(self.key, {}) | values
        self.preferences.set(PREFERENCE, stored)
