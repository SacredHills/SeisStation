"""One sheet of recording paper as an image (texture of the drum)."""
from __future__ import annotations

import numpy as np
from PySide6.QtGui import QColor, QImage, QPainter

from app.drum.drum_geometry import ChartGeometry
from app.drum.paper_grid import draw_grid

MAX_TEXTURE = 4096


def px_per_mm(geometry: ChartGeometry) -> float:
    return min(4.0, MAX_TEXTURE / geometry.circumference_mm, MAX_TEXTURE / geometry.width_mm)


def paper_texture(width: int, height: int) -> QImage:
    """Warm off-white paper with a fixed (seeded) grain."""
    rng = np.random.default_rng(7)
    grain = rng.integers(-5, 6, (height // 2 + 1, width // 2 + 1), dtype=np.int16)
    grain = np.repeat(np.repeat(grain, 2, axis=0), 2, axis=1)[:height, :width]
    pixels = np.empty((height, width, 4), dtype=np.uint8)
    for channel, base in enumerate((243, 237, 221)):   # R, G, B
        pixels[..., channel] = np.clip(base + grain, 0, 255)
    pixels[..., 3] = 255
    image = QImage(pixels.tobytes(), width, height, width * 4, QImage.Format.Format_RGBA8888)
    return image.convertToFormat(QImage.Format.Format_RGBA8888)


class PaperSurface:
    def __init__(self, geometry: ChartGeometry, drum: dict):
        self.geometry = geometry
        self.drum = drum
        self.scale = px_per_mm(geometry)
        self.width = max(64, int(round(geometry.circumference_mm * self.scale)))
        self.height = max(64, int(round(geometry.width_mm * self.scale)))
        self._blank = paper_texture(self.width, self.height)
        self.sheet = None
        self.simulated = False
        self.image = self._blank.copy()
        self.revision = 0

    def new_sheet(self, sheet: int, simulated: bool = False) -> None:
        self.sheet, self.simulated = sheet, simulated
        self.image = self._blank.copy()
        painter = QPainter(self.image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_grid(painter, self.geometry, self.drum, self.scale, sheet, simulated)
        painter.end()
        self.revision += 1

    def ink(self) -> QColor:
        return QColor(self.drum["trace_color"])
