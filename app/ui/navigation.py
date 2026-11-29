"""Header bar and main navigation."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QListWidget, QVBoxLayout, QWidget

from app.acquisition.source import State
from app.ui import theme
from app.ui.widgets import button
from app.utilities.time_utils import iso

PAGES = ("Digital Seismograph", "Mechanical Drum", "Earthquake Events", "Recordings", "Audio Playback",
         "Settings")
STATE_COLORS = {"Connected": theme.OK, "Connecting": theme.WARN, "Reconnecting": theme.WARN,
                "Data quality warning": theme.WARN, "Data unavailable": theme.BAD, "Disconnected": theme.DIM}
METHODS = {"udp": "UDP DATACAST", "seedlink": "SeedLink", "simulation": "Simulation"}


class Sidebar(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.addItems(PAGES)
        self.setFixedWidth(210)
        self.setAccessibleName("Main navigation")


class Header(QWidget):
    mode_chosen = Signal(int)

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
        self.digital = button("Digital", lambda: None)
        self.drum = button("Mechanical Drum", lambda: None)
        self.group = QButtonGroup(self)
        for index, widget in enumerate((self.digital, self.drum)):
            widget.setCheckable(True)
            widget.clicked.connect(lambda _=False, i=index: self.mode_chosen.emit(i))
            self.group.addButton(widget)
        self.connection = QLabel()
        self.method = QLabel()
        self.station = QLabel()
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
        top.addStretch(1)
        top.addWidget(self.digital)
        top.addWidget(self.drum)
        top.addStretch(1)
        top.addWidget(self.watch_button)
        top.addWidget(self.record_button)
        top.addWidget(self.connect_button)
        bottom = QHBoxLayout()
        for widget in (self.connection, self.method, self.station, self.recording, self.alert):
            bottom.addWidget(widget)
            bottom.addSpacing(18)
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
        self.group.setExclusive(False)
        self.digital.setChecked(index == 0)
        self.drum.setChecked(index == 1)
        self.group.setExclusive(True)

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
        self.station.setText(f"Station: {controller.station().label}")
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
