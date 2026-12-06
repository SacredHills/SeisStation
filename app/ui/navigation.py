"""Header bar and main navigation."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QListWidget, QVBoxLayout, QWidget

from app.acquisition.source import State
from app.integrations import places
from app.ui import theme
from app.ui.latest_quake import LatestQuake
from app.ui.widgets import button
from app.utilities.time_utils import iso

PAGES = ("Digital Seismograph", "Mechanical Drum", "Earthquake Events", "Recordings", "Audio Playback",
         "Settings")
STATE_COLORS = {"Connected": theme.OK, "Connecting": theme.WARN, "Reconnecting": theme.WARN,
                "Data quality warning": theme.WARN, "Data unavailable": theme.BAD, "Disconnected": theme.DIM}
ENABLE = "+"                 # choosing this entry turns live stations on
METHODS = {"udp": "UDP DATACAST", "seedlink": "SeedLink", "simulation": "Simulation"}


class Sidebar(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.addItems(PAGES)
        self.setFixedWidth(210)
        self.setAccessibleName("Main navigation")


class Header(QWidget):
    def __init__(self, connect, record, acknowledge, parent=None):
        super().__init__(parent)
        self.setObjectName("header")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.menu_button = button("☰", lambda: None, checkable=True,
                                  tip="Show or hide the menu on the left (Ctrl+B)")
        self.menu_button.setAccessibleName("Show or hide the menu")
        self.menu_button.setChecked(True)
        title = QLabel("SeisStation")
        title.setObjectName("title")
        self.mode = QLabel()
        self.mode.setObjectName("dim")
        self.latest = LatestQuake()
        self.connection = QLabel()
        self.method = QLabel()
        self.show_box = QComboBox()
        self.show_box.setAccessibleName("Station on the main display")
        self.show_box.setToolTip("The station on the waveform, spectrogram and drum. Recording, detection "
                                 "and alerts always use your own station.")
        self.show_box.setMaxVisibleItems(20)
        self.show_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.show_box.setMinimumContentsLength(16)
        self.show_box.view().setMinimumWidth(260)
        self.show_note = QLabel()
        self.show_note.setToolTip("How far behind real time this station's newest data are. "
                                  "It is not recorded.")
        self._offered = None
        self.clock = QLabel()
        self.clock.setStyleSheet("font-family: monospace;")
        self.recording = QLabel()
        self.alert = QLabel()
        self.connect_button = button("Connect", connect, primary=True)
        self.record_button = button("Record", record)
        self.watch_button = button("Station panel", lambda: None, checkable=True,
                                   tip="Watch several network stations in a panel on the right")
        self.ack_button = button("Acknowledge", acknowledge, tip="Silence the alert; recording continues")
        top = QHBoxLayout()
        top.addWidget(self.menu_button)
        top.addSpacing(8)
        top.addWidget(title)
        top.addSpacing(12)
        top.addWidget(self.mode)
        top.addWidget(self.latest, 1)
        top.addWidget(self.watch_button)
        top.addWidget(self.record_button)
        top.addWidget(self.connect_button)
        bottom = QHBoxLayout()
        station = QHBoxLayout()
        station.setSpacing(6)
        for widget in (QLabel("Station"), self.show_box, self.show_note):
            station.addWidget(widget)
        for item in (self.connection, self.method, station, self.recording, self.alert):
            bottom.addLayout(item) if item is station else bottom.addWidget(item)
            bottom.addSpacing(14)
        policy = self.ack_button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)        # the header keeps its height when an alert starts
        self.ack_button.setSizePolicy(policy)
        bottom.addWidget(self.ack_button)
        bottom.addStretch(1)
        bottom.addWidget(self.clock)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.addLayout(top)
        layout.addLayout(bottom)

    def show_page(self, index: int) -> None:
        self.mode.setText(PAGES[index])

    def update_choices(self, controller) -> None:
        """The stations that can be shown on the main display, nearest first."""
        monitor, chosen = controller.network, controller.main_station
        enabled = controller.settings.get("network", "enabled")
        stations = monitor.stations
        own = f"{controller.station().label} (mine)"
        key = (own, enabled, chosen, id(stations), len(stations))
        if key != self._offered and not self.show_box.view().isVisible():
            self._offered = key
            items = [(own, "")]
            items += [(f"{s.key} · {s.distance_km:,.0f} km · {s.channel} · "
                       + places.label(round(s.latitude, 3), round(s.longitude, 3)), s.key)
                      for s in sorted(stations, key=lambda s: s.distance_km)]
            if chosen and all(data != chosen for _, data in items):
                items.append((f"{chosen} · not being streamed", chosen))
            if not enabled:
                items.append(("Turn on live stations for more…", ENABLE))
            self.show_box.blockSignals(True)
            self.show_box.clear()
            for text, data in items:
                self.show_box.addItem(text, data)
            self.show_box.setCurrentIndex(self.show_box.findData(chosen))
            self.show_box.blockSignals(False)
        if not chosen:
            self.show_note.clear()
            return
        delay = monitor.delay(chosen)
        status = "waiting" if delay is None else f"{delay:,.0f} s behind"
        self.show_note.setText(f'<span style="color:{theme.WARN}">{status}</span>')

    def show_latest(self, controller, quake_map) -> None:
        """The newest earthquake of the map's Local or Worldwide view, filters included."""
        self.latest.show_event(quake_map.newest, controller.station(), time.time(), quake_map.scope,
                               controller.usgs.status)

    def update_status(self, controller) -> None:
        status = controller.acquisition.status()
        state = status["state"]
        text = state.value if isinstance(state, State) else str(state)
        self.connection.setText(f'<span style="color:{STATE_COLORS.get(text, theme.DIM)}">●</span> {text}')
        self.connection.setToolTip(status["message"])
        method = METHODS.get(status["active"], "no source")
        if status["mode"] in ("failover", "both") and status["active"]:
            method += " (failover)" if status["mode"] == "failover" else " (selectable)"
        self.method.setText(f"Method: {method}")
        self.clock.setText(iso(time.time()))
        recorder = controller.recorder.status()
        active = []
        if recorder["manual"]:
            active.append("manual")
        if recorder["events"]:
            active.append("event")
        if recorder["continuous"] and controller.acquisition.running:
            active.append("continuous")
        if recorder["error"]:
            self.recording.setText(f'<span style="color:{theme.BAD}">⚠ Recording problem</span>')
            self.recording.setToolTip(recorder["error"])
        elif active:
            self.recording.setText(f'<span style="color:{theme.BAD}">●</span> Recording: {", ".join(active)}')
            self.recording.setToolTip("")
        else:
            self.recording.setText("○ Not recording")
        alarm = controller.notifications.active
        self.alert.setText(f'<span style="color:{theme.BAD}">▲ ALERT</span>' if alarm else "No active alert")
        self.ack_button.setVisible(bool(alarm))
        self.connect_button.setText("Disconnect" if controller.acquisition.running else "Connect")
        self.record_button.setText("Stop recording" if controller.manual_recording else "Record")
