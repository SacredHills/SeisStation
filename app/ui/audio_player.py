"""Seismic sonification player."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QFormLayout, QLabel, QSlider, QVBoxLayout, QWidget

from app.app_config import SCHEMA
from app.audio.audio_player import AudioPlayer
from app.audio.sonification import slow_factor, sonify
from app.audio.wav_exporter import write_wav
from app.processing.resampling import minmax_envelope
from app.recording.sac_importer import load_files
from app.ui.widgets import Background, SettingEditor, button, error, row
from app.utilities.time_utils import iso

DISCLAIMER = ("Sonification: recorded ground-motion data played faster so that it becomes audible. "
              "This is not a microphone recording of an earthquake.")


class AudioPage(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.settings = controller.settings
        self.segments: list = []
        self.samples: np.ndarray | None = None
        self.rate = 44100
        self._generation = 0
        self.worker = Background(self)
        self.player = AudioPlayer(self)
        self.player.position_changed.connect(self._position)
        self.player.state_changed.connect(lambda s: self.play_button.setText("Pause" if s == "playing" else "Play"))
        notice = QLabel(DISCLAIMER)
        notice.setWordWrap(True)
        self.source = QLabel("No data loaded. Load a SAC file or choose “Audio” on an event or recording.")
        self.source.setWordWrap(True)
        self.channel = QComboBox()
        self.channel.activated.connect(lambda _: self.invalidate())
        form = QFormLayout()
        form.addRow("Channel", self.channel)
        for field in SCHEMA["audio"][1]:
            form.addRow(field.label, SettingEditor(self.settings, "audio", field))
        self.plot = pg.PlotWidget()
        self.plot.setBackground("#0b0e14")
        self.plot.setLabel("bottom", "Audio time", units="s")
        self.plot.setMouseEnabled(y=False)
        self.plot.setMenuEnabled(False)
        self.curve = self.plot.plot(pen=pg.mkPen("#5aa9ff"))
        self.marker = pg.InfiniteLine(0, angle=90, pen=pg.mkPen("#ffffff", width=1.5))
        self.plot.addItem(self.marker)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.sliderReleased.connect(lambda: self.seek(self.slider.value() / 1000))
        self.play_button = button("Play", self.toggle, primary=True)
        self.info = QLabel()
        self.info.setObjectName("dim")
        layout = QVBoxLayout(self)
        layout.addWidget(notice)
        layout.addLayout(row(button("Load SAC / miniSEED file…", self.load_file)))
        layout.addWidget(self.source)
        layout.addLayout(form)
        layout.addWidget(self.plot, 1)
        layout.addWidget(self.slider)
        layout.addLayout(row(self.play_button, button("Stop", self.player.stop),
                             button("Export WAV…", self.export), self.info))

    def load_file(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Load waveform files", "",
                                                "Waveform files (*.sac *.SAC *.mseed);;All files (*)")
        if not paths:
            return

        def done(segments, problem):
            if problem:
                error(self, f"Could not load: {problem}")
            else:
                self.load(segments, ", ".join(Path(p).name for p in paths))

        self.worker.run(lambda: load_files(paths), done)

    def load(self, segments, label: str = "") -> None:
        self.player.stop()
        self.segments = segments
        names = sorted({s.nslc for s in segments})
        self.channel.clear()
        self.channel.addItems(names)
        preferred = next((n for n in names if n.endswith("HZ")), names[0] if names else "")
        self.channel.setCurrentText(preferred)
        start, end = min(s.start for s in segments), max(s.end for s in segments)
        simulated = any(s.simulated or s.nslc.startswith("XX.SIMUL") for s in segments)
        self.source.setText(("SIMULATION data · " if simulated else "") +
                            f"{label} {iso(start)} – {iso(end)} ({end - start:.1f} s of ground motion)")
        self.invalidate()

    def invalidate(self) -> None:
        """Settings or channel changed: audio must be generated again."""
        self.player.stop()
        self.samples = None
        self._generation += 1
        if self.segments:
            self.generate()
        else:
            self.curve.setData([], [])

    def generate(self, then=None) -> None:
        channel = self.channel.currentText()
        chosen = [s for s in self.segments if s.nslc == channel]
        cfg = self.settings.section("audio")
        generation = self._generation
        slow = slow_factor(cfg["playback_rate"], cfg["sample_rate"])
        self.info.setText("Generating audio…")

        def work():
            return sonify(chosen, cfg["speed"], cfg["pitch"], cfg["gain"], cfg["sample_rate"], slow)

        def done(samples, problem):
            if generation != self._generation:
                return
            if problem:
                self.info.setText(f"Cannot create audio: {problem}")
                self.curve.setData([], [])
                return
            self.samples, self.rate = samples, cfg["sample_rate"]
            self.player.load(samples, self.rate)
            self.player.loop = cfg["loop"]
            times = np.arange(len(samples)) / self.rate
            self.curve.setData(*minmax_envelope(times, samples, 3000))
            text = f"{self.player.duration:.2f} s of audio at {cfg['speed']:g}× time compression"
            if slow > 1:
                text += f", then {slow:.3g}× slower and lower ({cfg['playback_rate']} samples/s)"
            self.info.setText(text)
            if then:
                then()

        self.worker.run(work, done)

    def settings_changed(self, section: str, keys: list[str]) -> None:
        if section != "audio":
            return
        if keys == ["loop"]:
            self.player.loop = self.settings.get("audio", "loop")
        else:
            self.invalidate()

    def toggle(self):
        if self.player.state == "playing":
            self.player.pause()
        elif self.samples is None:
            error(self, "Load data first.")
        elif not self.player.play():
            error(self, self.player.error or "Playback failed.")

    def seek(self, fraction: float):
        if self.samples is not None:
            self.player.seek(fraction)

    def _position(self, fraction: float):
        self.marker.setPos(fraction * self.player.duration)
        if not self.slider.isSliderDown():
            self.slider.setValue(round(fraction * 1000))

    def export(self):
        if self.samples is None:
            error(self, "Load data first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export WAV", "sonification.wav", "WAV audio (*.wav)")
        if path:
            try:
                write_wav(Path(path), self.samples, self.rate)
            except OSError as exc:
                error(self, f"Could not write the file: {exc}")
