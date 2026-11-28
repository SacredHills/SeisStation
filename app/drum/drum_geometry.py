"""Time -> paper mapping and the cylinder mesh.

The mapping depends only on absolute UTC time and the chart settings, so the
same recording with the same settings always lands on the same place:

    period      = 60 / rpm                       seconds per revolution
    revolution  = floor(t / period)
    u           = t / period - revolution        fraction of the circumference
    sheet, row  = divmod(revolution, rows)
    axial       = margin + (row + u) * advance   (helical)
    axial       = margin + (row + 0.5) * advance (stepped)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

MARGIN_MM = 12.0


@dataclass(frozen=True)
class ChartGeometry:
    rpm: float = 1.0
    circumference_mm: float = 600.0
    width_mm: float = 300.0
    advance_mm: float = 10.0
    chart_mode: str = "helical"
    direction: int = -1          # -1: the front of the drum moves up, +1: down
    first_revolution: int = 0    # revolution (counted from 1970) that starts a sheet at the left edge

    @classmethod
    def from_settings(cls, drum: dict) -> "ChartGeometry":
        return cls(drum["rpm"], drum["circumference_mm"], drum["width_mm"],
                   min(drum["advance_mm"], drum["width_mm"] - 2 * MARGIN_MM), drum["chart_mode"],
                   1 if drum["rotation"] == "down" else -1)

    @property
    def period(self) -> float:
        return 60.0 / self.rpm

    @property
    def paper_speed_mm_s(self) -> float:
        return self.circumference_mm / self.period

    @property
    def radius_mm(self) -> float:
        return self.circumference_mm / (2 * math.pi)

    @property
    def rows(self) -> int:
        return max(1, int((self.width_mm - 2 * MARGIN_MM) / self.advance_mm + 1e-9))

    @property
    def sheet_seconds(self) -> float:
        return self.rows * self.period

    def anchored_at(self, t: float) -> "ChartGeometry":
        """The same chart with a sheet beginning in the revolution that holds ``t``."""
        return replace(self, first_revolution=int(math.floor(t / self.period)))

    def sheet_of(self, t: float) -> int:
        return (int(math.floor(t / self.period)) - self.first_revolution) // self.rows

    def sheet_start(self, sheet: int) -> float:
        return (self.first_revolution + sheet * self.rows) * self.period

    def locate(self, t):
        """Vectorised: returns (sheet, row, u, axial_mm)."""
        turns = np.asarray(t, dtype=float) / self.period
        revolution = np.floor(turns + 1e-9)
        u = np.clip(turns - revolution, 0.0, 1.0)
        sheet, row = np.divmod(revolution.astype(np.int64) - self.first_revolution, self.rows)
        offset = u if self.chart_mode == "helical" else 0.5
        return sheet, row, u, MARGIN_MM + (row + offset) * self.advance_mm

    def angle_degrees(self, t: float) -> float:
        """Signed drum rotation that places time ``t`` under the stylus."""
        return self.direction * float((t / self.period) % 1.0) * 360.0


def cylinder_mesh(radius: float, width: float, slices: int = 144,
                  direction: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Open cylinder along X. Interleaved (position, normal, uv) float32 and uint32 indices.

    u runs once around the circumference from angle 0 (facing +Z), upward for
    direction +1 and downward for -1;
    v runs along the axis from -X to +X.
    """
    u = np.linspace(0.0, 1.0, slices + 1)
    theta = direction * 2 * np.pi * u
    normals = np.stack([np.zeros_like(theta), np.sin(theta), np.cos(theta)], axis=1)
    vertices = []
    for x, v in ((-width / 2, 0.0), (width / 2, 1.0)):
        position = normals * radius
        position[:, 0] = x
        uv = np.stack([u, np.full_like(u, v)], axis=1)
        vertices.append(np.hstack([position, normals, uv]))
    vertices = np.vstack(vertices).astype(np.float32)
    n = slices + 1
    indices = []
    for i in range(slices):
        a, b, c, d = i, i + 1, n + i, n + i + 1
        # counter-clockwise seen from outside, whichever way u runs
        indices += [a, c, b, b, c, d] if direction > 0 else [a, b, c, b, d, c]
    return vertices, np.array(indices, dtype=np.uint32)
