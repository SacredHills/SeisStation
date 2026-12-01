"""3D drum (Qt Quick 3D) and the 2D painter fallback.

Both renderers display :class:`DrumController` state and never alter data.
"""
from __future__ import annotations

import logging
import math
import os

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget


log = logging.getLogger(__name__)
VIEWS = {"perspective": (-22.0, -24.0, 620.0, 0.0), "front": (0.0, 0.0, 560.0, 0.0),
         "side": (-8.0, -72.0, 620.0, 0.0), "closeup": (-8.0, -10.0, 230.0, None)}  # pitch, yaw, distance, target x


def project_paper(around: np.ndarray, u_now: float, direction: int, cy: float, radius_px: float,
                  first: int, last: int, width_px: int) -> np.ndarray:
    """Front projection of the paper onto screen rows ``first``..``last``.

    Each screen pixel keeps the darkest paper pixel it covers, so one-pixel grid
    and trace lines survive where the cylinder turns away from the viewer.
    """
    edges = np.arange(first, last + 1, dtype=float)
    angle = np.arcsin(np.clip((cy - edges) / radius_px, -1.0, 1.0))
    position = (u_now + direction * angle / (2 * math.pi)) * len(around)
    flipped = position[-1] < position[0]
    if flipped:
        position = position[::-1]
    base = int(math.floor(position[0]))
    stop = int(math.ceil(position[-1])) + 1
    band = around.take(np.arange(base, stop), axis=0, mode="wrap")
    starts = np.floor(position[:-1]).astype(np.intp) - base
    # reduceat ends the final group at the end of the band; trim it to its own edge
    band = band[:max(int(math.ceil(position[-1])) - base, int(starts[-1]) + 1)]
    out = np.minimum.reduceat(band, starts, axis=0)
    if flipped:
        out = out[::-1]
    if out.shape[1] > width_px:
        columns = np.arange(width_px) * out.shape[1] // width_px
        out = np.minimum.reduceat(out, columns, axis=1)
    return np.ascontiguousarray(out)


class Fallback2DRenderer(QWidget):
    """Front projection of the cylinder drawn with QPainter."""
    is_3d = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 260)
        self._state = None
        self._controller = None
        self._around: np.ndarray | None = None      # paper as [around the drum, along the axis]
        self._key = None
        self.view = "perspective"
        self.follow = False
        self.fill = False
        self._closeup_centre: float | None = None
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag: QPointF | None = None
        self.rotated = False                    # turned a quarter turn: the trace runs left to right

    def set_view(self, view: str) -> None:
        self.view = view
        self.reset_camera()

    def reset_camera(self) -> None:
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self._closeup_centre = None
        self.update()

    def set_follow(self, follow: bool) -> None:
        self.follow = follow
        self.update()

    def set_rotated(self, rotated: bool) -> None:
        if rotated != self.rotated:
            self.rotated = rotated
            self.reset_camera()

    def _turn(self) -> float:
        """Degrees the picture is turned clockwise (QPainter's sense); later trace then lies to the right."""
        if not self.rotated or self._controller is None:
            return 0.0
        return -90.0 if self._controller.geometry.direction < 0 else 90.0

    def set_fill(self, fill: bool) -> None:
        """Use smaller margins, for a small panel."""
        self.fill = fill
        self.update()

    def center_needle(self) -> None:
        self.pan = QPointF(0, 0)
        self.set_follow(True)

    def mousePressEvent(self, event):
        self._drag = event.position()

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            moved = QTransform().rotate(-self._turn()).map(event.position() - self._drag)
            self.pan += moved
            self._drag = event.position()
            self.update()

    def mouseReleaseEvent(self, _event):
        self._drag = None

    def wheelEvent(self, event):
        self.zoom = max(0.3, min(12.0, self.zoom * 1.0012 ** event.angleDelta().y()))
        self.update()

    def show_state(self, controller, state) -> None:
        self._controller, self._state = controller, state
        key = (id(controller.surface), state.texture_revision)
        if key != self._key:
            self._key = key
            # image rows become "around the drum" (top = later), columns = along the axis
            image = controller.surface.image
            pixels = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4)
            self._around = pixels.transpose(1, 0, 2).copy()
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0b0e14"))
        state, controller = self._state, self._controller
        if not state or self._around is None:
            painter.setPen(QColor("#8b93a7"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Mechanical drum")
            return
        geometry = controller.geometry
        view_width, view_height = self.width(), self.height()
        turn = self._turn()
        if turn:
            # draw as usual into an upright frame, then turn the frame
            view_width, view_height = view_height, view_width
            painter.translate(self.width() / 2, self.height() / 2)
            painter.rotate(turn)
            painter.translate(-view_width / 2, -view_height / 2)
        zoom = (2.6 if self.view == "closeup" else 1.0) * self.zoom
        radius = geometry.radius_mm
        margin = 48 if self.fill else 70
        scale = min((view_width - 90) / geometry.width_mm, (view_height - margin) / (2 * radius)) * zoom
        rest = state.pose.axial_mm - state.pose.deflection_mm
        if self.view == "closeup" and self._closeup_centre is None:
            self._closeup_centre = rest             # point at the needle once
        if self.follow:
            centre_axial = rest
        elif self.view == "closeup":
            centre_axial = self._closeup_centre
        else:
            centre_axial = geometry.width_mm / 2
        cx, cy = view_width / 2 + self.pan.x(), view_height / 2 + self.pan.y() - (8 if self.fill else 0)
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
        top, bottom = int(cy - radius_px), int(cy + radius_px)
        first, last = max(top, 0), min(bottom, view_height)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if last > first:
            u_now = (state.time / geometry.period) % 1.0
            paper = project_paper(self._around, u_now, geometry.direction, cy, radius_px, first, last,
                                  max(1, int(width)))
            strip = QImage(paper.data, paper.shape[1], paper.shape[0], paper.shape[1] * 4,
                           QImage.Format.Format_RGBA8888)
            painter.drawImage(QRectF(left, first, width, last - first), strip)
        # only a light rim, so lines stay readable up to the edges of the drum
        shade = QLinearGradient(0, top, 0, bottom)
        for stop, alpha in ((0, 45), (0.12, 0), (0.88, 0), (1, 55)):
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
    if os.environ.get("SEISSTATION_NO_3D"):
        raise RuntimeError("3D disabled by SEISSTATION_NO_3D")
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
