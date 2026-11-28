"""Detail windows for local detections and USGS events (kept clearly apart)."""
from __future__ import annotations

import html

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QLabel, QPlainTextEdit, QTextBrowser,
                               QVBoxLayout)

from app.integrations.usgs_event_details import fetch_details
from app.ui.widgets import button, row
from app.utilities.time_utils import display
from app.utilities.unit_conversion import haversine_km

CATEGORY = {"potential": "Potential match", "possible": "Possible match", "none": "No match found"}


def category_text(value: str) -> str:
    return CATEGORY.get(str(value).lower().replace(" match", ""), str(value))


def _label(value) -> QLabel:
    label = QLabel(str(value))
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setWordWrap(True)
    return label


class LocalEventDialog(QDialog):
    def __init__(self, controller, actions, event_id: int, parent=None):
        super().__init__(parent)
        self.controller, self.actions, self.event_id = controller, actions, event_id
        event = controller.repos.events.get(event_id)
        self.setWindowTitle(f"Local detection #{event_id}")
        self.resize(560, 620)
        layout = QVBoxLayout(self)
        head = QLabel(("SIMULATION – " if event.simulated else "")
                      + "Local detection. It is not a confirmed earthquake and has no magnitude.")
        head.setWordWrap(True)
        layout.addWidget(head)
        form = QFormLayout()
        for name, value in (
                ("Start", display(event.start)),
                ("Duration", "in progress" if event.duration is None else f"{event.duration:.1f} s"),
                ("Trigger channel", event.nslc), ("Channels", ", ".join(event.channels) or event.nslc),
                ("Peak amplitude", f"{event.peak_amplitude:,.0f} counts"),
                ("Peak STA/LTA", f"{event.peak_ratio:.2f}"),
                ("Quality", ", ".join(t for t, on in (("clipped", event.clipped), ("data gap", event.data_gap))
                                      if on) or "no problems noted"),
                ("Recording", f"{event.recording_status}  {event.recording_path}")):
            form.addRow(name, _label(value))
        self.review = QComboBox()
        self.review.addItems(["unreviewed", "confirmed", "noise", "short trigger"])
        self.review.setCurrentText(event.review_status)
        self.notes = QPlainTextEdit(event.notes)
        self.notes.setMaximumHeight(90)
        form.addRow("Your review", self.review)
        form.addRow("Notes", self.notes)
        layout.addLayout(form)
        layout.addWidget(QLabel("Comparison with the USGS catalogue (automatic and unconfirmed):"))
        self.matches = QTextBrowser()
        self.matches.setOpenExternalLinks(True)
        layout.addWidget(self.matches, 1)
        path = event.recording_path
        layout.addLayout(row(
            button("Waveform", lambda: self._open(path, "waveform")),
            button("Spectrogram", lambda: self._open(path, "spectrogram")),
            button("Drum replay", lambda: self._open(path, "drum")),
            button("Audio", lambda: self._open(path, "audio")),
            button("Export…", lambda: actions.load(path, lambda s: actions.export(
                s, actions.event_metadata(event_id))))))
        layout.addLayout(row(button("Search USGS again", self._rematch),
                             button("Save review", self._save, primary=True), button("Close", self.accept)))
        self.refresh_matches()

    def _open(self, path, view):
        self._save()
        self.accept()
        self.actions.open(path, view)

    def _save(self):
        if self.controller.repos.events.get(self.event_id):
            self.controller.repos.events.update_fields(
                self.event_id, review_status=self.review.currentText(), notes=self.notes.toPlainText())
            self.controller.publish("events_changed", None)

    def _rematch(self):
        if not self.controller.station().has_coordinates:
            self.matches.setPlainText("Set the station latitude and longitude in Settings → Station first.")
            return
        self.matches.setPlainText("Searching…")
        self.controller.request_match(self.event_id)

    def refresh_matches(self):
        rows = self.controller.repos.associations.for_event(self.event_id)
        if not rows:
            self.matches.setPlainText("No match found. The local detection is kept regardless.")
            return
        parts = []
        for match in rows:
            usgs = self.controller.repos.usgs.get(match["usgs_id"])
            if not usgs:
                continue
            mag = "M ?" if usgs.magnitude is None else f"M {usgs.magnitude:.1f}"
            parts.append(f"<p><b>{html.escape(category_text(match['category']))}</b> — {mag} "
                         f"{html.escape(usgs.place)}<br>{display(usgs.time)}, {match['distance_km']:,.0f} km away<br>"
                         f"{html.escape(match['explanation'])}<br>"
                         f"<a href='{html.escape(usgs.url, quote=True)}'>USGS event page</a></p>")
        self.matches.setHtml("".join(parts) or "No match found.")


