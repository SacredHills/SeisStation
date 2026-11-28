"""Earthquake maps: MapLibre GL JS in Qt WebEngine, with a painter fallback."""
from __future__ import annotations

import json
import logging
import os
import time

import shiboken6
from PySide6.QtCore import QPointF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QLabel, QStackedLayout, QTabBar, QVBoxLayout, QWidget)

from app import REPO_URL, USER_AGENT
from app.app_config import SCHEMA
from app.integrations import map_data
from app.integrations.map_provider import basemap_path, provider_config
from app.ui.event_details import UsgsEventDialog
from app.ui.widgets import SettingEditor, button, row
from app.utilities.platform_utils import asset_path, data_dir
from app.utilities.unit_conversion import haversine_km

log = logging.getLogger(__name__)


def web_engine_blocked() -> str:
    """Chromium aborts the whole process in this situation, so do not even try."""
    if (hasattr(os, "geteuid") and os.geteuid() == 0
            and not os.environ.get("QTWEBENGINE_DISABLE_SANDBOX")
            and "--no-sandbox" not in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")):
        return "the web engine's sandbox cannot run as the root user"
    return ""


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
        self._drag = None
        self._paths: list[QPainterPath] = []
        self.attribution = "Made with Natural Earth (basic map)"
        try:
            geo = json.loads(basemap_path().read_text(encoding="utf-8"))
            for feature in geo["features"]:
                shape = feature["geometry"]
                polygons = shape["coordinates"] if shape["type"] == "MultiPolygon" else [shape["coordinates"]]
                path = QPainterPath()
                for polygon in polygons:
                    for ring in polygon:
                        path.moveTo(ring[0][0], -ring[0][1])
                        for lon, lat in ring[1:]:
                            path.lineTo(lon, -lat)
                        path.closeSubpath()
                self._paths.append(path)
        except (OSError, ValueError, KeyError) as exc:
            log.error("Offline basemap unavailable: %s", exc)
            self.attribution = "Offline basemap unavailable"

    def set_data(self, events: dict, station: dict, circle: dict, selected: str) -> None:
        self.events = events["features"]
        self.station = station["features"][0]["geometry"]["coordinates"] if station["features"] else None
        self.circle = circle["features"][0]["geometry"]["coordinates"] if circle["features"] else []
        self.selected_id = selected
        self.update()

    def fit(self, west, south, east, north) -> None:
        self.centre = [(west + east) / 2, (south + north) / 2]
        self.scale = max(0.5, min(self.width() / max(east - west, 0.5), self.height() / max(north - south, 0.5)))
        self.update()

    def project(self, lon, lat) -> QPointF:
        dx = (lon - self.centre[0] + 180) % 360 - 180
        return QPointF(self.width() / 2 + dx * self.scale,
                       self.height() / 2 - (lat - self.centre[1]) * self.scale)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0b1220"))
        pen = QPen(QColor("#46556f"), 0)
        for shift in (-360, 0, 360):
            painter.save()
            painter.translate(self.width() / 2, self.height() / 2)
            painter.scale(self.scale, self.scale)
            painter.translate(shift - self.centre[0], self.centre[1])
            painter.setPen(pen)
            painter.setBrush(QColor("#1d2636"))
            for path in self._paths:
                painter.drawPath(path)
            painter.restore()
        if self.circle:
            painter.setPen(QPen(QColor("#7c6cf2"), 1.5, Qt.PenStyle.DashLine))
            painter.drawPolyline([self.project(*c) for c in self.circle])
        for feature in self.events:
            p = feature["properties"]
            point = self.project(*feature["geometry"]["coordinates"])
            color = QColor(p["color"])
            color.setAlpha(190)
            painter.setBrush(color)
            painter.setPen(QPen(QColor("white"), 3 if p["id"] == self.selected_id else 0.8))
            painter.drawEllipse(point, p["radius"], p["radius"])
        if self.station:
            painter.setBrush(QColor("#2f6fed"))
            painter.setPen(QPen(QColor("white"), 3))
            painter.drawEllipse(self.project(*self.station), 6, 6)
        painter.setPen(QColor("#9aa4b8"))
        painter.drawText(8, self.height() - 8, self.attribution)

    def _hit(self, position):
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
        self.profile = QWebEngineProfile("seismograph", self)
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
            self._run(f"init({json.dumps(self.config)}, {basemap});")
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

    def set_data(self, events, station, circle, selected) -> None:
        self._queue("data", f"setData({json.dumps(events)},{json.dumps(station)},{json.dumps(circle)},"
                            f"{json.dumps(selected)});")

    def fit(self, west, south, east, north) -> None:
        self._queue("fit", f"fit({west},{south},{east},{north});")


class MapView(QWidget):
    """Local and worldwide maps with filters and automatic zoom."""
    PERIODS = (("Last 24 hours", 86400), ("Last 7 days", 7 * 86400), ("Last 30 days", 30 * 86400),
               ("All cached", None))

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.settings = controller.settings
        self.zoom = map_data.AutoZoom()
        self.selected_event = None
        self.events: list = []
        self._data_key = None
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
        layout.addLayout(row(QLabel("Min M"), self.magnitude, QLabel("Max depth km"), self.max_depth))
        layout.addLayout(row(self.period, self.region))
        layout.addLayout(row(QLabel("Auto zoom"), self.zoom_editor,
                             button("Re-centre", self.recentre, tip="Resume automatic zoom now")))
        self.stack = QStackedLayout()
        holder = QWidget()
        holder.setLayout(self.stack)
        layout.addWidget(holder, 1)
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

    def dispose(self) -> None:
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
        self.zoom.reset()
        self.refresh(True)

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

    def _view_changed(self, _) -> None:
        self.zoom.reset()
        self.refresh(True)

    def recentre(self) -> None:
        self.zoom.reset()
        self.refresh(True)

    def select(self, event_id: str) -> None:
        self.selected_event = self.controller.repos.usgs.get(event_id)
        if self.settings.get("map", "auto_zoom") == "fit_selected":
            self.zoom.reset()      # choosing an event is a request to show it
        self.refresh(True)
        if self.selected_event:
            UsgsEventDialog(self.controller, event_id, self).open()

    def filtered_events(self) -> list:
        period = self.period.currentData()
        events = self.controller.repos.usgs.search(
            start=time.time() - period if period else None,
            min_magnitude=self.magnitude.value() if self.magnitude.value() > -1 else None,
            max_depth=self.max_depth.value() if self.max_depth.value() > 0 else None,
            bbox=self.region.currentData() if self.view == "world" else None, limit=3000)
        station = self.controller.station()
        if self.view == "local" and station.has_coordinates:
            radius = self.settings.get("map", "local_radius_km")
            events = [e for e in events if haversine_km(station.latitude, station.longitude,
                                                        e.latitude, e.longitude) <= radius]
        return events

    def refresh(self, force: bool = False) -> None:
        if self.map is None:
            return
        station = self.controller.station()
        radius = self.settings.get("map", "local_radius_km")
        self.zoom.suspend_seconds = self.settings.get("map", "suspend_seconds")
        self.region.setEnabled(self.view == "world")
        if force or self._data_key is None:
            self.events = self.filtered_events()
            self._data_key = True
            empty = {"type": "FeatureCollection", "features": []}
            marker, circle = empty, empty
            if station.has_coordinates:
                marker = {"type": "FeatureCollection", "features": [{
                    "type": "Feature", "properties": {},
                    "geometry": {"type": "Point", "coordinates": [station.longitude, station.latitude]}}]}
                if self.view == "local":
                    circle = map_data.radius_circle(station.latitude, station.longitude, radius)
            self.map.set_data(map_data.events_geojson(self.events, station), marker, circle,
                              self.selected_event.id if self.selected_event else "")
            text = self.notice + f"{len(self.events)} events shown. {self.controller.usgs.status}"
            if self.view == "local" and not station.has_coordinates:
                text = "Set the station latitude and longitude in Settings → Station to use the local map. " + text
            self.status.setText(text)
        move = self.zoom.next_view(self.settings.get("map", "auto_zoom"), self.view, self.events, station,
                                   self.selected_event, radius)
        if move:
            self.map.fit(*move[1])
