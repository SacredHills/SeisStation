"""3D drum (Qt Quick 3D) and the 2D painter fallback.

Both renderers display :class:`DrumController` state and never alter data.
"""
from __future__ import annotations

import logging
import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget


log = logging.getLogger(__name__)
VIEWS = {"perspective": (-22.0, -24.0, 620.0, 0.0), "front": (0.0, 0.0, 560.0, 0.0),
         "side": (-8.0, -72.0, 620.0, 0.0), "closeup": (-8.0, -10.0, 230.0, None)}  # pitch, yaw, distance, target x


class Fallback2DRenderer(QWidget):
    """Front projection of the cylinder drawn with QPainter."""
    is_3d = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 260)
        self._state = None
        self._controller = None
        self._turned: QImage | None = None
        self._key = None
        self.view = "perspective"

    def set_view(self, view: str) -> None:
        self.view = view
        self.update()

    def reset_camera(self) -> None:
        self.update()

    def show_state(self, controller, state) -> None:
        self._controller, self._state = controller, state
        key = (id(controller.surface), state.texture_revision)
        if key != self._key:
            self._key = key
            # image rows become "around the drum" (top = later), columns = along the axis
            self._turned = controller.surface.image.transformed(QTransform().rotate(-90))
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0b0e14"))
        state, controller = self._state, self._controller
        if not state or self._turned is None:
            painter.setPen(QColor("#8b93a7"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Mechanical drum")
            return
        geometry = controller.geometry
        zoom = 2.6 if self.view == "closeup" else 1.0
        radius = geometry.radius_mm
        scale = min((self.width() - 90) / geometry.width_mm, (self.height() - 70) / (2 * radius)) * zoom
        centre_axial = state.pose.axial_mm if self.view == "closeup" else geometry.width_mm / 2
        cx, cy = self.width() / 2, self.height() / 2
        left = cx - centre_axial * scale
        width = geometry.width_mm * scale
        radius_px = radius * scale
        # supports and axle
        painter.setPen(Qt.PenStyle.NoPen)
        metal = QLinearGradient(0, cy - 12, 0, cy + 12)
        metal.setColorAt(0, QColor("#c9ced8"))
        metal.setColorAt(1, QColor("#4a5160"))
        painter.setBrush(metal)
        painter.drawRect(QRectF(left - 30, cy - 6, width + 60, 12))
        for x in (left - 36, left + width + 18):
            painter.drawRoundedRect(QRectF(x, cy - 18, 18, radius_px + 38), 4, 4)
        # paper wrapped on the cylinder, strip by strip
        image = self._turned
        rows = image.height()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        u_now = (state.time / geometry.period) % 1.0
        top, bottom = int(cy - radius_px), int(cy + radius_px)
        step = 2
        for y in range(max(top, 0), min(bottom, self.height()), step):
            a0 = math.asin(max(-1.0, min(1.0, (cy - y) / radius_px)))
            a1 = math.asin(max(-1.0, min(1.0, (cy - y - step) / radius_px)))
            u_low = (u_now + a1 / (2 * math.pi)) % 1.0
            span = max(1.0, (a0 - a1) / (2 * math.pi) * rows)
            # turned image: row 0 holds u = 1
            source_y = (1.0 - u_low) * rows - span
            painter.drawImage(QRectF(left, y, width, step + 0.6), image,
                              QRectF(0, source_y % rows, image.width(), min(span, rows - source_y % rows)))
        shade = QLinearGradient(0, top, 0, bottom)
        for stop, alpha in ((0, 210), (0.18, 70), (0.42, 0), (0.6, 20), (1, 220)):
            shade.setColorAt(stop, QColor(10, 8, 5, alpha))
        painter.fillRect(QRectF(left, top, width, bottom - top), shade)
        # stylus carriage, arm and needle
        tip = QPointF(left + state.pose.axial_mm * scale, cy)
        rail_y = bottom + 20
        painter.setPen(QPen(QColor("#79808f"), 6))
        painter.drawLine(QPointF(left - 30, rail_y), QPointF(left + width + 30, rail_y))
        base_x = left + (state.pose.axial_mm - state.pose.deflection_mm) * scale
        painter.setPen(QPen(QColor("#b8860b"), 5))
        painter.drawLine(QPointF(base_x, rail_y), QPointF(tip.x(), cy + 16))
        painter.setBrush(QColor("#d7dbe3"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(QPolygonF([tip, QPointF(tip.x() - 5, cy + 18), QPointF(tip.x() + 5, cy + 18)]))
        painter.setBrush(QColor("#c0262d" if state.pose.writing else "#6b7280"))
        painter.drawEllipse(tip, 2.5, 2.5)
        painter.setBrush(QColor("#2b313d"))
        painter.drawRoundedRect(QRectF(base_x - 14, rail_y - 11, 28, 22), 4, 4)


def create_3d_renderer(parent=None):
    """Returns a 3D renderer widget, or raises RuntimeError with the reason."""
    if os.environ.get("SEISMOGRAPH_NO_3D"):
        raise RuntimeError("3D disabled by SEISMOGRAPH_NO_3D")
    try:
        from app.drum.drum_scene import Drum3DRenderer
        return Drum3DRenderer(parent)
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Qt Quick 3D unavailable: {exc}") from exc


def create_renderer(preference: str = "auto", parent=None) -> tuple[QWidget, str]:
    """(widget, notice). The notice explains why a fallback is in use."""
    if preference != "2d":
        try:
            return create_3d_renderer(parent), ""
        except RuntimeError as exc:
            log.warning("Using the 2D drum renderer: %s", exc)
            return Fallback2DRenderer(parent), f"3D rendering unavailable ({exc}); showing the 2D drum."
    return Fallback2DRenderer(parent), ""
