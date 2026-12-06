"""The most recent earthquake in large type, for the header bar."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from app.utilities.time_utils import iso
from app.utilities.unit_conversion import haversine_km


def newest_quake(events):
    """The latest event that USGS lists as an earthquake (not a blast or other source), or None."""
    return max((e for e in events if e.event_type == "earthquake"), key=lambda e: e.time, default=None)


def age(seconds: float) -> str:
    minutes = int(max(0.0, seconds) // 60)
    if minutes < 1:
        return "less than a minute ago"
    if minutes < 60:
        return f"{minutes} min ago"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {minutes} min ago"
    days = hours // 24
    return "1 day ago" if days == 1 else f"{days} days ago"


def magnitude_color(magnitude) -> str:
    """Earthquake list: green below 2.5, orange from 2.5 to 5, red above 5."""
    if magnitude is None:
        return "#9ca3af"
    return "#22c55e" if magnitude < 2.5 else "#f59e0b" if magnitude <= 5.0 else "#ef4444"


def caption(scope: str) -> str:
    return "Latest local earthquake" if scope == "local" else f"Latest earthquake {scope}"


def describe(event, station, now: float, scope: str = "worldwide") -> tuple[str, str]:
    """(headline, details). The magnitude comes first so that it is never cut off."""
    magnitude = "M ?" if event.magnitude is None else f"M {event.magnitude:.1f}"
    details = [f"{caption(scope)} (USGS)", age(now - event.time), f"{iso(event.time)[11:19]} UTC"]
    if event.depth_km is not None:
        details.append(f"{event.depth_km:.0f} km deep")
    if station.has_coordinates:
        km = haversine_km(station.latitude, station.longitude, event.latitude, event.longitude)
        details.append(f"{km:,.0f} km away")
    return f"{magnitude}  ·  {event.place or 'unnamed location'}", " · ".join(details)


class ElidedLabel(QLabel):
    """One centred line that shortens with "…" and never forces the window wider."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        size.setWidth(0)
        return size

    def paintEvent(self, _event):
        painter = QPainter(self)
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)


class LatestQuake(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.headline = ElidedLabel()
        self.headline.setObjectName("latest")
        self.details = ElidedLabel()
        self.details.setObjectName("dim")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(0)
        layout.addWidget(self.headline)
        layout.addWidget(self.details)

    def show_event(self, event, station, now: float, scope: str = "worldwide", status: str = "") -> None:
        if event is None:
            headline = "No local earthquakes to show" if scope == "local" else f"No earthquakes to show {scope}"
            details = f"With the current map filters · {status}"
        else:
            headline, details = describe(event, station, now, scope)
        # the headline takes the colour of the earthquake list: green, orange or red by magnitude
        colour = "" if event is None else f"color: {magnitude_color(event.magnitude)};"
        if colour != self.headline.styleSheet():
            self.headline.setStyleSheet(colour)
        for label, text in ((self.headline, headline), (self.details, details)):
            if text != label.text():
                label.setText(text)
                label.setToolTip(text)
