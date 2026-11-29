"""A side panel showing the live traces of several network stations at once."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRectF, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app.processing import spectrogram_processor as sp
from app.ui.spectrogram_view import colormap
from app.ui.station_levels import StationLevels, auto_range
from app.ui.station_view import StationDialog
from app.ui.waveform_view import DEFAULT_COLOR
from app.ui.widgets import button, row

SECONDS = 120.0
LIMIT = 12
PREFERENCE = "ui.watched_stations"
SPECTROGRAMS = "ui.watched_spectrograms"      # the watched stations shown as spectrograms
MODES = (("Waveform", "waveform"), ("Spectrogram", "spectrogram"))


class StationTile(QWidget):
    open_requested = Signal(str)
    remove_requested = Signal(str)
    mode_changed = Signal(str)

    def __init__(self, key: str, settings, levels: StationLevels, mode: str = "waveform", parent=None):
        super().__init__(parent)
        self.key, self.settings, self.levels = key, settings, levels
        self.db_range: tuple[float, float] | None = None
        self.choice = QComboBox()
        for text, value in MODES:
            self.choice.addItem(text, value)
        self.choice.setCurrentIndex(self.choice.findData(mode))
        self.choice.setAccessibleName(f"What to show for {key}")
        self.choice.currentIndexChanged.connect(lambda _: self._mode_chosen())
        self.title = QLabel(key)
        self.title.setWordWrap(True)
        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem(orientation="bottom", utcOffset=0)})
        self.plot.setFixedHeight(110)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.hideButtons()
        self.plot.setMenuEnabled(False)
        self.plot.getAxis("left").setWidth(30)       # the same in both modes, so time axes line up
        self.plot.getAxis("left").enableAutoSIPrefix(False)
        self.image = pg.ImageItem(axisOrder="row-major")
        self.plot.addItem(self.image, ignoreBounds=True)
        self.curve = self.plot.plot(pen=pg.mkPen(DEFAULT_COLOR, width=1), connect="finite")
        self.curve.setDownsampling(auto=True, method="peak")
        self.curve.setClipToView(True)
        self._lines: list = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(1)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.title)
        layout.addLayout(row(self.choice, button("Open", lambda: self.open_requested.emit(self.key),
                                                 tip="Larger view with both"),
                             button("✕", lambda: self.remove_requested.emit(self.key),
                                    tip="Remove from this panel")))
        layout.addWidget(self.plot)
        self._style()

    @property
    def mode(self) -> str:
        return self.choice.currentData()

    def _style(self) -> None:
        spectrogram = self.mode == "spectrogram"
        self.curve.setVisible(not spectrogram)
        self.image.setVisible(spectrogram)
        axis = self.plot.getAxis("left")
        axis.setStyle(showValues=spectrogram)
        axis.setToolTip("Frequency (Hz)" if spectrogram else "")

    def _mode_chosen(self) -> None:
        self._style()
        self.mode_changed.emit(self.key)

    def show_data(self, segments, picks, t0: float, t1: float) -> None:
        if self.mode == "spectrogram":
            self._show_spectrogram(segments, t0, t1)
        else:
            self._show_waveform(segments)
        self.plot.setXRange(t0, t1, padding=0)
        for line in self._lines:
            self.plot.removeItem(line)
        self._lines = [pg.InfiniteLine(t, angle=90, pen=pg.mkPen("#f87171", width=1.5))
                       for t in picks if t0 <= t <= t1]
        for line in self._lines:
            self.plot.addItem(line, ignoreBounds=True)

    def _show_waveform(self, segments) -> None:
        times, values = [], []
        for segment in segments:
            if segment.npts:
                times += [segment.times(), [np.nan]]          # NaN breaks the line at gaps
                values += [segment.data.astype(float), [np.nan]]
        if times:
            x, y = np.concatenate(times), np.concatenate(values)
            y = y - np.nanmean(y)
            peak = max(float(np.nanmax(np.abs(y))), 1.0)
            self.curve.setData(x, y)
            self.plot.setYRange(-peak, peak, padding=0.05)
        else:
            self.curve.setData([], [])

    def _show_spectrogram(self, segments, t0: float, t1: float) -> None:
        cfg = self.settings.section("spectrogram")
        spec = sp.compute(segments, t0, t1, fft_size=cfg["fft_size"], overlap=cfg["overlap"],
                          window=cfg["window"], max_columns=400) if segments else None
        fitted = auto_range(spec.db) if spec is not None else None
        if fitted is None:
            self.image.clear()
            return
        # stations differ widely in level, so each one has its own range, set in its window
        own = self.levels.values()
        low, high = fitted if own["db_min"] is None else (own["db_min"], own["db_max"])
        low, high = low - own["sensitivity_db"], max(high, low + 1) - own["sensitivity_db"]
        self.db_range = (low, high)
        scaled = np.nan_to_num((spec.db - low) / (high - low), nan=-1.0)
        colors = colormap(own["palette"], cfg["custom_palette"]).getLookupTable(0.0, 1.0, 256, alpha=True)
        rgba = colors[np.clip(scaled * 255, 0, 255).astype(np.uint8)]
        rgba[..., 3] = np.where(np.isnan(spec.db), 0, 255)          # gaps stay empty
        self.image.setImage(rgba, autoLevels=False, levels=None, lut=None)
        step, top = spec.freqs[1], spec.freqs[-1]
        self.image.setRect(QRectF(float(spec.times[0] - spec.column_seconds / 2), float(-step / 2),
                                  float(spec.column_seconds * spec.db.shape[1]), float(top + step)))
        self.plot.setYRange(0, float(top), padding=0)


class WatchPanel(QWidget):
    closed = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.monitor = controller.network
        self.tiles: dict[str, StationTile] = {}
        self.dialog = None
        self.setMinimumWidth(300)
        self.choice = QComboBox()
        self.choice.setMinimumContentsLength(14)
        self.add_button = button("Add", lambda: self.add(self.choice.currentData()))
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("dim")
        self.enable = button("Turn on live stations",
                             lambda: self.controller.settings.set("network", enabled=True))
        holder = QWidget()
        self.list = QVBoxLayout(holder)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(holder)
        scroll.setWidgetResizable(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        head = row(QLabel("<b>Watched stations</b>"), button("✕", self.closed.emit, tip="Close this panel"),
                   stretch=False)
        head.insertStretch(1, 1)
        layout.addLayout(head)
        layout.addLayout(row(QLabel("Show all as"), *(button(text, lambda _=False, v=value: self.show_all(v))
                                                      for text, value in MODES)))
        pick = row(self.choice, self.add_button, stretch=False)
        pick.setStretch(0, 1)
        layout.addLayout(pick)
        layout.addWidget(self.enable)
        layout.addWidget(self.note)
        layout.addWidget(scroll, 1)
        self.timer = QTimer(self, interval=1000, timeout=self.refresh)
        for key in controller.repos.preferences.get(PREFERENCE, []):
            self._create(key)

    @property
    def watched(self) -> list[str]:
        return list(self.tiles)

    def _create(self, key: str) -> None:
        spectrograms = self.controller.repos.preferences.get(SPECTROGRAMS, [])
        levels = StationLevels(self.controller.repos.preferences, self.controller.settings, key)
        tile = StationTile(key, self.controller.settings, levels,
                           "spectrogram" if key in spectrograms else "waveform")
        tile.mode_changed.connect(self._mode_changed)
        tile.plot.setBackground(self.controller.settings.get("waveform", "background"))
        tile.open_requested.connect(self.open_station)
        tile.remove_requested.connect(self.remove)
        self.tiles[key] = tile
        self.list.insertWidget(self.list.count() - 1, tile)

    def _save(self) -> None:
        self.controller.repos.preferences.set(PREFERENCE, self.watched)
        self.controller.repos.preferences.set(
            SPECTROGRAMS, [key for key, tile in self.tiles.items() if tile.mode == "spectrogram"])

    def _mode_changed(self, _key: str) -> None:
        self._save()
        self.refresh()

    def show_all(self, mode: str) -> None:
        for tile in self.tiles.values():
            tile.choice.setCurrentIndex(tile.choice.findData(mode))

    def add(self, key: str | None) -> None:
        if not key or key in self.tiles or len(self.tiles) >= LIMIT:
            return
        self._create(key)
        self._save()
        self.refresh()

    def remove(self, key: str) -> None:
        tile = self.tiles.pop(key, None)
        if tile:
            self.list.removeWidget(tile)
            tile.hide()
            tile.deleteLater()
            self._save()
            self.refresh()

    def open_station(self, key: str) -> None:
        station = next((s for s, _, _ in self.monitor.station_states() if s.key == key), None)
        if station:
            if self.dialog:
                self.dialog.close()
            self.dialog = StationDialog(self.controller, station, self)
            self.dialog.show()

    def refresh(self) -> None:
        enabled = self.controller.settings.get("network", "enabled")
        states = {s.key: (s, state, delay) for s, state, delay in self.monitor.station_states()}
        offered = [(f"{k} · {v[0].distance_km:,.0f} km", k) for k, v in
                   sorted(states.items(), key=lambda item: item[1][0].distance_km) if k not in self.tiles]
        if [self.choice.itemData(i) for i in range(self.choice.count())] != [k for _, k in offered] \
                and not self.choice.view().isVisible():
            current = self.choice.currentData()
            self.choice.clear()
            for text, key in offered:
                self.choice.addItem(text, key)
            self.choice.setCurrentIndex(max(0, self.choice.findData(current)))
        self.add_button.setEnabled(bool(offered) and len(self.tiles) < LIMIT)
        self.enable.setVisible(not enabled)
        if not enabled:
            note = "Live stations are off."
        elif not states:
            note = self.monitor.status
        elif len(self.tiles) >= LIMIT:
            note = f"The panel holds up to {LIMIT} stations."
        elif not self.tiles:
            note = "Choose a station above and press Add."
        else:
            note = "Last 2 minutes · each station has its own scale · red line: sudden signal"
        self.note.setText(note)
        bounds = self.monitor.buffer.bounds()
        if not self.tiles:
            return
        t1 = bounds[1] if bounds else 0.0           # one time axis, so arrivals can be compared
        for key, tile in self.tiles.items():
            if key not in states:
                tile.title.setText(f"{key} · not being streamed" if states else key)
                tile.show_data([], [], t1 - SECONDS, t1)
                continue
            station, state, delay = states[key]
            status = "waiting" if delay is None else f"{delay:,.0f} s behind"
            if state == "triggered":
                status = "sudden signal"
            tile.title.setText(f"{key} · {station.distance_km:,.0f} km · {status}")
            tile.show_data(self.monitor.buffer.get(station.nslc, t1 - SECONDS, t1),
                           self.monitor.picks_for(key), t1 - SECONDS, t1)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()
