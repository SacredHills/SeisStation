"""Mechanical drum view: renderer plus the controls used while watching it."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QLabel, QScrollArea,
                               QSplitter, QVBoxLayout, QWidget)

from app.app_config import SCHEMA
from app.drum.drum_calibration import display_gain, mm_per_count
from app.drum.drum_controller import DrumController
from app.drum.drum_renderer import create_renderer
from app.ui.widgets import PlaybackBar, SettingEditor, button, row
from app.utilities.time_utils import iso

LIVE_ONLY = {"view", "renderer", "playback_speed", "follow_needle", "digital_panel", "panel_view",
             "panel_follow", "rotated", "panel_rotated"}     # changes that keep the paper


class DrumMode(QWidget):
    def __init__(self, controller, open_calibration, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.settings = controller.settings
        self.drum = DrumController(controller.buffer, self.settings.section("drum"), controller.calibration())
        buffer, network = controller.live_source()
        self.drum.set_source(buffer, network=network)
        self.renderer = None
        self._creating = False
        self.notice = ""
        self.editors: dict[str, SettingEditor] = {}
        self.state = None

        self.channel = QComboBox()
        self.channel.activated.connect(lambda _: self.settings.set("drum", channel=self.channel.currentData()))
        self.view = QComboBox()
        for text, key in (("Perspective", "perspective"), ("Front", "front"), ("Side", "side"),
                          ("Close-up", "closeup")):
            self.view.addItem(text, key)
        self.view.setCurrentIndex(self.view.findData(self.settings.get("drum", "view")))
        self.view.activated.connect(self._view_changed)
        self.follow = QCheckBox("Keep needle centered")
        self.follow.setChecked(self.settings.get("drum", "follow_needle"))
        self.follow.toggled.connect(lambda on: self.settings.set("drum", follow_needle=on))
        self.rotate = button("Rotate drum", lambda on: self.settings.set("drum", rotated=on), checkable=True,
                             tip="Turn the drum a quarter turn, so that the trace runs left to right")
        self.rotate.setChecked(self.settings.get("drum", "rotated"))
        self.playback_bar = PlaybackBar(self.show_live)
        self.status = QLabel()
        self.status.setObjectName("dim")
        self.status.setWordWrap(True)
        self.notice_label = QLabel()
        self.notice_label.setWordWrap(True)
        self.notice_label.hide()

        self.holder = QWidget()
        self.holder_layout = QVBoxLayout(self.holder)
        self.holder_layout.setContentsMargins(0, 0, 0, 0)
        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(row(QLabel("Channel"), self.channel, QLabel("View"), self.view,
                             button("Calibration…", open_calibration)))
        self.mouse_hint = mouse = QLabel("Drag: turn · Right-drag or Shift-drag: move · Wheel: zoom")
        mouse.setObjectName("dim")
        mouse.setWordWrap(True)
        column.addLayout(row(button("Center needle", self.center_needle), self.follow, self.rotate,
                             button("Reset camera", self.reset_camera), mouse))
        column.addWidget(self.notice_label)
        column.addWidget(self.playback_bar)
        column.addWidget(self.holder, 1)
        column.addWidget(self.status)

        panel = QWidget()
        panel_layout = QVBoxLayout(panel)
        fields = {f.key: f for f in SCHEMA["drum"][1]}
        self.time_scale = QDoubleSpinBox()
        self.time_scale.setRange(1, 60000)
        self.time_scale.setSuffix(" s / rev")
        self.time_scale.setKeyboardTracking(False)
        self.time_scale.valueChanged.connect(lambda s: self.settings.set("drum", rpm=60.0 / s))
        self.needle = QDoubleSpinBox()
        self.needle.setRange(0.001, 1000)
        self.needle.setDecimals(3)
        self.needle.setKeyboardTracking(False)
        self.needle.valueChanged.connect(self._needle)
        groups = (("Motion", ("rpm", "@time", "advance_mm", "chart_mode", "rotation", "sheet_start", "playback_speed")),
                  ("Stylus (display)", ("amplitude_gain", "@needle", "zero_adjust_mm", "full_travel",
                                        "max_deflection_mm", "damping")),
                  ("Paper", ("grid_minor_seconds", "grid_major_seconds", "grid_axial_mm", "trace_px",
                             "trace_color")),
                  ("Renderer", ("renderer",)))
        for title, keys in groups:
            box = QGroupBox(title)
            form = QFormLayout(box)
            for key in keys:
                if key == "@time":
                    form.addRow("Recording time scale", self.time_scale)
                elif key == "@needle":
                    form.addRow("Needle sensitivity", self.needle)
                else:
                    editor = SettingEditor(self.settings, "drum", fields[key])
                    self.editors[key] = editor
                    form.addRow(fields[key].label.replace(" (revolutions per minute)", " (rpm)"), editor)
            panel_layout.addWidget(box)
        note = QLabel("Amplitude gain and needle sensitivity change only how large the trace is drawn. "
                      "They are not a calibration.")
        note.setWordWrap(True)
        note.setObjectName("dim")
        panel_layout.addWidget(note)
        panel_layout.addWidget(button("Restore drum defaults", lambda: self.settings.restore_defaults("drum")))
        panel_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(max(390, panel.minimumSizeHint().width() + 24))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([1000, 350])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(splitter)
        self.timer = QTimer(self, interval=33, timeout=self.tick)
        self.sync()

    def _ensure_renderer(self) -> None:
        if self.renderer is not None or self._creating:
            return
        # Adding a Qt Quick widget can re-create the native window, which re-enters showEvent.
        self._creating = True
        try:
            self.renderer, self.notice = create_renderer(self.settings.get("drum", "renderer"), self.holder)
        finally:
            self._creating = False
        self.holder_layout.addWidget(self.renderer)
        self.renderer.set_rotated(self.settings.get("drum", "rotated"))
        self.renderer.set_view(self.settings.get("drum", "view"))
        self.renderer.set_follow(self.settings.get("drum", "follow_needle"))
        self.mouse_hint.setText("Drag: turn · Right-drag or Shift-drag: move · Wheel: zoom"
                                if self.renderer.is_3d else "Drag: move · Wheel: zoom")
        self.notice_label.setText(self.notice)
        self.notice_label.setVisible(bool(self.notice))

    def _replace_renderer(self) -> None:
        if self.renderer is not None:
            self.holder_layout.removeWidget(self.renderer)
            self.renderer.deleteLater()
            self.renderer = None
        if self.isVisible():
            self._ensure_renderer()

    def settings_changed(self, section: str, keys: list[str]) -> None:
        if section != "drum":
            return
        if set(keys) - LIVE_ONLY:
            self.reconfigure()
        if "renderer" in keys:
            self._replace_renderer()
        if "view" in keys and self.renderer:
            self.view.setCurrentIndex(self.view.findData(self.settings.get("drum", "view")))
            self.renderer.set_view(self.settings.get("drum", "view"))
        if "follow_needle" in keys:
            follow = self.settings.get("drum", "follow_needle")
            self.follow.blockSignals(True)
            self.follow.setChecked(follow)
            self.follow.blockSignals(False)
            if self.renderer:
                self.renderer.set_follow(follow)
        if "rotated" in keys:
            rotated = self.settings.get("drum", "rotated")
            self.rotate.blockSignals(True)
            self.rotate.setChecked(rotated)
            self.rotate.blockSignals(False)
            if self.renderer:
                self.renderer.set_rotated(rotated)
        if "playback_speed" in keys and self.playback_bar.playback:
            self.playback_bar.playback.set_speed(self.settings.get("drum", "playback_speed"))
            self.playback_bar.set_playback(self.playback_bar.playback)
        self.sync()

    def reconfigure(self) -> None:
        self.drum.configure(self.settings.section("drum"), self.controller.calibration())
        self.sync()

    def sync(self) -> None:
        for editor in self.editors.values():
            editor.refresh()
        for widget, value in ((self.time_scale, 60.0 / self.settings.get("drum", "rpm")),
                              (self.needle, self.controller.calibration().needle_sensitivity)):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)

    def center_needle(self) -> None:
        self.settings.set("drum", follow_needle=True)
        if self.renderer:
            self.renderer.center_needle()

    def reset_camera(self) -> None:
        self.settings.set("drum", follow_needle=False)
        if self.renderer:
            self.renderer.reset_camera()

    def _needle(self, value: float) -> None:
        profile = self.controller.calibration()
        profile.needle_sensitivity = value
        self.controller.repos.calibrations.save_profile(profile)
        self.reconfigure()

    def _view_changed(self, _) -> None:
        self.settings.set("drum", view=self.view.currentData())
        if self.renderer:
            self.renderer.set_view(self.view.currentData())

    def _channels(self) -> None:
        names = self.drum.buffer.channels()
        wanted = "" if self.drum.network else self.settings.get("drum", "channel")
        items = [("Automatic", "")] + [(n, n) for n in names]
        if wanted and wanted not in names:
            items.append((wanted, wanted))
        if [self.channel.itemData(i) for i in range(self.channel.count())] != [d for _, d in items]:
            self.channel.clear()
            for text, data in items:
                self.channel.addItem(text, data)
        self.channel.setEnabled(not self.drum.network)      # a network station streams one channel
        if not self.channel.view().isVisible():
            self.channel.setCurrentIndex(self.channel.findData("" if self.drum.network else wanted))

    def tick(self) -> None:
        self._ensure_renderer()
        if self.renderer is None:
            return
        self._channels()
        self.state = state = self.drum.update()
        self.renderer.show_state(self.drum, state)
        profile = self.drum.profile
        if self.drum.network:
            scale = f"raw counts, automatic size {mm_per_count(profile):.3g} mm/count"
        elif profile.input_units == "counts":
            scale = f"raw counts, {mm_per_count(profile):g} mm/count"
        else:
            scale = f"calibrated {profile.physical_units}, {profile.mm_per_unit:g} mm per {profile.physical_units}"
        if not state.channel:
            text = "No data. The drum turns with the clock; the stylus writes when data arrive."
        else:
            text = (f"{state.channel} · {iso(state.time)} · {'writing' if state.pose.writing else 'pen lifted (no data)'}"
                    f" · {scale} · display gain ×{display_gain(profile, self.drum.drum):g}"
                    f" · {self.drum.geometry.period:g} s per revolution")
        if state.channel.startswith("XX.SIMUL"):
            text = "SIMULATION · " + text
        geometry = self.drum.geometry
        speed = geometry.advance_mm * 60 / geometry.period
        across = int((state.time - geometry.sheet_start(geometry.sheet_of(state.time))) / geometry.sheet_seconds * 100)
        text += f" · needle {across}% across the sheet, moving {speed:.3g} mm per minute"
        self.status.setText(text)

    def showEvent(self, event):
        super().showEvent(event)
        self._ensure_renderer()
        self.sync()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def show_recording(self, buffer, playback) -> None:
        playback.set_speed(self.settings.get("drum", "playback_speed"))
        playback.seek(playback.start)
        self.drum.set_source(buffer, playback)
        self.playback_bar.set_playback(playback)
        playback.play()

    def show_live(self) -> None:
        buffer, network = self.controller.live_source()
        self.drum.set_source(buffer, network=network)
        self.playback_bar.set_playback(None)
