"""Raspberry Shake connection settings, tests and live diagnostics."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QDialog, QGroupBox, QLabel, QTextBrowser, QVBoxLayout

from app.acquisition import connection_test
from app.ui.general_settings import SectionPage
from app.ui.widgets import Background, button, row
from app.utilities.platform_utils import resource_root

try:
    import psutil
except ImportError:  # memory figure is then limited to the waveform buffer
    psutil = None


def diagnostics_text(controller) -> str:
    status = controller.acquisition.status()
    lines = [f"State: {status['state'].value if hasattr(status['state'], 'value') else status['state']}"
             f"  {status['message']}",
             f"Mode: {status['mode']}   active source: {status['active'] or '—'}   switches: {status['switches']}",
             f"Processing queue: {status['queue']}   backpressure events: {status['backpressure']}"]
    for name, info in status["sources"].items():
        lines.append("")
        state = info["state"].value if hasattr(info["state"], "value") else info["state"]
        lines.append(f"[{name}] {state}  {info['message']}")
        for key, value in info.items():
            if key in ("state", "message"):
                continue
            text = f"{value:.3f}" if isinstance(value, float) else str(value)
            lines.append(f"    {key.replace('_', ' ')}: {text}")
    lines.append("")
    for nslc in controller.buffer.channels():
        rate = controller.buffer.sample_rate(nslc)
        bounds = controller.buffer.bounds(nslc)
        lines.append(f"{nslc}: {rate:g} samples/s, {bounds[1] - bounds[0]:.0f} s buffered, "
                     f"{len(controller.buffer.gaps(nslc))} gaps")
    memory = f"Waveform buffer memory: {controller.buffer.nbytes / 1e6:.1f} MB"
    if psutil:
        memory += f"   application memory: {psutil.Process().memory_info().rss / 1e6:.0f} MB"
    lines.append(memory)
    recorder = controller.recorder.status()
    lines.append(f"Recording: continuous {'on' if recorder['continuous'] else 'off'}, "
                 f"{recorder['events']} event(s), queue {recorder['queue']}"
                 + (f"\nRecording problem: {recorder['error']}" if recorder["error"] else ""))
    return "\n".join(lines)


class ConnectionPage(SectionPage):
    section = "connection"
    intro = ("Choose how data arrive. UDP DATACAST must be enabled on the Shake and pointed at this computer; "
             "SeedLink connects from this computer to the Shake. See the setup guide.")

    def __init__(self, controller, connect, disconnect, parent=None):
        self._connect, self._disconnect = connect, disconnect
        super().__init__(controller, parent=parent)

    def extra(self):
        self.worker = Background(self)
        self.layout_.addLayout(row(button("Connect / apply", self._connect, primary=True),
                                   button("Disconnect", self._disconnect),
                                   button("Setup guide", self.guide)))
        test = QGroupBox("Connection test")
        layout = QVBoxLayout(test)
        self.kind = QComboBox()
        self.kind.addItem("SeedLink", "seedlink")
        self.kind.addItem("UDP DATACAST", "udp")
        self.result = QLabel("Tests the host and port entered above.")
        self.result.setWordWrap(True)
        layout.addLayout(row(self.kind, button("Test connection", self.test)))
        layout.addWidget(self.result)
        self.layout_.addWidget(test)
        diagnostics = QGroupBox("Live diagnostics")
        box = QVBoxLayout(diagnostics)
        self.diagnostics = QLabel()
        self.diagnostics.setStyleSheet("font-family: monospace;")
        self.diagnostics.setWordWrap(True)
        box.addWidget(self.diagnostics)
        self.layout_.addWidget(diagnostics)
        self.timer = QTimer(self, interval=1000, timeout=self.update_diagnostics)

    def showEvent(self, event):
        super().showEvent(event)
        self.update_diagnostics()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def update_diagnostics(self):
        self.diagnostics.setText(diagnostics_text(self.controller))

    def test(self):
        cfg = self.settings.section("connection")
        kind = self.kind.currentData()
        status = self.controller.acquisition.status()
        if kind == "udp" and "udp" in status["sources"]:
            info = status["sources"]["udp"]
            state = info["state"].value if hasattr(info["state"], "value") else info["state"]
            self.result.setText(f"The UDP port is already in use by the live connection. State: {state}. "
                                f"{info['message']}")
            return
        self.result.setText("Testing…")
        if kind == "seedlink":
            work = lambda: connection_test.check_seedlink(cfg["seedlink_host"], cfg["seedlink_port"],
                                                         cfg["timeout_seconds"])
        else:
            work = lambda: connection_test.check_udp(cfg["udp_host"], cfg["udp_port"],
                                                    min(cfg["timeout_seconds"], 15))

        def done(result, problem):
            ok, text = result if result else (False, problem)
            self.result.setText(("✔ " if ok else "✖ ") + text)

        self.worker.run(work, done)

    def guide(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Raspberry Shake setup")
        dialog.resize(760, 640)
        text = QTextBrowser()
        text.setOpenExternalLinks(True)
        path = resource_root() / "docs" / "RASPBERRY_SHAKE_SETUP.md"
        try:
            text.setMarkdown(path.read_text(encoding="utf-8"))
        except OSError as exc:
            text.setPlainText(f"The guide could not be opened: {exc}")
        QVBoxLayout(dialog).addWidget(text)
        dialog.exec()
