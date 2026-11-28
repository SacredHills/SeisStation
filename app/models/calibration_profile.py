"""Calibration: instrument (scientific) values are kept apart from display gains."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields


@dataclass
class CalibrationProfile:
    name: str = "Default (raw counts)"
    # --- instrument calibration (scientific) ---
    input_units: str = "counts"             # "counts" | "physical"
    sensitivity: float = 3.9965e8           # counts per m/s (or per m/s², Pa)
    physical_units: str = "m/s"
    calibration_factor: float = 1.0         # user correction applied to physical values
    zero_offset_counts: float = 0.0         # subtracted from raw counts
    # --- chart mapping ---
    mm_per_count: float = 0.002             # used when input_units == "counts"
    mm_per_unit: float = 8.0e5              # mm of pen travel per physical unit
    # --- display only (NOT a calibration) ---
    stylus_gain: float = 1.0
    needle_sensitivity: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "CalibrationProfile":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})