class UsgsEventDialog(QDialog):
    _loaded = Signal(object, object)

    def __init__(self, controller, event_id: str, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.quake = controller.repos.usgs.get(event_id)
        self.setWindowTitle("USGS earthquake")
        self.resize(520, 520)
        layout = QVBoxLayout(self)
        e = self.quake
        form = QFormLayout()
        station = controller.station()
        distance = (f"{haversine_km(station.latitude, station.longitude, e.latitude, e.longitude):,.0f} km"
                    if station.has_coordinates else "station coordinates not set")
        for name, value in (
                ("Location", e.place or "not provided"), ("Origin time", display(e.time)),
                ("Magnitude", "not provided" if e.magnitude is None else f"{e.magnitude:.1f} {e.magnitude_type}"),
                ("Depth", "not provided" if e.depth_km is None else f"{e.depth_km:.1f} km"),
                ("Coordinates", f"{e.latitude:.3f}°, {e.longitude:.3f}°"), ("Distance from station", distance),
                ("Type", e.event_type), ("Review status", e.status or "not provided"),
                ("Tsunami flag", "set (see official sources)" if e.tsunami else "not set"),
                ("USGS id", e.id)):
            form.addRow(name, _label(value))
        layout.addLayout(form)
        self.products = QTextBrowser()
        self.products.setOpenExternalLinks(True)
        self.products.setPlainText("ShakeMap listed by USGS; press “Load products”." if e.has_shakemap
                                   else "No ShakeMap is listed for this event.")
        layout.addWidget(self.products, 1)
        open_button = button("Open USGS page", lambda: QDesktopServices.openUrl(QUrl(e.url)))
        open_button.setEnabled(e.url.startswith("https://"))
        layout.addLayout(row(open_button, button("Load products", self._load), button("Close", self.accept)))
        self._loaded.connect(self._show)

    def _load(self):
        self.products.setPlainText("Loading…")
        client, url = self.controller.usgs.client, self.quake.detail_url

        def done(result, problem):
            try:
                self._loaded.emit(result, problem)
            except RuntimeError:
                pass

        self.controller.usgs.start()
        self.controller.usgs.submit(lambda: fetch_details(client, url), done)

    def _show(self, details, problem):
        if problem or details is None:
            self.products.setPlainText(f"Products are unavailable: {problem}")
            return
        parts = [f"<p>Products: {html.escape(', '.join(details['products']) or 'none')}</p>"]
        shake = details["shakemap"]
        if shake:
            if shake["max_mmi"]:
                parts.append(f"<p>ShakeMap maximum intensity (MMI): {html.escape(str(shake['max_mmi']))}</p>")
            for text, link in (("ShakeMap page", shake["page"]), ("ShakeMap intensity image", shake["image"])):
                if link and link.startswith("https://"):
                    parts.append(f"<p><a href='{html.escape(link, quote=True)}'>{text}</a></p>")
        else:
            parts.append("<p>No ShakeMap is available.</p>")
        if details["felt"] is not None:
            parts.append(f"<p>“Did You Feel It?” responses: {html.escape(str(details['felt']))}</p>")
        self.products.setHtml("".join(parts))
