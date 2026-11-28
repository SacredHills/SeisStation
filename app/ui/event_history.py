"""Local detections, the USGS catalogue and alert history."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QDateTime, QTimeZone, Signal
from PySide6.QtWidgets import (QComboBox, QDateTimeEdit, QDoubleSpinBox, QLabel, QLineEdit, QTabWidget,
                               QVBoxLayout, QWidget)

from app.ui.event_details import LocalEventDialog, UsgsEventDialog, category_text
from app.ui.widgets import SortItem, Table, button, confirm, error, row
from app.utilities.time_utils import display
from app.utilities.unit_conversion import haversine_km


def _spin(low, high, value, special="any", suffix=""):
    box = QDoubleSpinBox()
    box.setRange(low, high)
    box.setValue(value)
    box.setSpecialValueText(special)
    box.setSuffix(suffix)
    return box


def _optional(box):
    return None if box.value() <= box.minimum() else box.value()


def sac_state(path: str) -> str:
    if not path or not Path(path).exists():
        return "No"
    folder = Path(path)
    if folder.is_dir() and any(folder.glob("*.sac")):
        return "Yes"
    if folder.suffix.lower() == ".sac":
        return "Yes"
    return "Exportable"


class LocalEvents(QWidget):
    def __init__(self, controller, actions, parent=None):
        super().__init__(parent)
        self.controller, self.actions = controller, actions
        self.dialog = None
        self.text = QLineEdit()
        self.text.setPlaceholderText("Search notes, channel, review status, matched place…")
        self.channel = QLineEdit()
        self.channel.setPlaceholderText("Channel")
        self.channel.setMaximumWidth(90)
        self.ratio = _spin(0, 1000, 0)
        self.period = QComboBox()
        for name, seconds in (("All time", None), ("Last 24 hours", 86400), ("Last 7 days", 604800),
                              ("Last 30 days", 2592000)):
            self.period.addItem(name, seconds)
        self.text.textChanged.connect(self.refresh)
        self.channel.textChanged.connect(self.refresh)
        self.ratio.valueChanged.connect(self.refresh)
        self.period.currentIndexChanged.connect(self.refresh)
        self.table = Table(["Time", "Duration (s)", "Channel", "Max amplitude (counts)", "STA/LTA",
                            "USGS comparison", "Review", "Recording", "SAC", "Recording location"])
        self.table.doubleClicked.connect(lambda _: self.details())
        layout = QVBoxLayout(self)
        top = row(self.period, self.channel, QLabel("Min STA/LTA"), self.ratio, stretch=False)
        top.insertWidget(0, self.text, 1)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addLayout(row(
            button("Open", self.details, primary=True), button("Waveform", lambda: self._view("waveform")),
            button("Spectrogram", lambda: self._view("spectrogram")),
            button("Drum replay", lambda: self._view("drum")), button("USGS information", self.usgs),
            button("Export SAC…", self.export), button("Export WAV…", lambda: self._view("audio")),
            button("Delete…", self.delete)))

    def refresh(self, *_):
        period = self.period.currentData()
        events = self.controller.repos.events.search(
            start=time.time() - period if period else None, channel=self.channel.text().strip(),
            min_ratio=_optional(self.ratio), text=self.text.text().strip())
        rows = []
        for e in events:
            matches = self.controller.repos.associations.for_event(e.id)
            match = "No match found"
            if matches:
                usgs = self.controller.repos.usgs.get(matches[0]["usgs_id"])
                match = category_text(matches[0]["category"])
                if usgs:
                    match += (f": M {usgs.magnitude:.1f} " if usgs.magnitude is not None else ": ") + usgs.place
            elif e.simulated:
                match = "Simulation (not matched)"
            duration = e.duration
            rows.append([
                SortItem(("[SIM] " if e.simulated else "") + display(e.start), e.start, e.id),
                SortItem("in progress" if duration is None else f"{duration:.1f}", duration or 0.0),
                SortItem(e.nslc), SortItem(f"{e.peak_amplitude:,.0f}", e.peak_amplitude),
                SortItem(f"{e.peak_ratio:.1f}", e.peak_ratio), SortItem(match), SortItem(e.review_status),
                SortItem(e.recording_status), SortItem(sac_state(e.recording_path)),
                SortItem(e.recording_path)])
        self.table.fill(rows)

    def _selected(self):
        event_id = self.table.selected()
        event = self.controller.repos.events.get(event_id) if event_id is not None else None
        if not event:
            error(self, "Select an event first.")
        return event

    def details(self):
        event = self._selected()
        if event:
            self.dialog = LocalEventDialog(self.controller, self.actions, event.id, self)
            self.dialog.open()

    def _view(self, view):
        event = self._selected()
        if event:
            self.actions.open(event.recording_path, view)

    def usgs(self):
        event = self._selected()
        if not event:
            return
        matches = self.controller.repos.associations.for_event(event.id)
        if not matches:
            error(self, "No USGS event is associated with this detection.")
            return
        UsgsEventDialog(self.controller, matches[0]["usgs_id"], self).exec()

    def export(self):
        event = self._selected()
        if event:
            self.actions.load(event.recording_path, lambda s: self.actions.export(
                s, self.actions.event_metadata(event.id)))

    def delete(self):
        event = self._selected()
        if event and confirm(self, f"Delete this detection ({display(event.start)}) and its recorded data? "
                                   "This cannot be undone."):
            try:
                self.controller.delete_event(event.id)
            except (ValueError, OSError) as exc:
                error(self, str(exc))


class CatalogueView(QWidget):
    _finished = Signal(object, object)

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        now = QDateTime.currentDateTimeUtc()
        self.start, self.end = QDateTimeEdit(now.addDays(-7)), QDateTimeEdit(now.addDays(1))
        for edit in (self.start, self.end):
            edit.setTimeZone(QTimeZone.utc())
            edit.setDisplayFormat("yyyy-MM-dd HH:mm 'UTC'")
            edit.setCalendarPopup(True)
        self.min_mag = _spin(-1, 10, 2.5)
        self.max_mag = _spin(-1, 10, -1)
        self.min_depth = _spin(-100, 800, -100, suffix=" km")
        self.max_depth = _spin(-100, 800, -100, suffix=" km")
        self.radius = _spin(0, 20000, 0, suffix=" km")
        self.south, self.north = _spin(-91, 90, -91), _spin(-91, 90, -91)
        self.west, self.east = _spin(-181, 180, -181), _spin(-181, 180, -181)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.table = Table(["Origin time", "Magnitude", "Depth (km)", "Distance (km)", "Location", "Status"])
        self.table.doubleClicked.connect(lambda _: self.details())
        layout = QVBoxLayout(self)
        layout.addLayout(row(QLabel("From"), self.start, QLabel("To"), self.end, QLabel("Magnitude"),
                             self.min_mag, QLabel("to"), self.max_mag))
        layout.addLayout(row(QLabel("Depth"), self.min_depth, QLabel("to"), self.max_depth,
                             QLabel("Within distance of station"), self.radius))
        layout.addLayout(row(QLabel("Latitude"), self.south, QLabel("to"), self.north, QLabel("Longitude"),
                             self.west, QLabel("to"), self.east))
        layout.addLayout(row(button("Query USGS", self.query, primary=True),
                             button("Search saved events", self.refresh),
                             button("Open", self.details)))
        layout.addWidget(self.status)
        layout.addWidget(self.table, 1)
        self._finished.connect(self._done)

    def _bbox(self):
        values = [_optional(b) for b in (self.south, self.north, self.west, self.east)]
        if all(v is None for v in values):
            return None
        south, north, west, east = values
        return (-90 if south is None else south, 90 if north is None else north,
                -180 if west is None else west, 180 if east is None else east)

    def _filters(self):
        return dict(start=float(self.start.dateTime().toSecsSinceEpoch()),
                    end=float(self.end.dateTime().toSecsSinceEpoch()),
                    min_magnitude=_optional(self.min_mag), max_magnitude=_optional(self.max_mag),
                    min_depth=_optional(self.min_depth), max_depth=_optional(self.max_depth))

    def query(self):
        filters = self._filters()
        if filters["end"] <= filters["start"]:
            error(self, "The end time must be after the start time.")
            return
        filters["limit"] = 2000
        station = self.controller.station()
        bbox = self._bbox()
        if self.radius.value() > 0:
            if not station.has_coordinates:
                error(self, "Set the station coordinates to filter by distance.")
                return
            filters.update(latitude=station.latitude, longitude=station.longitude,
                           max_radius_km=self.radius.value())
        elif bbox:
            filters["bbox"] = bbox
        self.status.setText("Querying USGS…")

        def done(result, problem):
            try:
                self._finished.emit(result, problem)
            except RuntimeError:
                pass

        self.controller.usgs.start()
        self.controller.usgs.query(done, **filters)

    def _done(self, result, problem):
        self.refresh()
        if problem:
            self.status.setText(f"USGS query failed: {problem}. Showing saved events.")
        else:
            more = " (limit reached; narrow the search)" if len(result) >= 2000 else ""
            self.status.setText(f"USGS returned {len(result)} events{more}. " + self.status.text())

    def refresh(self):
        events = self.controller.repos.usgs.search(**self._filters(), bbox=self._bbox(), limit=3000)
        station = self.controller.station()
        radius = self.radius.value()
        rows = []
        for e in events:
            distance = (haversine_km(station.latitude, station.longitude, e.latitude, e.longitude)
                        if station.has_coordinates else None)
            if radius > 0 and (distance is None or distance > radius):
                continue
            rows.append([
                SortItem(display(e.time), e.time, e.id),
                SortItem("—" if e.magnitude is None else f"{e.magnitude:.1f}", -99 if e.magnitude is None else e.magnitude),
                SortItem("—" if e.depth_km is None else f"{e.depth_km:.1f}", -999 if e.depth_km is None else e.depth_km),
                SortItem("—" if distance is None else f"{distance:,.0f}", -1 if distance is None else distance),
                SortItem(e.place), SortItem(e.status)])
        self.table.fill(rows)
        self.status.setText(f"{len(rows)} saved events match. Source: U.S. Geological Survey. "
                            f"{self.controller.usgs.status}")

    def details(self):
        event_id = self.table.selected()
        if event_id is None:
            error(self, "Select an event first.")
        else:
            UsgsEventDialog(self.controller, event_id, self).exec()


class AlertLog(QWidget):
    def __init__(self, controller, acknowledge, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.table = Table(["Time", "Type", "Title", "Message", "Delivered", "Acknowledged"])
        layout = QVBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addLayout(row(button("Acknowledge all", acknowledge)))

    def refresh(self):
        self.table.fill([[
            SortItem(display(a["time"]), a["time"], a["id"]), SortItem(a["kind"]), SortItem(a["title"]),
            SortItem(a["message"]), SortItem(a["delivered"]),
            SortItem(display(a["acknowledged"]) if a["acknowledged"] else "no", a["acknowledged"] or 0)]
            for a in self.controller.repos.alerts.history()])


class EventHistory(QWidget):
    def __init__(self, controller, actions, acknowledge, parent=None):
        super().__init__(parent)
        self.local = LocalEvents(controller, actions)
        self.catalogue = CatalogueView(controller)
        self.alerts = AlertLog(controller, acknowledge)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.local, "Local detections")
        self.tabs.addTab(self.catalogue, "USGS catalogue")
        self.tabs.addTab(self.alerts, "Alert history")
        self.tabs.currentChanged.connect(lambda _: self.refresh())
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)

    def refresh(self):
        self.tabs.currentWidget().refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def topic(self, topic: str):
        if self.local.dialog and topic == "matches":
            self.local.dialog.refresh_matches()
        if self.isVisible() and topic in ("event_start", "event_end", "matches", "events_changed",
                                          "recording_finished", "alert"):
            self.refresh()
