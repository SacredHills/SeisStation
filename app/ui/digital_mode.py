"""Digital seismograph: waveform, spectrogram and map."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QLabel, QMenu, QSplitter,
                               QToolButton, QVBoxLayout, QWidget)

from app.app_config import SCHEMA

from app.ui.drum_panel import DrumPanel
from app.ui.map_view import MapView
from app.ui.spectrogram_view import SpectrogramView
from app.ui.station_levels import StationLevels
from app.ui.waveform_view import DEFAULT_COLOR, WaveformView, channel_colors, with_channel_color
from app.ui.widgets import FlowLayout, PlaybackBar, button

PRESETS = (("10 s", 10), ("30 s", 30), ("1 min", 60), ("5 min", 300), ("10 min", 600), ("30 min", 1800),
           ("1 hour", 3600))


TRACE_COLORS = (("Blue", "#5aa9ff"), ("Green", "#4ade80"), ("Amber", "#fbbf24"), ("Red", "#f87171"),
                ("Violet", "#a78bfa"), ("Cyan", "#22d3ee"), ("White", "#f8fafc"), ("Black", "#111827"))


class DigitalMode(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.settings = controller.settings
        self.buffer = controller.buffer
        self.waveform = WaveformView(self.settings, controller.sensitivity)
        self.spectrogram = SpectrogramView(self.settings, controller.sensitivity)
        self._use_live()
        self.map = MapView(controller)

        self.window_box = QComboBox()
        for text, seconds in PRESETS:
            self.window_box.addItem(text, seconds)
        self.window_box.addItem("Custom", None)
        self.window_box.activated.connect(self._preset)
        self.custom = QDoubleSpinBox()
        self.custom.setRange(1, 86400)
        self.custom.setSuffix(" s")
        self.custom.setKeyboardTracking(False)
        self.custom.valueChanged.connect(self.set_window)
        self.pause = button("Pause", self._pause, checkable=True,
                            tip="Freeze the display. Acquisition and recording continue.")
        self.back = button("◀", lambda: self.waveform.pan(-0.5), tip="Earlier (while paused)")
        self.forward = button("▶", lambda: self.waveform.pan(0.5), tip="Later (while paused)")
        self.autoscale = QCheckBox("Auto scale")
        self.autoscale.toggled.connect(lambda on: self.settings.set("waveform", autoscale=on))
        self.units = QComboBox()
        self.units.addItem("Counts", "counts")
        self.units.addItem("Physical (nominal)", "physical")
        self.units.activated.connect(lambda _: self.settings.set("waveform", units=self.units.currentData()))
        self.filter = QCheckBox("Band-pass")
        self.filter.toggled.connect(lambda on: self.settings.set("waveform", filter_enabled=on))
        self.channels = QToolButton()
        self.channels.setText("Channels")
        self.channels.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self.channels)
        self.menu.aboutToShow.connect(self._channel_menu)
        self.channels.setMenu(self.menu)
        self.colors = QToolButton()
        self.colors.setText("Colors")
        self.colors.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.color_menu = QMenu(self.colors)
        self.color_menu.aboutToShow.connect(self._color_menu)
        self.colors.setMenu(self.color_menu)
        self.map_toggle = button("Map", self._toggle_map, checkable=True)
        self.map_toggle.setChecked(True)
        self.drum_panel = None
        self.drum_toggle = button("Drum", lambda on: self.settings.set("drum", digital_panel=on), checkable=True,
                                  tip="Show the mechanical drum above the waveform")

        self.playback_bar = PlaybackBar(self.show_live)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(FlowLayout(
            QLabel("Window"), self.window_box, self.custom, self.pause, self.back, self.forward, self.autoscale,
            button("Amp +", lambda: self._amplitude(0.5), tip="Zoom in"),
            button("Amp −", lambda: self._amplitude(2.0), tip="Zoom out"), self.units, self.filter, self.channels,
            self.colors, self.drum_toggle, self.map_toggle))
        layout.addWidget(self.playback_bar)
        left = QSplitter(Qt.Orientation.Vertical)
        left.addWidget(self.waveform)
        left.addWidget(self.spectrogram)
        left.setSizes([520, 300])
        self.vertical = left
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(left)
        self.splitter.addWidget(self.map)
        self.splitter.setSizes([900, 440])
        layout.addWidget(self.splitter, 1)
        self.waveform.user_zoomed.connect(self.set_window)
        self.waveform.range_changed.connect(self._spectrum)
        self.timer = QTimer(self, timeout=self.tick)
        self.map_timer = QTimer(self, interval=2000, timeout=self.map.refresh)
        self._last_spectrum = None
        self.sync()
        self.refresh_events()

    # ---- drum panel ------------------------------------------------------------
    def attach_drum(self, mode) -> None:
        """``mode`` is the Mechanical Drum page whose paper and settings the panel shares."""
        self.drum_panel = DrumPanel(mode, self)
        self.vertical.insertWidget(0, self.drum_panel)
        self.drum_panel.hide()
        self.show_drum_panel()

    def show_drum_panel(self) -> None:
        on = self.settings.get("drum", "digital_panel")
        self.drum_toggle.setChecked(on)
        if on == self.drum_panel.isHidden():
            self.drum_panel.setVisible(on)
            self._split()

    def _split(self, focus: str = "waveform") -> None:
        wave, spec = (260, 560) if focus == "spectrogram" else (520, 300)
        drum = 0
        if self.drum_panel and not self.drum_panel.isHidden():
            drum, wave, spec = 400, wave * 0.65, spec * 0.7
        sizes = [int(wave), int(spec)]
        if self.drum_panel:
            sizes.insert(0, drum)
        self.vertical.setSizes(sizes)

    # ---- state -----------------------------------------------------------------
    def sync(self) -> None:
        cfg = self.settings.section("waveform")
        window = self.waveform.window_seconds
        index = next((i for i, (_, s) in enumerate(PRESETS) if abs(s - window) < 1e-6), len(PRESETS))
        for widget in (self.window_box, self.custom, self.autoscale, self.units, self.filter):
            widget.blockSignals(True)
        self.window_box.setCurrentIndex(index)
        self.custom.setValue(window)
        self.custom.setVisible(index == len(PRESETS))
        self.autoscale.setChecked(cfg["autoscale"])
        self.units.setCurrentIndex(self.units.findData(cfg["units"]))
        self.filter.setChecked(cfg["filter_enabled"])
        for widget in (self.window_box, self.custom, self.autoscale, self.units, self.filter):
            widget.blockSignals(False)
        own = not self.waveform.network
        self.units.setEnabled(own)           # other stations are shown in counts, one channel each
        self.channels.setEnabled(own)
        self.timer.setInterval(int(1000 / cfg["refresh_hz"]))

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()
        self.map_timer.start()
        self.map.refresh(True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()        # rendering only; acquisition is unaffected
        self.map_timer.stop()

    def tick(self) -> None:
        if self.waveform.network:
            self.refresh_events()
        self.waveform.refresh()

    def refresh_events(self) -> None:
        if self.waveform.network:            # sudden signals seen at that station, not our events
            self.waveform.events = [(t, None) for t in
                                    self.controller.network.picks_for(self.controller.main_station)]
            return
        if self.waveform.buffer is self.controller.buffer:
            events = self.controller.repos.events.search(limit=200)
        else:
            bounds = self.waveform.buffer.bounds()
            events = self.controller.repos.events.search(start=bounds[0] - 5, end=bounds[1]) if bounds else []
        self.waveform.events = [(e.start, e.end) for e in events]

    # ---- controls ----------------------------------------------------------
    def _preset(self, _index) -> None:
        seconds = self.window_box.currentData()
        if seconds is None:
            self.custom.setVisible(True)
            self.custom.setFocus()
        else:
            self.set_window(seconds)

    def set_window(self, seconds: float) -> None:
        if self.playback_bar.playback:
            self.waveform.window_override = seconds
        else:
            self.settings.set("waveform", window_seconds=float(seconds))
        if self.waveform.paused and self.waveform.range:
            end = self.waveform.range[1]
            self.waveform.range = (end - seconds, end)
        self.sync()
        self.waveform.refresh()

    def _pause(self, on: bool) -> None:
        self.pause.setText("Resume" if on else "Pause")
        self.waveform.set_paused(on)
        self.waveform.refresh()

    def _amplitude(self, factor: float) -> None:
        peaks = [t.peak for t in self.waveform._data.values() if t is not None]
        cfg = self.settings.section("waveform")
        current = max(peaks) * 1.15 if cfg["autoscale"] and peaks else cfg["manual_amplitude"]
        self.settings.set("waveform", autoscale=False, manual_amplitude=max(current * factor, 1e-12))
        if self.waveform.paused:
            for plot in self.waveform._plots.values():
                low, high = plot["item"].viewRange()[1]
                centre, half = (low + high) / 2, (high - low) / 2 * factor
                plot["item"].setYRange(centre - half, centre + half, padding=0)
        self.sync()

    def _channel_menu(self) -> None:
        self.menu.clear()
        hidden = {c.strip().upper() for c in self.settings.get("waveform", "hidden_channels").split(",") if c.strip()}
        names = sorted({c.split(".")[-1] for c in self.waveform.buffer.channels()} | hidden)
        if not names:
            self.menu.addAction("No channels received yet").setEnabled(False)
        for name in names:
            action = self.menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name not in hidden)
            action.toggled.connect(lambda on, n=name: self.settings.set(
                "waveform", hidden_channels=",".join(sorted(hidden - {n} if on else hidden | {n}))))

    def _codes(self) -> list[str]:
        return sorted({c.split(".")[-1] for c in self.waveform.buffer.channels()})

    def _color_menu(self) -> None:
        menu = self.color_menu
        menu.clear()
        colors = channel_colors(self.settings.get("waveform", "colors"))
        codes = self._codes()
        for code in codes:
            action = menu.addAction(self._swatch(colors.get(code, DEFAULT_COLOR)), f"{code} trace…")
            action.triggered.connect(lambda _=False, c=code: self.choose_trace_color([c]))
        every = sorted(set(codes) | set(colors))
        menu.addAction("All traces, one color…").triggered.connect(
            lambda _=False: self.choose_trace_color(every))
        presets = menu.addMenu("All traces, preset")
        for name, color in TRACE_COLORS:
            presets.addAction(self._swatch(color), name).triggered.connect(
                lambda _=False, v=color: self.set_trace_color(every, v))
        menu.addSeparator()
        background = self.settings.get("waveform", "background")
        menu.addAction(self._swatch(background), "Background…").triggered.connect(
            lambda _=False: self.choose_background())
        menu.addAction("Reset colors").triggered.connect(lambda _=False: self.reset_colors())

    @staticmethod
    def _swatch(color: str) -> QIcon:
        pixmap = QPixmap(14, 14)
        pixmap.fill(QColor(color))
        return QIcon(pixmap)

    def choose_trace_color(self, codes: list[str]) -> None:
        current = channel_colors(self.settings.get("waveform", "colors")).get(codes[0] if codes else "",
                                                                              DEFAULT_COLOR)
        color = QColorDialog.getColor(QColor(current), self, "Trace color")
        if color.isValid():
            self.set_trace_color(codes, color.name())

    def set_trace_color(self, codes: list[str], color: str) -> None:
        self.settings.set("waveform", colors=with_channel_color(
            self.settings.get("waveform", "colors"), codes, color))
        self.waveform.refresh()

    def choose_background(self) -> None:
        color = QColorDialog.getColor(QColor(self.settings.get("waveform", "background")), self,
                                      "Waveform background")
        if color.isValid():
            self.set_background(color.name())

    def set_background(self, color: str) -> None:
        self.settings.set("waveform", background=color)
        self.spectrogram.plot.setBackground(color)
        self.waveform.refresh()

    def reset_colors(self) -> None:
        defaults = {f.key: f.default for f in SCHEMA["waveform"][1]}
        self.settings.set("waveform", colors=defaults["colors"])
        self.set_background(defaults["background"])

    def _toggle_map(self, on: bool) -> None:
        self.map.setVisible(on)

    def _spectrum(self, t0: float, t1: float) -> None:
        # The STFT is heavier than drawing the trace: at most a few times a second.
        if not self.spectrogram.isVisible():
            return
        cfg = self.settings.section("spectrogram")
        key = (round(t0 * 4), round(t1 * 4), tuple(cfg.values()), self.waveform.buffer.revision,
               tuple(self.waveform.visible_channels()))
        if key != self._last_spectrum:
            self._last_spectrum = key
            self.spectrogram.refresh(t0, t1, self.waveform.visible_channels())

    # ---- live / replay -----------------------------------------------------
    def _use_live(self) -> None:
        """Point the live displays at the chosen station."""
        buffer, network = self.controller.live_source()
        self.waveform.set_source(buffer, network=network)
        levels = StationLevels(self.controller.repos.preferences, self.settings,
                               self.controller.main_station) if network else None
        self.spectrogram.set_source(buffer, network, levels)
    def show_recording(self, buffer, playback, focus: str = "waveform") -> None:
        self.pause.setChecked(False)
        self.waveform.set_source(buffer, lambda: playback.position)
        self.waveform.window_override = max(1.0, playback.end - playback.start)
        self.spectrogram.set_source(buffer)
        playback.seek(playback.end)
        self.playback_bar.set_playback(playback)
        self._split(focus)
        self.refresh_events()
        self.sync()
        self.waveform.refresh()

    def show_live(self) -> None:
        self.pause.setChecked(False)
        self._use_live()
        self.playback_bar.set_playback(None)
        self.refresh_events()
        self.sync()
        self.waveform.refresh()
