"""Live and historical multi-channel waveform display (PyQtGraph)."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from app.models.channel import describe_channel
from app.processing import waveform_processor
from app.processing.filtering import warmup_seconds
from app.ui.plot_markers import gap_spans, lines
from app.ui.widgets import Background
from app.utilities.time_utils import iso
from app.utilities.unit_conversion import format_amplitude

DEFAULT_COLOR = "#5aa9ff"


def channel_colors(text: str) -> dict:
    out = {}
    for item in text.split(","):
        name, _, color = item.strip().partition("=")
        if name and QColor(color.strip()).isValid():
            out[name.strip().upper()] = color.strip()
    return out


def with_channel_color(text: str, codes, color: str) -> str:
    """The "colors" setting with the given channels set to one color."""
    colors = channel_colors(text)
    colors.update({code.upper(): color for code in codes})
    return ",".join(f"{name}={value}" for name, value in colors.items())


class WaveformView(QWidget):
    range_changed = Signal(float, float)     # time range now shown
    user_zoomed = Signal(float)              # new window length chosen with the mouse

    def __init__(self, settings, sensitivity, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.sensitivity = sensitivity
        self.buffer = None
        self.network = False                 # showing a network station instead of the user's own
        self.end_time = None                 # callable -> right edge, None = newest data
        self.paused = False
        self.events: list = []               # (start, end) trigger markers
        self.range: tuple[float, float] | None = None
        self.window_override: float | None = None   # used during playback (not saved)
        self._plots: dict[str, dict] = {}
        self._layout_key = None
        self._data: dict = {}
        self._worker = Background(self)
        self._applying = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.graphics = pg.GraphicsLayoutWidget()
        self.readout = QLabel("Move the pointer over a trace to measure")
        self.readout.setObjectName("dim")
        layout.addWidget(self.graphics, 1)
        layout.addWidget(self.readout)
        self.graphics.scene().sigMouseMoved.connect(self._mouse)

    def set_source(self, buffer, end_time=None, network: bool = False) -> None:
        self.buffer, self.end_time, self.network = buffer, end_time, network
        self.paused = False
        self.range = None
        self.window_override = None
        self._layout_key = None

    @property
    def window_seconds(self) -> float:
        return self.window_override or self.settings.get("waveform", "window_seconds")

    def pan(self, fraction: float) -> None:
        """Move a paused view by a fraction of its width."""
        current = self.visible_range()
        if current and self.paused:
            step = (current[1] - current[0]) * fraction
            self.range = (current[0] + step, current[1] + step)
            next(iter(self._plots.values()))["item"].setXRange(*self.range, padding=0)
            self.refresh()

    def visible_channels(self) -> list[str]:
        if self.buffer is None:
            return []
        if self.network:                     # hidden channels belong to the user's own station
            return self.buffer.channels()
        hidden = {c.strip().upper() for c in self.settings.get("waveform", "hidden_channels").split(",")}
        return [c for c in self.buffer.channels() if c.split(".")[-1] not in hidden]

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        for plot in self._plots.values():
            plot["item"].setMouseEnabled(x=True, y=paused or not self.settings.get("waveform", "autoscale"))

    def _build(self, channels: list[str]) -> None:
        cfg = self.settings.section("waveform")
        self.graphics.clear()
        self.graphics.setBackground(cfg["background"])
        self._plots.clear()
        colors = channel_colors(cfg["colors"])
        light = QColor(cfg["background"]).lightness() > 140
        ink, text_color = ("#1f2937", "#111827") if light else ("#9aa4b8", "#c7cede")
        first = None
        for row, nslc in enumerate(channels):
            code = nslc.split(".")[-1]
            axis = pg.DateAxisItem(orientation="bottom", utcOffset=0)
            item = self.graphics.addPlot(row=row, col=0, axisItems={"bottom": axis})
            # a network station's sensor type is not known from its channel name
            about = "network station, vertical" if self.network else describe_channel(code).description
            item.setTitle(f"{nslc} · {about}", size="9pt", color=text_color)
            for side in ("left", "bottom"):
                item.getAxis(side).setPen(ink)
                item.getAxis(side).setTextPen(ink)
            item.showGrid(x=cfg["show_grid"], y=cfg["show_grid"], alpha=0.18)
            item.getAxis("left").setWidth(80)
            item.hideButtons()
            item.setMenuEnabled(False)
            item.setMouseEnabled(x=True, y=self.paused or not cfg["autoscale"])
            if row < len(channels) - 1:
                axis.setStyle(showValues=False)
            if first:
                item.setXLink(first)
            first = first or item
            curve = item.plot(pen=pg.mkPen(colors.get(code, DEFAULT_COLOR), width=cfg["line_width"]),
                              connect="finite")
            cursor = pg.InfiniteLine(angle=90, pen=pg.mkPen(text_color if light else "#ffffff", width=1,
                                                          style=Qt.PenStyle.DashLine))
            cursor.hide()
            item.addItem(cursor, ignoreBounds=True)
            item.getViewBox().sigRangeChangedManually.connect(self._manual_range)
            self._plots[nslc] = {"item": item, "curve": curve, "cursor": cursor, "gaps": gap_spans(item),
                                 "starts": lines(item, "#f87171"), "ends": lines(item, "#9aa4b8")}
        if not channels:
            self.graphics.addLabel("Waiting for data from this station…" if self.network else
                                   "No waveform data. Connect to a Raspberry Shake or load a recording.",
                                   color="#9aa4b8")

    def invalidate(self) -> None:
        self._layout_key = None

    def refresh(self) -> None:
        if self.buffer is None:
            return
        channels = self.visible_channels()
        cfg = self.settings.section("waveform")
        key = (tuple(channels), self.network, cfg["colors"], cfg["line_width"], cfg["background"], cfg["show_grid"],
               cfg["autoscale"])
        if key != self._layout_key:
            self._layout_key = key
            self._build(channels)
        if not channels:
            return
        if not self.paused or self.range is None:
            bounds = self.buffer.bounds()
            if self.end_time:
                right = self.end_time()
            else:
                right = bounds[1] if bounds else None
            if right is None:
                return
            self.range = (right - self.window_seconds, right)
        t0, t1 = self.range
        buffer = self.buffer
        band = (cfg["filter_low"], cfg["filter_high"]) if cfg["filter_enabled"] else None
        pad = warmup_seconds(band[0]) + 2.0 if band else 2.0
        width = max(400, self.graphics.width())
        requests = []
        for nslc in channels:
            segments = buffer.get(nslc, t0 - pad, t1 + pad)
            if self.paused is False and self.end_time:
                segments = [s.slice_time(t0 - pad, t1) for s in segments]
            scale, units = 1.0, "counts"
            if cfg["units"] == "physical" and not self.network:     # sensitivity unknown there
                code = nslc.split(".")[-1]
                value = self.sensitivity(code)
                if value:
                    scale, units = 1.0 / value, describe_channel(code).units
            requests.append((nslc, segments, scale, units))

        def work():
            return {nslc: waveform_processor.prepare(
                [s for s in segments if s.npts], t0, t1, max_points=2 * width,
                remove_mean=cfg["remove_mean"], band=band, scale=scale, units=units)
                for nslc, segments, scale, units in requests}

        self._worker.run(work, lambda result, err: self._apply(result, t0, t1) if result is not None else None)

    def _apply(self, traces: dict, t0: float, t1: float) -> None:
        cfg = self.settings.section("waveform")
        self._data = traces
        self._applying = True
        for nslc, plot in self._plots.items():
            item = plot["item"]
            trace = traces.get(nslc)
            if trace is None:
                plot["curve"].setData([], [])
            else:
                plot["curve"].setData(trace.x, trace.y)
                item.setLabel("left", "counts" if trace.units == "counts" else trace.units)
                if not self.paused:
                    half = (max(trace.peak, 1e-12) * 1.15 if cfg["autoscale"] else cfg["manual_amplitude"])
                    item.setYRange(-half, half, padding=0)
            plot["gaps"].show([(start, end) for start, end in trace.gaps] if trace is not None else [])
            # red: a trigger starts; gray: it ends
            for name, column in (("starts", 0), ("ends", 1)):
                plot[name].show([event[column] for event in self.events
                                 if event[column] is not None and t0 <= event[column] <= t1])
        if self._plots and not self.paused:
            next(iter(self._plots.values()))["item"].setXRange(t0, t1, padding=0)
        self._applying = False
        self.range_changed.emit(*(self.visible_range() or (t0, t1)))

    def visible_range(self):
        if self.paused and self._plots:
            return tuple(next(iter(self._plots.values()))["item"].viewRange()[0])
        return self.range

    def _manual_range(self, *_):
        if self._applying or not self._plots:
            return
        t0, t1 = next(iter(self._plots.values()))["item"].viewRange()[0]
        if self.paused:
            self.range = (t0, t1)
            self.refresh()
        else:
            self.user_zoomed.emit(max(1.0, t1 - t0))

    def _mouse(self, position) -> None:
        for nslc, plot in self._plots.items():
            item = plot["item"]
            if not item.sceneBoundingRect().contains(position):
                continue
            point = item.getViewBox().mapSceneToView(position)
            trace = self._data.get(nslc)
            for other in self._plots.values():
                other["cursor"].setPos(point.x())
                other["cursor"].show()
            text = f"{iso(point.x())}   pointer {self._format(point.y(), trace)}"
            if trace is not None and len(trace.x):
                i = int(np.clip(np.searchsorted(trace.x, point.x()), 0, len(trace.x) - 1))
                if abs(trace.x[i] - point.x()) < 2 and np.isfinite(trace.y[i]):
                    text += f"   trace {self._format(trace.y[i], trace)}"
                else:
                    text += "   (no data)"
            self.readout.setText(f"{nslc}   {text}")
            return

    @staticmethod
    def _format(value, trace) -> str:
        return format_amplitude(float(value), trace.units if trace else "counts")
