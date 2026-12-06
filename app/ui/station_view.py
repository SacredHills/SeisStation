"""Live waveform and spectrogram of one station from a professional network."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QLabel, QSizePolicy, QSplitter, QVBoxLayout

from app.integrations import places
from app.ui.spectrogram_view import SpectrogramView
from app.ui.station_levels import StationLevels
from app.ui.waveform_view import WaveformView
from app.ui.widgets import button, row


class _OneChannel(WaveformView):
    def __init__(self, settings, nslc: str):
        super().__init__(settings, lambda _channel: None)     # raw counts only
        self.nslc = nslc

    def visible_channels(self) -> list[str]:
        return [self.nslc] if self.buffer and self.nslc in self.buffer.channels() else []


class StationDialog(QDialog):
    def __init__(self, controller, station, parent=None, add_to_panel=None):
        super().__init__(parent)
        self.setWindowTitle(f"Station {station.key}")
        self.resize(760, 480)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.monitor, self.station = controller.network, station
        self.header = QLabel()
        self.header.setWordWrap(True)
        self.waveform = _OneChannel(controller.settings, station.nslc)
        self.waveform.set_source(self.monitor.buffer)
        self.waveform.window_override = 120.0
        self.spectrogram = SpectrogramView(controller.settings, lambda _channel: None,
                                           levels=StationLevels(controller.repos.preferences,
                                                                controller.settings, station.key))
        self.spectrogram.set_source(self.monitor.buffer)
        self.waveform.readout.hide()
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.waveform)
        splitter.addWidget(self.spectrogram)
        splitter.setSizes([320, 240])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        top = row(self.header, stretch=False)
        top.addWidget(button("Show on main display", lambda: controller.show_station(station.key),
                             tip="Use the main waveform, spectrogram and drum for this station"))
        if add_to_panel:
            top.addWidget(button("Add to side panel", lambda: add_to_panel(station.key),
                                 tip="Watch this station beside the others"))
        layout.addLayout(top)
        layout.addWidget(splitter, 1)
        self.waveform.range_changed.connect(self._spectrum)
        self._revision = None
        self.timer = QTimer(self, interval=500, timeout=self.refresh)
        self.refresh()

    def refresh(self) -> None:
        station = self.station
        delay = next((d for s, _, d in self.monitor.station_states() if s.key == station.key), None)
        status = "waiting for data" if delay is None else f"data {delay:,.0f} s behind real time"
        where = places.label(round(station.latitude, 3), round(station.longitude, 3))
        self.header.setText(f"{station.nslc} · {station.distance_km:,.0f} km away · {where} · {status}")
        self.header.setToolTip("Open data via EarthScope · raw counts · not recorded")
        self.waveform.events = [(t, None) for t in self.monitor.picks_for(station.key)]
        self.waveform.refresh()

    def _spectrum(self, t0: float, t1: float) -> None:
        key = (round(t1), self.monitor.buffer.revision // 20)
        if key != self._revision:
            self._revision = key
            self.spectrogram.refresh(t0, t1, self.waveform.visible_channels())

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()
