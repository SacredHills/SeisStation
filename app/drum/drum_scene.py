"""Qt Quick 3D implementation of the drum renderer."""
from __future__ import annotations

import math

from PySide6.QtCore import QByteArray, QSize, QUrl
from PySide6.QtGui import QImage, QVector3D
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtQuick3D import QQuick3DGeometry, QQuick3DTextureData
from PySide6.QtQuickWidgets import QQuickWidget

from app.drum.drum_geometry import cylinder_mesh
from app.drum.drum_renderer import VIEWS
from app.utilities.platform_utils import asset_path

STRIDE = 8 * 4


class CylinderGeometry(QQuick3DGeometry):
    def rebuild(self, radius: float, width: float, direction: int) -> None:
        vertices, indices = cylinder_mesh(radius, width, direction=direction)
        attribute = QQuick3DGeometry.Attribute
        self.clear()
        self.setStride(STRIDE)
        self.setVertexData(QByteArray(vertices.tobytes()))
        self.setIndexData(QByteArray(indices.tobytes()))
        self.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Triangles)
        self.addAttribute(attribute.Semantic.PositionSemantic, 0, attribute.ComponentType.F32Type)
        self.addAttribute(attribute.Semantic.NormalSemantic, 12, attribute.ComponentType.F32Type)
        self.addAttribute(attribute.Semantic.TexCoordSemantic, 24, attribute.ComponentType.F32Type)
        self.addAttribute(attribute.Semantic.IndexSemantic, 0, attribute.ComponentType.U32Type)
        self.setBounds(QVector3D(-width / 2, -radius, -radius), QVector3D(width / 2, radius, radius))
        self.update()


class PaperTexture(QQuick3DTextureData):
    def upload(self, image: QImage) -> None:
        self.setSize(QSize(image.width(), image.height()))
        self.setFormat(QQuick3DTextureData.Format.RGBA8)
        self.setHasTransparency(False)
        self.setTextureData(QByteArray(bytes(image.constBits())))
        self.update()


class Drum3DRenderer(QQuickWidget):
    is_3d = True

    def __init__(self, parent=None):
        api = QQuickWindow.graphicsApi()
        if api == QSGRendererInterface.GraphicsApi.Software:
            raise RuntimeError("only a software 2D scene graph is available")
        super().__init__(parent)
        self.setMinimumSize(360, 260)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.geometry_item = CylinderGeometry()
        self.texture_item = PaperTexture()
        self.setSource(QUrl.fromLocalFile(str(asset_path("themes", "drum.qml"))))
        if self.status() != QQuickWidget.Status.Ready:
            raise RuntimeError("; ".join(e.toString() for e in self.errors()) or "QML scene failed to load")
        self.root = self.rootObject()
        self.root.setProperty("drumGeometry", self.geometry_item)
        self.root.setProperty("paperData", self.texture_item)
        self._key = None
        self._shape = None
        self._needle = None
        self.follow = False
        self.fill = False
        self._fitted = 0.0                      # camera distance chosen to fill the panel
        self.rotated = False                    # turned a quarter turn: the trace runs left to right
        self.view = "perspective"
        self.set_view(self.view)

    def set_view(self, view: str) -> None:
        self.view = view
        pitch, yaw, distance, _ = VIEWS[view]
        for name, value in (("pitch", pitch), ("yaw", yaw), ("distance", distance),
                            ("panOffset", QVector3D(0, 0, 0))):
            self.root.setProperty(name, value)
        self._fit()
        self._aim_closeup = view == "closeup"     # point at the needle once
        self._aim()

    def set_fill(self, fill: bool) -> None:
        """Move the camera in so the drum fills a small, wide panel."""
        self.fill = fill
        self.set_view(self.view)

    def set_rotated(self, rotated: bool) -> None:
        if rotated != self.rotated:
            self.rotated = rotated
            self._roll()
            self.set_view(self.view)

    def _roll(self) -> None:
        """Turn the picture so that, when rotated, later trace lies to the right."""
        direction = self._shape[2] if self._shape else -1
        # the camera turns one way and the picture the other: front moving up needs it anticlockwise
        roll = -90.0 if direction < 0 else 90.0
        self.root.setProperty("roll", roll if self.rotated else 0.0)

    def _fit(self, keep_zoom: bool = False) -> None:
        if not (self.fill or self.rotated) or self.height() < 1:
            return
        radius, width = self._shape[:2] if self._shape else (95.5, 300.0)
        # visible height needed at the front of the paper (camera field of view is 40 degrees, vertical)
        aspect = self.height() / max(self.width(), 1)
        if self.rotated:                        # the axle stands upright
            needed = max(width + 120, (2 * radius + 150) * aspect)
        else:
            needed = max(2 * radius * 1.2, (width + 100) * aspect)
        distance = needed / (2 * math.tan(math.radians(20))) + radius
        distance *= VIEWS[self.view][2] / VIEWS["front"][2]
        zoom = self.root.property("distance") / self._fitted if keep_zoom and self._fitted else 1.0
        self._fitted = distance
        self.root.setProperty("distance", distance * zoom)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fill or self.rotated:
            self._fit(keep_zoom=True)

    def reset_camera(self) -> None:
        self.set_view(self.view)

    def set_follow(self, follow: bool) -> None:
        self.follow = follow
        self._aim()

    def center_needle(self) -> None:
        self.root.setProperty("panOffset", QVector3D(0, 0, 0))
        self.set_follow(True)

    def _aim(self) -> None:
        """Point the camera orbit at the needle, the carriage (close-up) or the drum."""
        target = (0.0, -8.0, 0.0)
        if self._needle:
            carriage, radius = self._needle
            if self.follow:
                target = (carriage, 0.0, radius)
            elif self.view == "closeup":
                target = (carriage, -8.0, 0.0)
                self._aim_closeup = False
        for name, value in zip(("targetX", "targetY", "targetZ"), target):
            self.root.setProperty(name, value)

    def show_state(self, controller, state) -> None:
        geometry = controller.geometry
        shape = (geometry.radius_mm, geometry.width_mm, geometry.direction)
        if shape != self._shape:
            self._shape = shape
            self.geometry_item.rebuild(*shape)
            self.root.setProperty("drumRadius", shape[0])
            self.root.setProperty("drumWidth", shape[1])
            self._roll()
            self._fit(keep_zoom=True)
        key = (id(controller.surface), state.texture_revision)
        if key != self._key:
            self._key = key
            self.texture_item.upload(controller.surface.image)
        self.root.setProperty("drumAngle", state.angle)
        axial = state.pose.axial_mm - geometry.width_mm / 2
        carriage = axial - state.pose.deflection_mm
        self.root.setProperty("needleX", axial)
        self.root.setProperty("carriageX", carriage)
        self.root.setProperty("writing", state.pose.writing)
        # follow the resting position, so the view does not shake with the trace
        self._needle = (carriage, geometry.radius_mm)
        if self.follow or self._aim_closeup:
            self._aim()
