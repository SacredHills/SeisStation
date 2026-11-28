"""Recordings page: manual recording, library, import and export."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QFileDialog, QLabel, QTextBrowser, QVBoxLayout,
                               QWidget)

from app.models.recording import Recording
from app.recording.sac_importer import load_files, sac_headers
from app.ui.widgets import SortItem, Table, button, confirm, error, row
from app.utilities.time_utils import display


class RecordingsPage(QWidget):
    def __init__(self, controller, actions, toggle_manual, parent=None):
        super().__init__(parent)
        self.controller, self.actions = controller, actions
        self.record_button = button("Start manual recording", toggle_manual, primary=True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.minutes = QDoubleSpinBox()
        self.minutes.setRange(0.1, 1440)
        self.minutes.setValue(10)
        self.minutes.setSuffix(" min")
        self.table = Table(["Start", "Type", "Duration (s)", "Channels", "Status", "Location"])
        self.table.doubleClicked.connect(lambda _: self._view("waveform"))
        layout = QVBoxLayout(self)
        layout.addLayout(row(self.record_button, 16, QLabel("Export the last"), self.minutes,
                             button("from the live buffer…", self.export_live)))
        layout.addWidget(self.status)
        layout.addWidget(self.table, 1)
        layout.addLayout(row(
            button("Waveform", lambda: self._view("waveform")),
            button("Spectrogram", lambda: self._view("spectrogram")),
            button("Drum replay", lambda: self._view("drum")), button("Audio", lambda: self._view("audio")),
            button("Export…", self.export), button("Inspect SAC headers…", self.headers),
            button("Import files…", self.import_files), button("Open folder", self.open_folder),
            button("Delete…", self.delete)))
        self._records: dict = {}
        self.timer = QTimer(self, interval=1000, timeout=self.update_status)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def update_status(self):
        state = self.controller.recorder.status()
        self.record_button.setText("Stop manual recording" if self.controller.manual_recording
                                   else "Start manual recording")
        text = (f"Continuous recording {'on' if state['continuous'] else 'off'} · manual "
                f"{'RECORDING' if state['manual'] else 'idle'} · {state['events']} event recording(s) active · "
                f"folder {self.controller.recorder.root}")
        if state["error"]:
            text += f"\n⚠ {state['error']}"
        self.status.setText(text)

    def refresh(self):
        records = self.controller.repos.recordings.all()
        self._records = {r.id: r for r in records}
        rows = []
        for r in records:
            duration = None if r.end is None else r.end - r.start
            rows.append([
                SortItem(("[SIM] " if r.simulated else "") + display(r.start), r.start, r.id), SortItem(r.kind),
                SortItem("…" if duration is None else f"{duration:.1f}", duration or 0.0),
                SortItem(", ".join(c.split(".")[-1] for c in r.channels)), SortItem(r.status), SortItem(r.path)])
        self.table.fill(rows)
        self.update_status()

    def _selected(self) -> Recording | None:
        record = self._records.get(self.table.selected())
        if not record:
            error(self, "Select a recording first.")
        return record

    def _view(self, view):
        record = self._selected()
        if record:
            self.actions.open(record.path, view)

    def export(self):
        record = self._selected()
        if record:
            event = self.actions.event_metadata(record.event_id) if record.event_id else None
            self.actions.load(record.path, lambda s: self.actions.export(s, event))

    def export_live(self):
        bounds = self.controller.buffer.bounds()
        if not bounds:
            error(self, "The live buffer is empty.")
            return
        self.actions.export(self.controller.buffer.snapshot(bounds[1] - 60 * self.minutes.value()))

    def headers(self):
        record = self._records.get(self.table.selected())
        start = record.path if record else str(self.controller.recorder.root)
        path, _ = QFileDialog.getOpenFileName(self, "Inspect SAC file", start, "SAC files (*.sac *.SAC)")
        if not path:
            return
        try:
            headers = sac_headers(Path(path))
        except (ValueError, OSError) as exc:
            error(self, f"Not a readable SAC file: {exc}")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(Path(path).name)
        dialog.resize(480, 600)
        text = QTextBrowser()
        text.setPlainText("\n".join(f"{k:10} {v}" for k, v in headers.items()))
        text.setStyleSheet("font-family: monospace;")
        QVBoxLayout(dialog).addWidget(text)
        dialog.exec()

    def import_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import waveform files", "",
                                                "Waveform files (*.sac *.SAC *.mseed *.miniseed);;All files (*)")
        problems = []
        for path in paths:
            try:
                segments = load_files([path])
                self.controller.repos.recordings.save(Recording(
                    None, "import", str(Path(path).resolve()), min(s.start for s in segments),
                    max(s.end for s in segments), sorted({s.nslc for s in segments}), "complete", None,
                    any(s.simulated for s in segments)))
            except Exception as exc:   # ObsPy raises many different types
                problems.append(f"{Path(path).name}: {exc}")
        self.refresh()
        if problems:
            error(self, "Some files could not be imported:\n" + "\n".join(problems))

    def open_folder(self):
        record = self._records.get(self.table.selected())
        path = Path(record.path) if record else self.controller.recorder.root
        if path.is_file():
            path = path.parent
        if not record:
            path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def delete(self):
        record = self._selected()
        if not record:
            return
        imported = record.kind == "import"
        question = ("Remove this imported file from the list? The file itself is not deleted." if imported else
                    f"Delete this recording and its files?\n{record.path}\nThis cannot be undone.")
        if not confirm(self, question):
            return
        try:
            if imported:
                self.controller.repos.recordings.delete(record.id)
            else:
                self.controller.delete_recording(record)
        except (ValueError, OSError) as exc:
            error(self, str(exc))
        self.refresh()
