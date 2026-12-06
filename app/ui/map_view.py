"""Earthquake maps: MapLibre GL JS in Qt WebEngine, with a painter fallback."""
from __future__ import annotations

import json
import logging
import math
import os
import time

import shiboken6
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
    QShortcut,
)
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QLabel, QSplitter, QStackedLayout, QTabBar,
                               QVBoxLayout, QWidget)

from app import REPO_URL, USER_AGENT
from app.app_config import SCHEMA
from app.integrations import map_data
from app.integrations.map_provider import (FAULTS_ATTRIBUTION, basemap_path, detail_path, faults_path,
                                           provider_config)
from app.network.associator import wave_radius_km
from app.network.monitor import ESTIMATE_LIFETIME
from app.ui.event_details import UsgsEventDialog
from app.ui.latest_quake import newest_quake
from app.ui.station_view import StationDialog
from app.ui.widgets import FlowLayout, SettingEditor, SortItem, Table, button, row
from app.utilities.platform_utils import asset_path, data_dir
from app.utilities.time_utils import iso
from app.utilities.unit_conversion import haversine_km

log = logging.getLogger(__name__)


def web_engine_blocked() -> str:
    """Chromium aborts the whole process in this situation, so do not even try."""
    if (hasattr(os, "geteuid") and os.geteuid() == 0
            and not os.environ.get("QTWEBENGINE_DISABLE_SANDBOX")
            and "--no-sandbox" not in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")):
        return "the web engine's sandbox cannot run as the root user"
    return ""


FAULT_COLOR = "#d16fb5"
NEWEST_COLOR = "#fde047"          # the blinking ring around the newest earthquake


def outline_path(geometry: dict) -> QPainterPath:
    """A GeoJSON line or polygon geometry as a painter path (x = lon, y = -lat)."""
    kind, shapes = geometry["type"], geometry["coordinates"]
    polygon = kind in ("Polygon", "MultiPolygon")
    if kind == "MultiPolygon":
        shapes = [ring for part in shapes for ring in part]
    elif kind == "LineString":
        shapes = [shapes]
    path = QPainterPath()
    for ring in shapes:
        path.moveTo(ring[0][0], -ring[0][1])
        for lon, lat in ring[1:]:
            path.lineTo(lon, -lat)
        if polygon:
            path.closeSubpath()
    return path


def _triangle(centre: QPointF, size: float) -> QPolygonF:
    """Station marker."""
    return QPolygonF([centre + QPointF(0, -size), centre + QPointF(size, size * 0.75),
                      centre + QPointF(-size, size * 0.75)])


class BasicMap(QWidget):
    """Equirectangular map drawn with QPainter (used when WebGL is unavailable)."""
    selected = Signal(str)
    interacted = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(240, 180)
        self.centre = [0.0, 15.0]
        self.scale = 2.0                       # pixels per degree
        self.events, self.station, self.circle, self.selected_id = [], None, [], ""
        self.stations, self.waves = [], []
        self.blink_on = False                  # whether the newest earthquake is lit
        self._cache = QPixmap()
        self._background_key = None
        self.show_faults = False
        self._faults: list | None = None       # (path, bounds), loaded when first shown
        self._drag = None
        self._paths: list[QPainterPath] = []
        self.attribution = "Made with Natural Earth (basic map)"
        try:
            geo = json.loads(basemap_path().read_text(encoding="utf-8"))
            self._paths = [outline_path(feature["geometry"]) for feature in geo["features"]]
        except (OSError, ValueError, KeyError) as exc:
            log.error("Offline basemap unavailable: %s", exc)
            self.attribution = "Offline basemap unavailable"
        # layer name -> [(path, bounds, source zoom)]
        self._detail: dict[str, list] = {}
        self._labels: list = []
        try:
            detail = json.loads(detail_path().read_text(encoding="utf-8"))
            for name in ("lakes", "rivers", "counties", "states"):
                paths = [(outline_path(f["geometry"]), f["properties"]["z"]) for f in detail[name]["features"]]
                self._detail[name] = [(path, path.boundingRect(), z) for path, z in paths]
            self._labels = detail["labels"]
        except (OSError, ValueError, KeyError) as exc:
            log.error("Detailed map data unavailable: %s", exc)

    @property
    def zoom_level(self) -> float:
        """The equivalent web map zoom level."""
        return math.log2(max(self.scale, 0.01) * 360 / 512)

    def _layers(self, zoom: float):
        """(name, pen, brush, filter) for the detail layers worth drawing at this zoom."""
        if zoom >= 2.5:
            yield "lakes", QPen(QColor("#2d4a73"), 0), QColor("#0b1220"), lambda z: z <= zoom + 1.5
        if zoom >= 3.5:
            yield "rivers", QPen(QColor("#2d4a73"), 0), None, lambda z: z <= zoom + 1.5
        if zoom >= 6.0:
            yield "counties", QPen(QColor("#313d52"), 0, Qt.PenStyle.DotLine), None, lambda z: True
        if zoom >= 1.5:
            major = 3.0 if zoom < 4.5 else 99.0
            yield "states", QPen(QColor("#6b7c99"), 0), None, lambda z: z <= major

    def _draw_labels(self, painter, zoom: float) -> None:
        styles = {"country": (10, True, "#c3ccdd"), "state": (9, False, "#9fadc6"),
                  "city": (8, False, "#e5e9f0"), "county": (7, False, "#7f8ca6")}
        fonts = {}
        for kind, (size, bold, _) in styles.items():
            font = QFont(self.font())
            font.setPointSize(size)
            font.setBold(bold)
            fonts[kind] = (font, QFontMetricsF(font))

        def project(lon, lat):
            point = self.project(lon, lat)
            return point.x(), point.y()

        def measure(text, kind):
            metrics = fonts[kind][1]
            return metrics.horizontalAdvance(text), metrics.height()

        for x, y, text, kind in map_data.visible_labels(self._labels, zoom, project, self.width(),
                                                        self.height(), measure):
            w, h = measure(text, kind)
            left = x + 5 if kind == "city" else x - w / 2
            if kind == "city":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#e5e9f0"))
                painter.drawEllipse(QPointF(x, y), 2, 2)
            painter.setFont(fonts[kind][0])
            rect = QRectF(left, y - h / 2, w + 1, h)
            painter.setPen(QColor(5, 8, 15, 200))
            painter.drawText(rect.translated(1, 1), Qt.AlignmentFlag.AlignCenter, text)
            painter.setPen(QColor(styles[kind][2]))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def set_faults(self, on: bool) -> None:
        if on and self._faults is None:
            try:
                data = json.loads(faults_path().read_text(encoding="utf-8"))
                paths = [outline_path(feature["geometry"]) for feature in data["features"]]
                self._faults = [(path, path.boundingRect()) for path in paths]
            except (OSError, ValueError, KeyError) as exc:
                log.error("Fault line data unavailable: %s", exc)
                self._faults = []
        if on != self.show_faults:
            self.show_faults = on
            self.update()

    def set_data(self, events: dict, station: dict, circle: dict, selected: str) -> None:
        self.events = events["features"]
        self.station = station["features"][0]["geometry"]["coordinates"] if station["features"] else None
        self.circle = circle["features"][0]["geometry"]["coordinates"] if circle["features"] else []
        self.selected_id = selected
        self.update()

    def set_stations(self, stations: dict) -> None:
        self.stations = stations["features"]
        self.update()

    def set_waves(self, waves: dict) -> None:
        self.waves = waves["features"]
        self.update()

    def fit(self, west, south, east, north) -> None:
        self.centre = [(west + east) / 2, (south + north) / 2]
        self.scale = max(0.5, min(self.width() / max(east - west, 0.5), self.height() / max(north - south, 0.5)))
        self.update()

    def project(self, lon, lat) -> QPointF:
        dx = (lon - self.centre[0] + 180) % 360 - 180
        return QPointF(self.width() / 2 + dx * self.scale,
                       self.height() / 2 - (lat - self.centre[1]) * self.scale)

    def _background(self) -> QPixmap:
        """Land, outlines, faults and names, redrawn only when the view of them changes.

        Moving wave circles repaint many times a second, too often to redraw all of this.
        """
        ratio = self.devicePixelRatioF()
        key = (self.width(), self.height(), ratio, tuple(self.centre), self.scale,
               self.show_faults, tuple(map(tuple, self.circle)))
        if key != self._background_key:
            self._background_key = key
            self._cache = QPixmap(max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio)))
            self._cache.setDevicePixelRatio(ratio)
            painter = QPainter(self._cache)
            painter.setFont(self.font())
            self._draw_background(painter)
            painter.end()
        return self._cache

    def _draw_background(self, painter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0b1220"))
        pen = QPen(QColor("#46556f"), 0)
        zoom = self.zoom_level
        half_w, half_h = self.width() / 2 / self.scale, self.height() / 2 / self.scale
        for shift in (-360, 0, 360):
            visible = QRectF(self.centre[0] - shift - half_w, -self.centre[1] - half_h, 2 * half_w, 2 * half_h)
            painter.save()
            painter.translate(self.width() / 2, self.height() / 2)
            painter.scale(self.scale, self.scale)
            painter.translate(shift - self.centre[0], self.centre[1])
            painter.setPen(pen)
            painter.setBrush(QColor("#1d2636"))
            for path in self._paths:
                painter.drawPath(path)
            for name, layer_pen, brush, wanted in self._layers(zoom):
                painter.setPen(layer_pen)
                painter.setBrush(brush if brush else Qt.BrushStyle.NoBrush)
                for path, bounds, z in self._detail.get(name, ()):
                    if wanted(z) and bounds.intersects(visible):
                        painter.drawPath(path)
            if self.show_faults:
                painter.setPen(QPen(QColor(FAULT_COLOR), 0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for path, bounds in self._faults or ():
                    # a straight north-south or east-west line has an empty rectangle
                    if bounds.adjusted(-0.01, -0.01, 0.01, 0.01).intersects(visible):
                        painter.drawPath(path)
            painter.restore()
        self._draw_labels(painter, zoom)
        if self.circle:
            painter.setPen(QPen(QColor("#7c6cf2"), 1.5, Qt.PenStyle.DashLine))
            painter.drawPolyline([self.project(*c) for c in self.circle])

    def paintEvent(self, _):
        background = self._background()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawPixmap(0, 0, background)
        self._draw_waves(painter)
        for feature in self.stations:
            point = self.project(*feature["geometry"]["coordinates"])
            painter.setPen(QPen(QColor("#0b1220"), 1))
            painter.setBrush(QColor(feature["properties"]["color"]))
            size = 9 if feature["properties"]["state"] == "triggered" else 6
            painter.drawPolygon(_triangle(point, size))
        for feature in self.events:
            p = feature["properties"]
            point = self.project(*feature["geometry"]["coordinates"])
            color = QColor(p["color"])
            color.setAlpha(190)
            painter.setBrush(color)
            painter.setPen(QPen(QColor("white"), 3 if p["id"] == self.selected_id else 0.8))
            painter.drawEllipse(point, p["radius"], p["radius"])
        if self.blink_on:
            for feature in self.events:
                if feature["properties"].get("newest"):
                    painter.setBrush(QColor(253, 224, 71, 110))
                    painter.setPen(QPen(QColor(NEWEST_COLOR), 3))
                    radius = feature["properties"]["radius"] + 7
                    painter.drawEllipse(self.project(*feature["geometry"]["coordinates"]), radius, radius)
        if self.station:
            painter.setBrush(QColor("#2f6fed"))
            painter.setPen(QPen(QColor("white"), 3))
            painter.drawPolygon(_triangle(self.project(*self.station), 9))
        painter.setPen(QColor("#9aa4b8"))
        credit = self.attribution + (f" · {FAULTS_ATTRIBUTION}" if self.show_faults and self._faults else "")
        painter.drawText(QRectF(8, 0, self.width() - 16, self.height() - 6),
                         Qt.AlignmentFlag.AlignBottom | Qt.TextFlag.TextWordWrap, credit)

    def set_blink(self, on: bool) -> None:
        if on != self.blink_on:
            self.blink_on = on
            self.update()

    def _draw_waves(self, painter) -> None:
        for feature in self.waves:
            p, shape = feature["properties"], feature["geometry"]
            if shape["type"] == "Point":
                centre = self.project(*shape["coordinates"])
                painter.setPen(QPen(QColor(p["color"]), 3))
                painter.drawLine(centre + QPointF(-7, -7), centre + QPointF(7, 7))
                painter.drawLine(centre + QPointF(-7, 7), centre + QPointF(7, -7))
                continue
            style = Qt.PenStyle.DashLine if p["source"] == "estimate" else Qt.PenStyle.SolidLine
            painter.setPen(QPen(QColor(p["color"]), 2.5, style))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            # one path, so the dash pattern runs along the circle instead of restarting every segment
            path, previous = QPainterPath(), None
            for point in (self.project(*c) for c in shape["coordinates"]):
                if previous is None or abs(previous.x() - point.x()) >= self.scale * 180:    # map seam
                    path.moveTo(point)
                else:
                    path.lineTo(point)
                previous = point
            painter.drawPath(path)

    def _hit(self, position):
        for feature in reversed(self.stations):
            point = self.project(*feature["geometry"]["coordinates"])
            if (point - position).manhattanLength() <= 12:
                return feature["properties"]
        for feature in reversed(self.events):
            point = self.project(*feature["geometry"]["coordinates"])
            if (point - position).manhattanLength() <= feature["properties"]["radius"] + 4:
                return feature["properties"]
        return None

    def mousePressEvent(self, event):
        self._drag = (event.position(), list(self.centre), False)

    def mouseMoveEvent(self, event):
        if self._drag and event.buttons():
            start, centre, _ = self._drag
            delta = event.position() - start
            if delta.manhattanLength() > 4:
                self._drag = (start, centre, True)
                self.centre = [centre[0] - delta.x() / self.scale,
                               max(-85, min(85, centre[1] + delta.y() / self.scale))]
                self.interacted.emit()
                self.update()
        else:
            hit = self._hit(event.position())
            self.setToolTip(hit["summary"] if hit else "")

    def mouseReleaseEvent(self, event):
        if self._drag and not self._drag[2]:
            hit = self._hit(event.position())
            if hit:
                self.selected.emit(hit["id"])
        self._drag = None

    def wheelEvent(self, event):
        self.scale = max(0.5, min(2000, self.scale * 1.0015 ** event.angleDelta().y()))
        self.interacted.emit()
        self.update()


class WebMap(QWidget):
    """MapLibre inside Qt WebEngine. Communicates through the page title."""
    selected = Signal(str)
    interacted = Signal()
    ready = Signal()
    failed = Signal(str)

    def __init__(self, map_settings: dict, parent=None):
        super().__init__(parent)
        from PySide6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile, QWebEngineSettings,
                                             QWebEngineUrlRequestInterceptor)
        from PySide6.QtWebEngineWidgets import QWebEngineView

        class Referer(QWebEngineUrlRequestInterceptor):
            def interceptRequest(self, info):   # tile providers require an identifiable client
                if info.requestUrl().scheme() == "https":
                    info.setHttpHeader(b"Referer", REPO_URL.encode())

        class Page(QWebEnginePage):
            def javaScriptConsoleMessage(self, level, message, line, source):
                log.debug("map: %s (%s:%s)", message, source, line)

            def acceptNavigationRequest(self, url, kind, main):
                return url.scheme() == "file"      # the map page never navigates away

        self.config = provider_config(map_settings)
        self.profile = QWebEngineProfile("seisstation", self)
        self.profile.setHttpUserAgent(USER_AGENT)
        self.profile.setCachePath(str(data_dir() / "map_cache"))
        self.profile.setPersistentStoragePath(str(data_dir() / "map_storage"))
        self.profile.setHttpCacheMaximumSize(map_settings["tile_cache_mb"] * 1024 * 1024)
        self._interceptor = Referer(self)
        self.profile.setUrlRequestInterceptor(self._interceptor)
        self.view = QWebEngineView(self)
        self.page = Page(self.profile, self.view)
        self.view.setPage(self.page)
        settings = self.page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        self.is_ready = False
        self.show_faults = False
        self._faults_sent = False
        self._pending: dict = {}
        self.page.titleChanged.connect(self._message)
        self.page.renderProcessTerminated.connect(lambda *_: self.failed.emit("map renderer stopped"))
        self.view.loadFinished.connect(lambda ok: None if ok else self.failed.emit("map page failed to load"))
        self._watchdog = QTimer(self, singleShot=True, interval=20000,
                                timeout=lambda: self.is_ready or self.failed.emit("MapLibre did not start (WebGL?)"))
        self._watchdog.start()
        self.view.load(QUrl.fromLocalFile(str(asset_path("themes", "map.html"))))

    def dispose(self) -> None:
        """Release the page before the profile it belongs to."""
        if self.page is not None:
            self._watchdog.stop()
            page, self.page = self.page, None
            shiboken6.delete(self.view)
            if shiboken6.isValid(page):
                shiboken6.delete(page)

    def _run(self, script: str) -> None:
        if self.page is not None:
            self.page.runJavaScript(script)

    def _message(self, title: str) -> None:
        kind, _, rest = title.partition("|")
        value = rest.partition("|")[2]
        if kind == "page":
            try:
                basemap = basemap_path().read_text(encoding="utf-8")
            except OSError as exc:
                self.failed.emit(f"basemap missing: {exc}")
                return
            try:
                detail = detail_path().read_text(encoding="utf-8")
            except OSError as exc:
                log.error("Detailed map data unavailable: %s", exc)
                detail = "null"
            self._run(f"init({json.dumps(self.config)}, {basemap}, {detail});")
        elif kind == "ready":
            self.is_ready = True
            for script in self._pending.values():
                self._run(script)
            self._pending.clear()
            self.ready.emit()
        elif kind == "select":
            self.selected.emit(value)
        elif kind == "interact":
            self.interacted.emit()
        elif kind == "error":
            self.failed.emit(value)

    def _queue(self, key: str, script: str) -> None:
        if self.is_ready:
            self._run(script)
        else:
            self._pending[key] = script

    def set_faults(self, on: bool) -> None:
        if on == self.show_faults:
            return
        data = "null"
        if on and not self._faults_sent:            # a few megabytes: sent once, when first wanted
            try:
                data = faults_path().read_text(encoding="utf-8")
                self._faults_sent = True
            except OSError as exc:
                log.error("Fault line data unavailable: %s", exc)
                return
        self.show_faults = on
        if data != "null":
            self._queue("faults-data", f"addFaults({data},{json.dumps(FAULT_COLOR)},"
                                       f"{json.dumps(FAULTS_ATTRIBUTION)});")
        self._queue("faults", f"showFaults({json.dumps(on)});")

    def set_data(self, events, station, circle, selected) -> None:
        self._queue("data", f"setData({json.dumps(events)},{json.dumps(station)},{json.dumps(circle)},"
                            f"{json.dumps(selected)});")

    def set_blink(self, on: bool) -> None:
        self._queue("blink", f"setBlink({json.dumps(on)});")

    def set_stations(self, stations: dict) -> None:
        self._queue("stations", f"setStations({json.dumps(stations)});")

    def set_waves(self, waves: dict) -> None:
        self._queue("waves", f"setWaves({json.dumps(waves)});")

    def fit(self, west, south, east, north) -> None:
        self._queue("fit", f"fit({west},{south},{east},{north});")


def magnitude_color(magnitude) -> str:
    """Earthquake list: green below 2.5, orange from 2.5 to 5, red above 5."""
    if magnitude is None:
        return "#9ca3af"
    return "#22c55e" if magnitude < 2.5 else "#f59e0b" if magnitude <= 5.0 else "#ef4444"


WAVE_FRAME_MS = 50                # how often the wave circles move (20 times a second)
NOTICE_SECONDS = 120              # how long "Possible earthquake" stays above the map
HOLD_SECONDS = 60                 # how long a following map stays on a possible earthquake
NEAR_KM = 1500.0                  # smaller events this close to the station get circles too
NO_LIMIT = -1                     # database searches return everything that matches
MANY_STATIONS = 200               # beyond this, station markers are redrawn less often
CIRCLE_MAGNITUDE = 2.5            # reports at least this big, or near the station, get wave circles


class MapView(QWidget):
    """Local and worldwide maps with filters and automatic zoom."""
    newest_changed = Signal()
    PERIODS = (("Last 24 hours", 86400), ("Last 7 days", 7 * 86400), ("Last 30 days", 30 * 86400),
               ("All cached", None))

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.settings = controller.settings
        self.zoom = map_data.AutoZoom()
        self.selected_event = None
        self.events: list = []
        self.newest = None                   # the latest earthquake this view and its filters show
        self.blink_on = False
        self._data_key = None
        self._held = None                      # the possible earthquake the view is staying on
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.tabs = QTabBar()
        self.tabs.addTab("Local")
        self.tabs.addTab("Worldwide")
        self.tabs.currentChanged.connect(self._view_changed)
        self.magnitude = QDoubleSpinBox()
        self.magnitude.setRange(-1, 10)
        self.magnitude.setSingleStep(0.5)
        self.magnitude.setValue(-1)
        self.magnitude.setSpecialValueText("any")
        self.max_depth = QDoubleSpinBox()
        self.max_depth.setRange(0, 800)
        self.max_depth.setSpecialValueText("any")
        self.period = QComboBox()
        for text, seconds in self.PERIODS:
            self.period.addItem(text, seconds)
        self.period.setCurrentIndex(1)
        self.region = QComboBox()
        for text, box in (("Whole world", None), ("Americas", (-60, 75, -170, -30)),
                          ("Europe / Africa", (-40, 75, -30, 60)), ("Asia", (-12, 75, 60, 180)),
                          ("Oceania / Pacific", (-60, 30, 110, -110))):
            self.region.addItem(text, box)
        for widget in (self.magnitude, self.max_depth):
            widget.valueChanged.connect(lambda _: self.refresh(True))
        for widget in (self.period, self.region):
            widget.currentIndexChanged.connect(lambda _: self.refresh(True))
        zoom_field = next(f for f in SCHEMA["map"][1] if f.key == "auto_zoom")
        self.zoom_editor = SettingEditor(self.settings, "map", zoom_field)
        layout.addWidget(self.tabs)
        self.live = self._network_toggle("Live stations", "enabled")
        self.waves = self._network_toggle("Wave circles", "show_waves")
        self.filters_toggle = button("", lambda on: self.settings.set("map", show_filters=on), checkable=True,
                                     tip="Show or hide the filter, zoom and station controls")
        self.faults = QCheckBox("Fault lines")
        self.faults.setToolTip("Mapped active faults and plate boundaries (GEM). Not every fault is included.")
        self.faults.setChecked(self.settings.get("map", "show_faults"))
        self.faults.toggled.connect(lambda on: self.settings.set("map", show_faults=on))
        self.station_markers = self._map_toggle(
            "Station markers", "show_stations",
            "Show other stations as triangles. Hiding them does not stop live streaming; yours stays visible.")
        self.radius_toggle = self._map_toggle("Radius circle", "show_radius",
                                              "The dashed circle around your station on the Local map.")
        self._stations_shown = None
        layout.addLayout(FlowLayout(self.filters_toggle, self.live, self.waves, self.faults,
                                    self.station_markers, self.radius_toggle))
        self.filters = QWidget()                     # hidden by default to leave room for the map
        controls = QVBoxLayout(self.filters)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.addLayout(row(QLabel("Min M"), self.magnitude, QLabel("Max depth km"), self.max_depth))
        controls.addLayout(row(self.period, self.region))
        controls.addLayout(row(QLabel("Auto zoom"), self.zoom_editor,
                               button("Re-centre", self.recentre, tip="Resume automatic zoom now")))
        controls.addLayout(row(button("Station settings…", self.open_settings)))
        layout.addWidget(self.filters)
        self._show_filters()
        self.network_status = QLabel()
        self.network_status.setWordWrap(True)
        layout.addWidget(self.network_status)
        self.open_settings_page = None
        self.add_to_panel = None            # set by the main window
        self.station_dialog = None
        self.animation = QTimer(self, interval=500, timeout=self.refresh_network)
        self.blinker = QTimer(self, interval=600, timeout=self.blink)
        self.mover = QTimer(self, interval=WAVE_FRAME_MS, timeout=self.move_waves)
        self.mover.setTimerType(Qt.TimerType.PreciseTimer)
        self._sources: list = []             # what the circles grow from, looked up twice a second
        self._waves_drawn = False
        self._station_tick, self._station_count = 0, -1
        self.stack = QStackedLayout()
        holder = QWidget()
        holder.setLayout(self.stack)
        recent_box = QWidget()
        recent_layout = QVBoxLayout(recent_box)
        recent_layout.setContentsMargins(0, 4, 0, 0)
        heading = QLabel("Recent earthquakes (click to show, double-click for details)")
        heading.setWordWrap(True)
        self.recent = Table(["Time (UTC)", "Mag", "Place", "Depth", "Distance"])
        self.recent.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        self.recent.cellClicked.connect(lambda r, _: self.clicked_event(self._row_id(r)))
        self.recent.cellDoubleClicked.connect(lambda r, _: self.select(self._row_id(r)))
        check = button("Check now", self.controller.usgs.refresh, tip="Ask USGS for new earthquakes now")
        self.clear_button = button("Unselect", self.clear_selection,
                                   tip="Remove the highlight and resume automatic zoom (Esc, or click it again)")
        self.clear_button.hide()
        escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.clear_selection)
        escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        top = row(heading, self.clear_button, check, stretch=False)
        top.setStretch(0, 1)
        recent_layout.addLayout(top)
        recent_layout.addWidget(self.recent, 1)
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.addWidget(holder)
        self.splitter.addWidget(recent_box)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setSizes([420, 240])
        self.splitter.setChildrenCollapsible(False)
        layout.addWidget(self.splitter, 1)
        self._recent_key = None
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("dim")
        legend = "  ".join(f'<span style="color:{c}">●</span> {t}' for _, c, t in map_data.DEPTH_COLORS)
        self.legend = QLabel(f"Depth: {legend}  <span style='color:{map_data.UNKNOWN_DEPTH}'>●</span> unknown")
        self.legend.setWordWrap(True)
        layout.addWidget(self.legend)
        layout.addWidget(self.status)
        self.map = None
        self.notice = ""
        QTimer.singleShot(0, self._create_map)

    def _map_toggle(self, text: str, key: str, tip: str) -> QCheckBox:
        box = QCheckBox(text)
        box.setToolTip(tip)
        box.setChecked(self.settings.get("map", key))

        def changed(on):
            self.settings.set("map", **{key: on})
            self.refresh(True)

        box.toggled.connect(changed)
        return box

    def _network_toggle(self, text: str, key: str) -> QCheckBox:
        box = QCheckBox(text)
        box.setChecked(self.settings.get("network", key))
        box.toggled.connect(lambda on: self.settings.set("network", **{key: on}))
        return box

    def _show_filters(self) -> None:
        on = self.settings.get("map", "show_filters")
        self.filters_toggle.setChecked(on)
        self.filters_toggle.setText("Map settings ▾" if on else "Map settings ▸")
        self.filters.setVisible(on)

    def open_settings(self) -> None:
        if self.open_settings_page:
            self.open_settings_page("network")

    def showEvent(self, event):
        super().showEvent(event)
        self.animation.start()
        self.blinker.start()
        self.mover.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.animation.stop()
        self.blinker.stop()
        self.mover.stop()

    def blink(self) -> None:
        """Light or darken the newest earthquake on the map."""
        self.blink_on = not self.blink_on
        if self.map is not None:
            self.map.set_blink(self.blink_on)

    def wave_sources(self, now: float) -> list:
        sources = [(e.latitude, e.longitude, e.origin, "estimate")
                   for e in self.controller.network.current_estimates()]
        station = self.controller.station()
        # a station search reaching round the world does not make every tiny event a nearby one
        near = min(self.settings.get("network", "radius_km"), NEAR_KM)
        reports = [e for e in self.controller.repos.usgs.search(start=now - ESTIMATE_LIFETIME, limit=NO_LIMIT)
                   # small distant events would fill the map with circles nobody can record
                   if (e.magnitude or 0) >= CIRCLE_MAGNITUDE
                   or (station.has_coordinates and haversine_km(station.latitude, station.longitude,
                                                                e.latitude, e.longitude) <= near)]
        return sources + [(e.latitude, e.longitude, e.time, "usgs") for e in reports]

    def refresh_network(self) -> None:
        """Update station markers and move the wave fronts."""
        for box, key in ((self.live, "enabled"), (self.waves, "show_waves")):
            box.blockSignals(True)
            box.setChecked(self.settings.get("network", key))
            box.blockSignals(False)
        monitor = self.controller.network
        now = time.time()
        self._sources = self.wave_sources(now) if self.settings.get("network", "show_waves") else []
        if self.map is not None:
            self._stations_shown = self.settings.get("map", "show_stations")
            states = monitor.station_states() if self._stations_shown else []
            self._station_tick += 1
            if len(states) <= MANY_STATIONS or len(states) != self._station_count or self._station_tick >= 6:
                self._station_tick, self._station_count = 0, len(states)
                self.map.set_stations(map_data.station_geojson(states))
        self.follow_estimate(now, monitor)
        waves = self.move_waves(now)
        lines = []
        if self.settings.get("network", "enabled"):
            lines.append(monitor.status)
        recent = [e for e in monitor.current_estimates() if now - e.updated < NOTICE_SECONDS]
        for e in recent[-2:]:
            lines.append(f"<span style='color:#f43f5e'><b>Possible earthquake</b></span> near "
                         f"{e.latitude:.2f}, {e.longitude:.2f} at {iso(e.origin)[11:19]} UTC · automatic estimate "
                         f"from {e.stations} stations, unconfirmed")
        if waves["features"]:
            lines.append(f"<span style='color:{map_data.WAVE_COLORS['P']}'>● P wave</span>  "
                         f"<span style='color:{map_data.WAVE_COLORS['S']}'>● S wave</span>  "
                         "dashed: estimate · solid: USGS report · positions are model predictions")
        text = "<br>".join(lines)
        if text != self.network_status.text():
            self.network_status.setText(text)
        self.network_status.setVisible(bool(text))

    def move_waves(self, now: float | None = None) -> dict:
        """Draw the wave fronts where they are at this instant."""
        now = time.time() if now is None else now
        waves = map_data.wave_geojson(self._sources, now, wave_radius_km)
        drawn = bool(waves["features"])
        if self.map is not None and (drawn or self._waves_drawn):     # idle when there is nothing to move
            self.map.set_waves(waves)
            self._waves_drawn = drawn
        return waves

    def show_station(self, key: str) -> None:
        station = next((s for s, _, _ in self.controller.network.station_states() if s.key == key), None)
        if station:
            if self.station_dialog:
                self.station_dialog.close()
            self.station_dialog = StationDialog(self.controller, station, self, self.add_to_panel)
            self.station_dialog.show()

    def dispose(self) -> None:
        self.animation.stop()
        self.blinker.stop()
        self.mover.stop()
        if isinstance(self.map, WebMap):
            self.map.dispose()

    def _create_map(self) -> None:
        settings = self.settings.section("map")
        blocked = web_engine_blocked()
        if settings["renderer"] != "basic" and blocked:
            self.notice = f"Interactive web map unavailable ({blocked}); using the basic map. "
        elif settings["renderer"] != "basic":
            try:
                web = WebMap(settings, self)
                web.failed.connect(self._fall_back)
                self._install(web)
                return
            except Exception as exc:
                log.warning("WebEngine map unavailable: %s", exc)
                self.notice = f"Interactive web map unavailable ({exc}); using the basic map. "
        self._install(BasicMap(self))

    def _install(self, widget) -> None:
        self.map = widget
        widget.selected.connect(self.select)
        widget.interacted.connect(self.zoom.interacted)
        self.stack.addWidget(widget)
        self.stack.setCurrentWidget(widget)
        self._waves_drawn = False
        self._station_count = -1
        self.zoom.reset()
        self.refresh(True)
        self.refresh_network()

    def _fall_back(self, reason: str) -> None:
        if isinstance(self.map, BasicMap):
            return
        log.warning("Falling back to the basic map: %s", reason)
        if "webgl" in reason.lower():
            reason = "this system provides no WebGL"
        self.notice = f"Web map unavailable ({reason[:90]}); using the basic map. "
        old = self.map
        self._install(BasicMap(self))
        old.dispose()
        old.deleteLater()

    @property
    def view(self) -> str:
        return "local" if self.tabs.currentIndex() == 0 else "world"

    @property
    def scope(self) -> str:
        """Which earthquakes the view is limited to, in words."""
        if self.view == "local":
            return "local" if self.controller.station().has_coordinates else "worldwide"
        return "worldwide" if self.region.currentData() is None else f"in {self.region.currentText()}"

    def _view_changed(self, _) -> None:
        self.zoom.reset()
        self.refresh(True)

    def recentre(self) -> None:
        self.zoom.reset()
        self.refresh(True)

    def select(self, event_id: str) -> None:
        if event_id.startswith("station:"):
            self.show_station(event_id.split(":", 1)[1])
            return
        self.selected_event = self.controller.repos.usgs.get(event_id)
        if self.settings.get("map", "auto_zoom") == "fit_selected":
            self.zoom.reset()      # choosing an event is a request to show it
        self.refresh(True)
        if self.selected_event:
            UsgsEventDialog(self.controller, event_id, self).open()

    def _fill_recent(self, station) -> None:
        newest = sorted(self.events, key=lambda e: e.time, reverse=True)
        key = tuple((e.id, e.time, e.magnitude, e.place, e.depth_km) for e in newest) + (
            station.latitude, station.longitude)
        if key == self._recent_key:
            return                   # keep the scroll position and selection
        self._recent_key = key
        rows = []
        for e in newest:
            km = (haversine_km(station.latitude, station.longitude, e.latitude, e.longitude)
                  if station.has_coordinates else None)
            cells = ((iso(e.time)[:19].replace("T", " "), e.time),
                     ("?", -99.0) if e.magnitude is None else (f"{e.magnitude:.1f}", e.magnitude),
                     (e.place or "unnamed location", e.place or ""),
                     ("?", -9999.0) if e.depth_km is None else (f"{e.depth_km:.0f} km", e.depth_km),
                     ("", -1.0) if km is None else (f"{km:,.0f} km", km))
            items = [SortItem(text, key, data=e.id) for text, key in cells]
            items[1].setForeground(QColor(magnitude_color(e.magnitude)))
            rows.append(items)
        self.recent.fill(rows)

    def _row_id(self, row_index: int) -> str:
        return self.recent.item(row_index, 0).data(Qt.ItemDataRole.UserRole)

    def clicked_event(self, event_id: str) -> None:
        """A click selects an earthquake; clicking the selected one again lets it go."""
        if self.selected_event and self.selected_event.id == event_id:
            self.clear_selection()
        else:
            self.focus_event(event_id)

    def clear_selection(self) -> None:
        if not self.selected_event:
            return
        self.selected_event = None
        self.recent.clearSelection()
        self.recent.setCurrentCell(-1, -1)
        self.zoom.reset()            # the map may follow its automatic zoom again
        self.refresh(True)

    def focus_event(self, event_id: str) -> None:
        """Highlight an earthquake and move the map to it."""
        event = self.controller.repos.usgs.get(event_id)
        if not event or self.map is None:
            return
        self.selected_event = event
        self.zoom.interacted()       # keep automatic zoom from moving away again
        self.refresh(True)
        west, south, east, north = map_data.fit_bounds([(event.longitude, event.latitude)])
        self.map.fit(west - 3, south - 3, east + 3, north + 3)

    def filtered_events(self) -> list:
        period = self.period.currentData()
        events = self.controller.repos.usgs.search(
            start=time.time() - period if period else None,
            min_magnitude=self.magnitude.value() if self.magnitude.value() > -1 else None,
            max_depth=self.max_depth.value() if self.max_depth.value() > 0 else None,
            bbox=self.region.currentData() if self.view == "world" else None, limit=NO_LIMIT)
        station = self.controller.station()
        if self.view == "local" and station.has_coordinates:
            radius = self.settings.get("map", "local_radius_km")
            events = [e for e in events if haversine_km(station.latitude, station.longitude,
                                                        e.latitude, e.longitude) <= radius]
        return events

    def _show_status(self, station) -> None:
        """Kept current on every tick, so a failed update is visible."""
        where = ""
        if self.view == "local" and station.has_coordinates:
            where = f" within {self.settings.get('map', 'local_radius_km'):,.0f} km"
        text = self.notice + f"{len(self.events)} events shown{where}. "
        if self.settings.get("usgs", "enabled"):
            text += self.controller.usgs.status
        else:
            text += "Automatic USGS updates are turned off in Settings → USGS."
        if self.view == "local" and not station.has_coordinates:
            text = "Set the station latitude and longitude in Settings → Station to use the local map. " + text
        if text != self.status.text():
            self.status.setText(text)

    def follow_estimate(self, now: float, monitor) -> None:
        """In a following mode, a new possible earthquake takes the view for a minute, or until a listed
        earthquake arrives, then the map goes back to its usual view."""
        if self.map is None or self.settings.get("map", "auto_zoom") not in ("follow_newest", "automatic") \
                or self.zoom.suspended or self.selected_event is not None:
            self._held = None
            return
        recent = [e for e in monitor.current_estimates() if now - e.updated < HOLD_SECONDS]
        listed = self.newest.time if self.newest else 0.0
        recent = [e for e in recent if listed < e.origin - 60]       # a listed report of it takes over
        if recent:
            e = max(recent, key=lambda item: item.updated)
            key = e.ident or round(e.origin)
            if key != self._held:
                self._held = key
                west, south, east, north = map_data.fit_bounds([(e.longitude, e.latitude)])
                self.map.fit(west - 5, south - 5, east + 5, north + 5)
        elif self._held is not None:
            self._held = None
            self.zoom.reset()                  # the usual view returns
            self.refresh()

    def refresh(self, force: bool = False) -> None:
        self._show_filters()
        self.clear_button.setVisible(self.selected_event is not None)
        if self.map is None:
            return
        on = self.settings.get("map", "show_faults")
        self.faults.setChecked(on)
        self.map.set_faults(on)
        self.radius_toggle.setChecked(self.settings.get("map", "show_radius"))
        shown = self.settings.get("map", "show_stations")
        self.station_markers.setChecked(shown)
        if shown != self._stations_shown:
            self._station_count = -1
            self.refresh_network()
        station = self.controller.station()
        radius = self.settings.get("map", "local_radius_km")
        self.zoom.suspend_seconds = self.settings.get("map", "suspend_seconds")
        self.region.setEnabled(self.view == "world")
        if force or self._data_key is None:
            self.events = self.filtered_events()
            self.newest = newest_quake(self.events)
            self._data_key = True
            empty = {"type": "FeatureCollection", "features": []}
            marker, circle = empty, empty
            if station.has_coordinates:
                marker = {"type": "FeatureCollection", "features": [{
                    "type": "Feature", "properties": {},
                    "geometry": {"type": "Point", "coordinates": [station.longitude, station.latitude]}}]}
                if self.view == "local" and self.settings.get("map", "show_radius"):
                    circle = map_data.radius_circle(station.latitude, station.longitude, radius)
            self.map.set_data(map_data.events_geojson(self.events, station,
                                                    self.newest.id if self.newest else ""), marker, circle,
                              self.selected_event.id if self.selected_event else "")
            self._fill_recent(station)
        self._show_status(station)
        if force:
            self.newest_changed.emit()
        move = self.zoom.next_view(self.settings.get("map", "auto_zoom"), self.view, self.events, station,
                                   self.selected_event, radius)
        if move:
            self.map.fit(*move[1])
