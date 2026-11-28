"""Grid and time markings. Image x = around the drum, image y = along the axis."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QLineF, QPointF
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QTransform

from app.drum.drum_geometry import MARGIN_MM, ChartGeometry
from app.utilities.time_utils import to_datetime

MINOR = QColor(184, 92, 72, 105)
MAJOR = QColor(155, 55, 42, 185)
INK = QColor(110, 40, 30)


def draw_grid(painter: QPainter, geometry: ChartGeometry, drum: dict, px_per_mm: float,
              sheet: int, simulated: bool = False) -> None:
    width = geometry.circumference_mm * px_per_mm
    height = geometry.width_mm * px_per_mm
    period = geometry.period
    minor, major = drum["grid_minor_seconds"], drum["grid_major_seconds"]
    for step, color, thickness in ((minor, MINOR, 1.6), (major, MAJOR, 2.6)):
        if step / period * width < 4:      # too dense to be legible
            continue
        painter.setPen(QPen(color, thickness))
        painter.drawLines([QLineF(x, 0, x, height) for x in np.arange(0, period, step) / period * width])
    axial = drum["grid_axial_mm"]
    for i, y in enumerate(np.arange(0, geometry.width_mm + 1e-6, axial) * px_per_mm):
        painter.setPen(QPen(MAJOR if i % 5 == 0 else MINOR, 2.2 if i % 5 == 0 else 1.6))
        painter.drawLine(QLineF(0, y, width, y))

    font = QFont()
    font.setPixelSize(max(9, int(3.2 * px_per_mm)))
    painter.setFont(font)
    painter.setPen(INK)

    def label(x_px, y_px, text, turn=90):
        painter.save()
        if geometry.direction < 0:
            # u runs downward on the drum, so glyphs are mirrored in the image to
            # read correctly on the cylinder; they keep the same box on the paper.
            box = QTransform().rotate(turn).mapRect(QFontMetricsF(painter.font()).boundingRect(text))
            painter.translate(QPointF(x_px + box.left() + box.right(), y_px))
            painter.scale(-1, 1)
        else:
            painter.translate(QPointF(x_px, y_px))
        painter.rotate(turn)        # 90: reads left-to-right along the drum axis
        painter.drawText(QPointF(0, 0), text)
        painter.restore()

    start = geometry.sheet_start(sheet)
    every = max(1, int(np.ceil(5.0 / geometry.advance_mm)))
    for row in range(0, geometry.rows, every):
        t = start + row * period
        # row times run around the drum so neighbouring rows cannot overlap
        label(4, (MARGIN_MM + row * geometry.advance_mm) * px_per_mm - 2, f"{to_datetime(t):%H:%M:%S}", 0)
    # seconds into each revolution, repeated across the margin
    label_step = major
    while label_step / period * width < 8 * px_per_mm:
        label_step *= 2
    for s in np.arange(label_step, period - label_step * 0.4, label_step):
        text = f"+{s:g}s" if s < 120 else f"+{int(s) // 60}:{int(s) % 60:02d}"
        label(s / period * width + 3, 2, text)
    title = f"SeisStation · {to_datetime(start):%Y-%m-%d} UTC · {drum['rpm']:g} rpm · {period:g} s/rev"
    label(width * 0.5 + 6, height * 0.5 - 110 * px_per_mm if height > 240 * px_per_mm else 4, title)
    if simulated:
        font.setPixelSize(int(14 * px_per_mm))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(200, 120, 0, 150))
        for fraction in (0.02, 0.27, 0.52, 0.77):
            label(width * fraction, height * 0.2, "SIMULATION – NOT REAL DATA")
