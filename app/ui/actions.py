"""Operations on stored events and recordings shared by several pages."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QLabel, QMessageBox, QVBoxLayout)

from app.drum.playback_controller import PlaybackController
from app.models.waveform import merge_segments
from app.recording.csv_exporter import export_csv
from app.recording.library import load_recording, to_buffer
from app.recording.miniseed_exporter import write_miniseed
from app.recording.sac_exporter import export_sac
from app.ui.widgets import Background, error
from app.utilities.time_utils import iso


class ExportDialog(QDialog):
    """Choose format, channels and a time range."""

    def __init__(self, segments, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export waveform data")
        self.segments = segments
        self.start = min(s.start for s in segments)
        self.end = max(s.end for s in segments)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Available: {iso(self.start)} to {iso(self.end)}"))
        form = QFormLayout()
        self.format = QComboBox()
        for text, key in (("SAC (one file per channel)", "sac"), ("miniSEED", "mseed"), ("CSV", "csv")):
            self.format.addItem(text, key)
        form.addRow("Format", self.format)
        length = self.end - self.start
        self.first = QDoubleSpinBox()
        self.last = QDoubleSpinBox()
        for box, value in ((self.first, 0.0), (self.last, length)):
            box.setRange(0, length)
            box.setDecimals(2)
            box.setSuffix(" s")
            box.setValue(value)
        self.range_label = QLabel()
        self.first.valueChanged.connect(self._label)
        self.last.valueChanged.connect(self._label)
        form.addRow("From (offset)", self.first)
        form.addRow("To (offset)", self.last)
        form.addRow("Selected", self.range_label)
        layout.addLayout(form)
        self.boxes = {}
        for nslc in sorted({s.nslc for s in segments}):
            box = QCheckBox(nslc)
            box.setChecked(True)
            self.boxes[nslc] = box
            layout.addWidget(box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._label()

    def _label(self):
        self.range_label.setText(f"{iso(self.start + self.first.value())} – {iso(self.start + self.last.value())}")

    def selection(self):
        t0 = self.start + self.first.value()
        t1 = self.start + self.last.value()
        if abs(self.last.value() - (self.end - self.start)) < 0.006:
            t1 = self.end + 1.0
        chosen = [s.slice_time(t0, t1) for s in self.segments if self.boxes[s.nslc].isChecked()]
        return merge_segments([s for s in chosen if s.npts])


class Actions(QObject):
    open_view = Signal(str, object, object)   # "waveform"|"spectrogram"|"drum"|"audio", segments, playback
    status = Signal(str)

    def __init__(self, controller, window):
        super().__init__(window)
        self.controller = controller
        self.window = window
        self.worker = Background(self)

    def load(self, path: str, callback) -> None:
        """Read a recording off the UI thread."""
        if not path:
            error(self.window, "No recording is stored for this item.")
            return

        def done(segments, problem):
            if problem or not segments:
                error(self.window, f"The recording could not be loaded: {problem or 'it is empty'}")
            else:
                callback(segments)

        self.status.emit("Loading recording…")
        self.worker.run(lambda: load_recording(path), done)

    def open(self, path: str, view: str) -> None:
        def show(segments):
            playback = None
            if view != "audio":
                buffer = to_buffer(segments)
                t0, t1 = buffer.bounds()
                playback = PlaybackController(t0, t1)
                self.open_view.emit(view, buffer, playback)
            else:
                self.open_view.emit(view, segments, None)

        self.load(path, show)

    def export(self, segments, event: dict | None = None) -> None:
        if not segments:
            error(self.window, "There is no data to export.")
            return
        dialog = ExportDialog(segments, self.window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        chosen = dialog.selection()
        if not chosen:
            error(self.window, "The selection contains no data.")
            return
        kind = dialog.format.currentData()
        if kind == "sac":
            target = QFileDialog.getExistingDirectory(self.window, "Folder for SAC files")
        else:
            suffix = "mseed" if kind == "mseed" else "csv"
            target, _ = QFileDialog.getSaveFileName(self.window, "Export", f"waveform.{suffix}",
                                                    f"{suffix.upper()} (*.{suffix})")
        if not target:
            return
        station = self.controller.station()
        meta = {"latitude": station.latitude, "longitude": station.longitude, "elevation_m": station.elevation_m}
        sensitivities = {s.channel: self.controller.sensitivity(s.channel) for s in chosen}

        def work():
            if kind == "sac":
                return export_sac(chosen, Path(target), station=meta, event=event, sensitivities=sensitivities)
            if kind == "mseed":
                return [write_miniseed(Path(target), chosen)]
            return [export_csv(chosen, Path(target))]

        def done(paths, problem):
            if problem:
                error(self.window, f"Export failed: {problem}")
            else:
                QMessageBox.information(self.window, "Export complete",
                                        "Written:\n" + "\n".join(str(p) for p in paths))

        self.worker.run(work, done)

    def event_metadata(self, event_id: int) -> dict | None:
        matches = self.controller.repos.associations.for_event(event_id)
        found = self.controller.repos.usgs.get(matches[0]["usgs_id"]) if matches else None
        if not found:
            return None
        return {"id": found.id, "origin_time": found.time, "latitude": found.latitude,
                "longitude": found.longitude, "depth_km": found.depth_km, "magnitude": found.magnitude,
                "confirmed": False}
