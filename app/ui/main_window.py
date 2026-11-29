"""Main window: wires the application core to the views."""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QByteArray, QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMainWindow, QMenu, QSizePolicy, QSplitter, QStackedWidget,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from app.acquisition.simulation import KINDS
from app.network.associator import travel_time
from app.notifications.desktop_alerts import DesktopAlerts
from app.notifications.sound_alerts import SoundAlerts
from app.ui import theme
from app.ui.actions import Actions
from app.ui.appearance_settings import AppearancePage
from app.ui.audio_player import AudioPage
from app.ui.calibration_settings import CalibrationPage
from app.ui.connection_settings import ConnectionPage
from app.ui.detection_settings import DetectionPage
from app.ui.digital_mode import DigitalMode
from app.ui.drum_mode import DrumMode
from app.ui.event_history import EventHistory
from app.ui.general_settings import (AlertsPage, GeneralPage, NetworkPage, SectionPage, SettingsView,
                                     StoragePage, UsgsPage)
from app.ui.navigation import ENABLE, Header, Sidebar
from app.ui.recording_manager import RecordingsPage
from app.ui.watch_panel import WatchPanel
from app.ui.widgets import Background, button, error
from app.utilities.platform_utils import asset_path
from app.utilities.unit_conversion import haversine_km

log = logging.getLogger(__name__)


class Bridge(QObject):
    """Moves notifications from worker threads onto the UI thread."""
    topic = Signal(str, object)
    desktop = Signal(str, str)
    sound = Signal()
    silence = Signal()


class MainWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.settings = controller.settings
        self.quitting = False
        self.setWindowTitle("SeisStation")
        icon = QIcon(str(asset_path("icons", "seisstation.png")))
        self.setWindowIcon(icon)
        self.resize(1440, 900)
        self.worker = Background(self)
        self.actions_ = Actions(controller, self)

        self.sounds = SoundAlerts(self.settings, controller.home / "sounds")
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(icon, self)
            menu = QMenu()
            for text, slot in (("Show SeisStation", self.restore), ("Acknowledge alert", self.acknowledge),
                               ("Quit", self.quit)):
                action = QAction(text, menu)
                action.triggered.connect(slot)
                menu.addAction(action)
            self._tray_menu = menu
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda reason: reason == QSystemTrayIcon.ActivationReason.Trigger and self.restore())
            self.tray.messageClicked.connect(self.restore)
            self.tray.show()
        self.desktop = DesktopAlerts(self.tray)

        self.header = Header(self.toggle_connection, self.toggle_recording, self.acknowledge)
        self.header.show_box.activated.connect(self.choose_station)
        self.sidebar = Sidebar()
        self.digital = DigitalMode(controller)
        self.drum = DrumMode(controller, lambda: self.open_settings("drum"))
        self.digital.attach_drum(self.drum)
        self.events = EventHistory(controller, self.actions_, self.acknowledge)
        self.recordings = RecordingsPage(controller, self.actions_, self.toggle_recording)
        self.audio = AudioPage(controller)
        pages = [GeneralPage(controller),
                 ConnectionPage(controller, self.connect_station, self.disconnect_station),
                 SectionPage(controller, "station"), SectionPage(controller, "waveform"),
                 SectionPage(controller, "spectrogram"), SectionPage(controller, "map"),
                 NetworkPage(controller), UsgsPage(controller),
                 DetectionPage(controller), AlertsPage(controller, self.sounds.play, self.sounds.stop),
                 CalibrationPage(controller), SectionPage(controller, "recording"),
                 SectionPage(controller, "audio"), StoragePage(controller), AppearancePage(controller)]
        self.settings_view = SettingsView(pages)
        self.digital.map.open_settings_page = self.open_settings
        self.digital.map.newest_changed.connect(self.show_latest)
        self.stack = QStackedWidget()
        for page in (self.digital, self.drum, self.events, self.recordings, self.audio, self.settings_view):
            self.stack.addWidget(page)

        self.simulation_banner = QWidget()
        self.simulation_banner.setObjectName("banner")
        self.simulation_banner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        banner = QHBoxLayout(self.simulation_banner)
        banner.setContentsMargins(10, 3, 10, 3)
        label = QLabel("SIMULATION MODE — synthetic test data, not from a seismometer")
        label.setObjectName("banner")
        banner.addWidget(label)
        banner.addStretch(1)
        self.inject_button = button("Inject test signal ▾", lambda: None)
        menu = QMenu(self.inject_button)
        for kind, text in KINDS.items():
            menu.addAction(text).triggered.connect(lambda _=False, k=kind: self.inject(k))
        self.inject_button.setMenu(menu)
        banner.addWidget(self.inject_button)
        central = QWidget()
        # floats over the bottom of the window, so an alert never moves or resizes the live views
        self.alert_banner = QWidget(central)
        self.alert_banner.setObjectName("alertbanner")
        self.alert_banner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        alert_layout = QHBoxLayout(self.alert_banner)
        self.alert_text = QLabel()
        self.alert_text.setWordWrap(True)
        alert_layout.addWidget(self.alert_text, 1)
        alert_layout.addWidget(button("Acknowledge and silence", self.acknowledge))
        self.alert_banner.hide()
        central.installEventFilter(self)

        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.header)
        outer.addWidget(self.simulation_banner)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.sidebar)
        self.watch = WatchPanel(controller)
        self.watch.hide()
        self.columns = QSplitter(Qt.Orientation.Horizontal)
        self.columns.addWidget(self.stack)
        self.columns.addWidget(self.watch)
        self.columns.setStretchFactor(0, 1)
        self.columns.setChildrenCollapsible(False)
        body.addWidget(self.columns, 1)
        outer.addLayout(body, 1)
        self.setCentralWidget(central)

        self.bridge = Bridge(self)
        self.bridge.topic.connect(self.on_topic)
        self.bridge.desktop.connect(self.show_notification)
        self.bridge.sound.connect(self.play_sound)
        self.bridge.silence.connect(self.stop_sound)
        controller.subscribe(self.bridge.topic.emit)
        controller.notifications.desktop = self.bridge.desktop.emit
        controller.notifications.sound = self.bridge.sound.emit
        controller.notifications.silence = self.bridge.silence.emit
        self.actions_.open_view.connect(self.open_view)
        self.actions_.status.connect(lambda text: self.statusBar().showMessage(text, 4000))

        self.sidebar.currentRowChanged.connect(self.show_page)
        self.header.menu_button.toggled.connect(self.show_menu)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self.header.menu_button.toggle)
        self.header.watch_button.toggled.connect(self.show_watch)
        self.watch.closed.connect(lambda: self.header.watch_button.setChecked(False))
        self.digital.map.add_to_panel = self.watch_station
        self.header.watch_button.setChecked(controller.repos.preferences.get("ui.watch_panel", False))
        self.header.menu_button.setChecked(controller.repos.preferences.get("ui.menu", "shown") != "hidden")
        self.apply_theme()
        start = self.settings.get("general", "start_mode")
        if start == "last":
            start = controller.repos.preferences.get("ui.last_mode", "digital")
        self.sidebar.setCurrentRow(1 if start == "drum" else 0)
        geometry = controller.repos.preferences.get("ui.geometry")
        if geometry:
            self.restoreGeometry(QByteArray.fromHex(geometry.encode()))
        self.clock = QTimer(self, interval=500, timeout=self.update_status)
        self.clock.start()
        self.update_status()

    # ---- pages -------------------------------------------------------------
    def _size_to_page(self, index: int) -> None:
        """Only the page on screen may dictate how narrow the window can be."""
        for i in range(self.stack.count()):
            policy = QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored
            self.stack.widget(i).setSizePolicy(policy, QSizePolicy.Policy.Preferred)

    def show_page(self, index: int) -> None:
        self._size_to_page(index)
        self.stack.setCurrentIndex(index)
        self.header.show_page(index)
        if index < 2:
            self.controller.repos.preferences.set("ui.last_mode", "drum" if index else "digital")

    def open_settings(self, section: str) -> None:
        self.sidebar.setCurrentRow(5)
        self.settings_view.open_page(section)

    def open_view(self, view: str, data, playback) -> None:
        if view == "audio":
            self.audio.load(data, "Stored recording:")
            self.sidebar.setCurrentRow(4)
        elif view == "drum":
            self.drum.show_recording(data, playback)
            self.sidebar.setCurrentRow(1)
        else:
            self.digital.show_recording(data, playback, view)
            self.sidebar.setCurrentRow(0)

    def apply_theme(self) -> None:
        cfg = self.settings.section("appearance")
        QApplication.instance().setPalette(theme.palette(cfg["accent"]))
        QApplication.instance().setStyleSheet(theme.stylesheet(cfg["accent"], cfg["secondary"], cfg["font_size"]))

    # ---- actions -----------------------------------------------------------
    def connect_station(self) -> None:
        def done(_, problem):
            if problem:
                error(self, f"Could not start acquisition: {problem}")
            self.update_status()

        # live views show the new connection
        self.digital.show_live()
        self.drum.show_live()
        self.worker.run(self.controller.connect_station, done)

    def disconnect_station(self) -> None:
        self.worker.run(self.controller.disconnect_station, lambda *_: self.update_status())

    def toggle_connection(self) -> None:
        self.disconnect_station() if self.controller.acquisition.running else self.connect_station()

    def toggle_recording(self) -> None:
        try:
            if self.controller.manual_recording:
                self.controller.stop_manual_recording()
            else:
                if not self.controller.acquisition.running:
                    error(self, "Connect to a data source before recording.")
                    return
                self.controller.start_manual_recording()
        except OSError as exc:
            error(self, f"Recording failed: {exc}")
        self.update_status()

    def inject(self, kind: str) -> None:
        source = self.controller.acquisition.sources.get("simulation")
        if source:
            source.inject(kind)
            self.statusBar().showMessage(f"Injected: {KINDS[kind]}", 4000)

    def acknowledge(self) -> None:
        self.controller.notifications.acknowledge()
        self.update_status()
        if self.events.isVisible():
            self.events.refresh()

    # ---- notifications ------------------------------------------------------
    def show_notification(self, title: str, message: str) -> None:
        self.desktop.show(title, message)
        QApplication.alert(self)

    def play_sound(self) -> None:
        self.sounds.play()

    def stop_sound(self) -> None:
        self.sounds.stop()

    def on_topic(self, topic: str, payload) -> None:
        if topic == "settings":
            section, keys = payload
            self.drum.settings_changed(section, keys)
            if section == "drum":
                self.digital.show_drum_panel()
                self.digital.drum_panel.settings_changed(keys)
            self.audio.settings_changed(section, keys)
            self.settings_view.settings_changed(section, keys)
            if section == "appearance":
                self.apply_theme()
            if section in ("waveform", "spectrogram"):
                self.digital.sync()
                self.digital.waveform.refresh()
            if section in ("map", "station", "connection"):
                self.digital.map.refresh(True)
        elif topic == "main_station":
            self.digital.show_live()
            self.drum.show_live()
        elif topic in ("event_start", "event_end", "events_changed"):
            self.digital.refresh_events()
        elif topic == "network_estimate":
            estimate, new = payload
            if new:
                self._announce_estimate(estimate)
        elif topic == "usgs":
            self.digital.map.refresh(True)
            self.settings_view.pages["usgs"].refresh()
        if topic == "recording_finished" and self.recordings.isVisible():
            self.recordings.refresh()
        if topic == "events_changed" and self.recordings.isVisible():
            self.recordings.refresh()
        self.events.topic(topic)
        self.update_status()

    def _announce_estimate(self, estimate) -> None:
        station = self.controller.station()
        if not self.settings.get("network", "notify") or not station.has_coordinates:
            return
        distance = haversine_km(station.latitude, station.longitude, estimate.latitude, estimate.longitude)
        wait = estimate.origin + float(travel_time(distance, "S")) - time.time()
        arrival = (f"S waves are predicted at your station in about {wait:.0f} s." if wait > 0
                   else "S waves are predicted to have passed your station already.")
        self.show_notification("Possible earthquake (automatic estimate)",
                               f"About {distance:,.0f} km away, from {estimate.stations} stations. {arrival} "
                               "Unconfirmed; not an official warning.")

    def choose_station(self, _index: int) -> None:
        key = self.header.show_box.currentData()
        if key == ENABLE:
            self.settings.set("network", enabled=True)
            key = ""
        self.controller.show_station(key)
        # choosing the station already shown also leaves a replay
        self.digital.show_live()
        self.drum.show_live()
        self.header._offered = None
        self.update_status()

    def show_latest(self) -> None:
        self.header.show_latest(self.controller, self.digital.map)

    def update_status(self) -> None:
        self.header.update_status(self.controller)
        self.header.update_choices(self.controller)
        self.show_latest()
        self.simulation_banner.setVisible(self.controller.simulating)
        alarm = self.controller.notifications.active
        self.alert_banner.setVisible(bool(alarm))
        if alarm:
            self.alert_text.setText(f"{alarm['title']} — {alarm['message']}")
            self._place_alert()

    def show_menu(self, on: bool) -> None:
        """Show or hide the menu on the left, and remember the choice."""
        self.sidebar.setVisible(on)
        self.controller.repos.preferences.set("ui.menu", "shown" if on else "hidden")
        self._place_alert()

    def show_watch(self, on: bool) -> None:
        """Open or close the station panel on the right, and remember the choice."""
        opening = on and self.watch.isHidden()
        self.watch.setVisible(on)
        if opening:
            self.columns.setSizes([max(1, self.columns.width() - 360), 360])
        self.controller.repos.preferences.set("ui.watch_panel", on)

    def watch_station(self, key: str) -> None:
        self.header.watch_button.setChecked(True)
        self.watch.add(key)

    def _place_alert(self) -> None:
        area, banner = self.centralWidget(), self.alert_banner
        if area is None or banner.isHidden():
            return
        left = 0 if self.sidebar.isHidden() else self.sidebar.width()
        width = area.width() - left
        height = max(banner.sizeHint().height(), banner.layout().heightForWidth(width))
        banner.setGeometry(left, area.height() - height, width, height)
        banner.raise_()

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize and watched is self.centralWidget():
            self._place_alert()
        return super().eventFilter(watched, event)

    # ---- window lifecycle ----------------------------------------------------
    def restore(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit(self) -> None:
        self.quitting = True
        self.close()
        QApplication.instance().quit()

    def closeEvent(self, event: QEvent) -> None:
        if not self.quitting and self.tray and self.settings.get("general", "minimize_to_tray"):
            event.ignore()
            self.hide()
            self.tray.showMessage("SeisStation is still running",
                                  "Acquisition, recording and alerts continue. Use the tray icon to quit.")
            return
        self.controller.repos.preferences.set("ui.geometry", bytes(self.saveGeometry().toHex()).decode())
        self.clock.stop()
        self.digital.timer.stop()
        self.digital.map_timer.stop()
        self.drum.timer.stop()
        self.digital.drum_panel.timer.stop()
        self.watch.timer.stop()
        self.audio.player.stop()
        self.sounds.stop()
        self.digital.map.dispose()
        event.accept()
        if self.tray:
            self.tray.hide()
        self.quitting = True
        QApplication.instance().quit()
