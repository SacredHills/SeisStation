"""A compact copy of the mechanical drum for the digital screen."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QVBoxLayout, QWidget

from app.drum.drum_controller import DrumController
from app.drum.drum_renderer import create_renderer
from app.ui.widgets import button, row

VIEW_NAMES = (("Front", "front"), ("Perspective", "perspective"), ("Side", "side"), ("Close-up", "closeup"))


class DrumPanel(QWidget):
    """Shows the drum above the waveform, following the digital screen's data (live or replay).

    It uses the same paper layout and settings as the Mechanical Drum page. Its camera view and
    needle centering are its own.
    """

    def __init__(self, mode, digital, parent=None):
        super().__init__(parent)
        self.mode, self.digital = mode, digital      # DrumMode and DigitalMode
        self.settings = mode.settings
        self.renderer = None
        self._creating = False
        self._replay = None                          # (key, controller) when not sharing the drum page's
        self.state = None

        self.view = QComboBox()
        for text, key in VIEW_NAMES:
            self.view.addItem(text, key)
        self.view.activated.connect(lambda _: self.settings.set("drum", panel_view=self.view.currentData()))
        self.follow = QCheckBox("Keep needle centered")
        self.follow.toggled.connect(lambda on: self.settings.set("drum", panel_follow=on))
        self.rotate = button("Rotate drum", lambda on: self.settings.set("drum", panel_rotated=on), checkable=True,
                             tip="Turn the drum a quarter turn, so that the trace runs left to right")
        self.status = QLabel()
        self.status.setObjectName("dim")
        self.holder = QWidget()
        self.holder_layout = QVBoxLayout(self.holder)
        self.holder_layout.setContentsMargins(0, 0, 0, 0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(row(QLabel("Drum"), self.view, self.follow, self.rotate,
                             button("Reset camera", self.reset_camera), self.status))
        layout.addWidget(self.holder, 1)
        self.timer = QTimer(self, interval=33, timeout=self.tick)
        self.sync()

    def sync(self) -> None:
        self.view.setCurrentIndex(self.view.findData(self.settings.get("drum", "panel_view")))
        self.follow.blockSignals(True)
        self.follow.setChecked(self.settings.get("drum", "panel_follow"))
        self.follow.blockSignals(False)
        self.rotate.blockSignals(True)
        self.rotate.setChecked(self.settings.get("drum", "panel_rotated"))
        self.rotate.blockSignals(False)

    def settings_changed(self, keys: list[str]) -> None:
        self.sync()
        if "renderer" in keys and self.renderer is not None:
            self.holder_layout.removeWidget(self.renderer)
            self.renderer.deleteLater()
            self.renderer = None
        if self.renderer is not None:
            if "panel_view" in keys:
                self.renderer.set_view(self.settings.get("drum", "panel_view"))
            if "panel_rotated" in keys:
                self.renderer.set_rotated(self.settings.get("drum", "panel_rotated"))
            if "panel_follow" in keys:
                self.renderer.set_follow(self.settings.get("drum", "panel_follow"))

    def reset_camera(self) -> None:
        self.settings.set("drum", panel_follow=False)
        if self.renderer:
            self.renderer.reset_camera()

    def _ensure_renderer(self) -> None:
        if self.renderer is not None or self._creating:
            return
        # Adding a Qt Quick widget can re-create the native window, which re-enters showEvent.
        self._creating = True
        try:
            self.renderer, notice = create_renderer(self.settings.get("drum", "renderer"), self.holder)
        finally:
            self._creating = False
        self.renderer.setMinimumSize(240, 140)
        self.renderer.setToolTip(notice or "Drag to turn or move · scroll to zoom")
        self.holder_layout.addWidget(self.renderer)
        self.renderer.set_fill(True)
        self.renderer.set_rotated(self.settings.get("drum", "panel_rotated"))
        self.renderer.set_view(self.settings.get("drum", "panel_view"))
        self.renderer.set_follow(self.settings.get("drum", "panel_follow"))

    def source(self) -> DrumController:
        """The drum model matching what the digital screen shows."""
        shared = self.mode.drum
        playback = self.digital.playback_bar.playback
        if playback is None and shared.playback is None:
            self._replay = None
            return shared
        buffer = self.digital.waveform.buffer
        network = self.digital.waveform.network
        key = (buffer, playback, shared.drum, shared.base_profile)    # any change needs fresh paper
        if self._replay is None or any(a is not b for a, b in zip(self._replay[0], key)):
            controller = DrumController(buffer, shared.drum, shared.base_profile)
            controller.set_source(buffer, playback, network)
            self._replay = (key, controller)
        return self._replay[1]

    def tick(self) -> None:
        self._ensure_renderer()
        if self.renderer is None or self.digital.pause.isChecked():
            return
        drum = self.source()
        self.state = drum.update()
        self.renderer.show_state(drum, self.state)
        if not self.state.channel:
            text = "no data"
        else:
            text = f"{self.state.channel} · {'replay' if drum.playback else 'live'}"
        if self.state.channel.startswith("XX.SIMUL"):
            text = "SIMULATION · " + text
        self.status.setText(text)

    def showEvent(self, event):
        super().showEvent(event)
        self._ensure_renderer()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()
