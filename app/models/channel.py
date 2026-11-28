"""Raspberry Shake channel naming and nominal characteristics."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChannelInfo:
    code: str
    description: str
    quantity: str   # "velocity" | "acceleration" | "pressure" | "unknown"
    units: str      # SI units after sensitivity conversion


def describe_channel(code: str) -> ChannelInfo:
    orientation = {"Z": "vertical", "N": "north", "E": "east"}.get(code[-1:], "")
    if len(code) == 3 and code[1] == "H":
        return ChannelInfo(code, f"Geophone {orientation}".strip(), "velocity", "m/s")
    if len(code) == 3 and code[1] == "N":
        return ChannelInfo(code, f"Accelerometer {orientation}".strip(), "acceleration", "m/s²")
    if code.endswith("DF"):
        return ChannelInfo(code, "Infrasound pressure", "pressure", "Pa")
    return ChannelInfo(code, "Unknown channel", "unknown", "counts")
