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
from dataclasses import dataclass

import numpy as np

MARGIN_MM = 12.0


@dataclass(frozen=True)
class ChartGeometry:
    rpm: float = 1.0
    circumference_mm: float = 600.0
    width_mm: float = 300.0
    advance_mm: float = 10.0
    chart_mode: str = "helical"

    @classmethod
    def from_settings(cls, drum: dict) -> "ChartGeometry":
        return cls(drum["rpm"], drum["circumference_mm"], drum["width_mm"],
                   min(drum["advance_mm"], drum["width_mm"] - 2 * MARGIN_MM), drum["chart_mode"])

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

    def sheet_of(self, t: float) -> int:
        return int(math.floor(t / self.period)) // self.rows

    def sheet_start(self, sheet: int) -> float:
        return sheet * self.rows * self.period

    def locate(self, t):
        """Vectorised: returns (sheet, row, u, axial_mm)."""
        turns = np.asarray(t, dtype=float) / self.period
        revolution = np.floor(turns + 1e-9)
        u = np.clip(turns - revolution, 0.0, 1.0)
        sheet, row = np.divmod(revolution.astype(np.int64), self.rows)
        offset = u if self.chart_mode == "helical" else 0.5
        return sheet, row, u, MARGIN_MM + (row + offset) * self.advance_mm

    def angle_degrees(self, t: float) -> float:
        """Drum rotation that places time ``t`` under the stylus."""
        return float((t / self.period) % 1.0) * 360.0


def cylinder_mesh(radius: float, width: float, slices: int = 144) -> tuple[np.ndarray, np.ndarray]:
    """Open cylinder along X. Interleaved (position, normal, uv) float32 and uint32 indices.

    u runs once around the circumference (angle 0 faces +Z, increasing upward);
    v runs along the axis from -X to +X.
    """
    u = np.linspace(0.0, 1.0, slices + 1)
    theta = 2 * np.pi * u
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
        indices += [a, c, b, b, c, d]          # counter-clockwise seen from outside
    return vertices, np.array(indices, dtype=np.uint32)
