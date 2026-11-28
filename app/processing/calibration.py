"""Counts -> physical units.

    physical = (counts - zero_offset) / sensitivity * calibration_factor

This is a *flat-band sensitivity* conversion. It is only valid inside the flat
part of the instrument response (about 0.5-40 Hz for Raspberry Shake velocity
channels) and is not an instrument deconvolution.

Nominal sensitivities (±10 %): Raspberry Shake technical specifications,
https://raspberryshake.org/media/global-technical-specifications.pdf
For the best accuracy use your station's response file and the custom values.
"""
from __future__ import annotations

import numpy as np

from app.models.channel import describe_channel

# model -> (velocity counts/(m/s), acceleration counts/(m/s²), pressure counts/Pa)
MODELS: dict[str, tuple[float | None, float | None, float | None]] = {
    "RS1D V7+": (3.9965e8, None, None),
    "RS1D V6": (3.81e8, None, None),
    "RS1D V4/V5": (4.69e8, None, None),
    "RS3D V5+": (3.60e8, None, None),
    "RS3D V3": (3.53e8, None, None),
    "RS4D V6+": (3.9965e8, 3.845e5, None),
    "RS4D V5": (3.36e8, 3.87e5, None),
    "RS4D V4": (4.05e8, 3.96e5, None),
    "RS&BOOM": (3.9965e8, None, 56000.0),
    "RBOOM": (None, None, 56000.0),
}


def sensitivity_for(channel: str, station: dict) -> float | None:
    """Counts per SI unit for a channel, or None when it is not known."""
    info = describe_channel(channel)
    index = {"velocity": 0, "acceleration": 1, "pressure": 2}.get(info.quantity)
    if index is None:
        return None
    model = station.get("model", "Custom")
    if model == "Custom":
        key = ("velocity_sensitivity", "acceleration_sensitivity", "pressure_sensitivity")[index]
        return float(station[key])
    return MODELS[model][index]


def to_physical(counts: np.ndarray, sensitivity: float, factor: float = 1.0, offset: float = 0.0) -> np.ndarray:
    if sensitivity <= 0:
        raise ValueError("sensitivity must be positive")
    return (np.asarray(counts, dtype=float) - offset) / sensitivity * factor
