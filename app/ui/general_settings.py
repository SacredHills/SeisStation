"""Settings pages generated from the settings schema."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from app.app_config import SCHEMA
from app.ui.widgets import Background, SettingEditor, button, confirm, error, row


class SectionPage(QScrollArea):
    """Every field of one settings section, saved as soon as it is changed."""
    section = ""
    intro = ""

    def __init__(self, controller, section: str = "", parent=None):
        super().__init__(parent)
        self.controller = controller
        self.settings = controller.settings
        self.section = section or self.section
        self.editors: dict[str, SettingEditor] = {}
        body = QWidget()
        body.setMaximumWidth(1000)
        self.layout_ = QVBoxLayout(body)
        title, fields = SCHEMA[self.section]
        heading = QLabel(f"<h2>{title}</h2>")
        self.layout_.addWidget(heading)
        if self.intro:
            intro = QLabel(self.intro)
            intro.setWordWrap(True)
            self.layout_.addWidget(intro)
        box = QGroupBox("Settings")
        form = QFormLayout(box)
        for field in fields:
            editor = SettingEditor(self.settings, self.section, field)
            self.editors[field.key] = editor
            label = QLabel(field.label)
            label.setToolTip(field.help)
            form.addRow(label, editor)
            if field.help:
                hint = QLabel(field.help)
                hint.setWordWrap(True)
                hint.setObjectName("dim")
                form.addRow("", hint)
        self.layout_.addWidget(box)
        self.extra()
        self.layout_.addLayout(row(button("Restore defaults for this page", self._restore)))
        self.layout_.addStretch(1)
        self.setWidget(body)
        self.setWidgetResizable(True)

    def extra(self) -> None:
        """Page specific controls."""

    def refresh(self) -> None:
        for editor in self.editors.values():
            editor.refresh()

    def _restore(self) -> None:
        if confirm(self, "Restore the default values on this page?"):
            self.settings.restore_defaults(self.section)
            self.refresh()


class GeneralPage(SectionPage):
    section = "general"
    intro = "Settings are saved automatically."

    def extra(self):
        box = QGroupBox("Configuration profiles")
        layout = QVBoxLayout(box)
        layout.addLayout(row(button("Export all settings…", self.export),
                             button("Import settings…", self.import_)))
        self.layout_.addWidget(box)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export settings", "seisstation-settings.json",
                                              "JSON (*.json)")
        if path:
            try:
                self.settings.export_profile(Path(path))
            except OSError as exc:
                error(self, str(exc))

    def import_(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import settings", "", "JSON (*.json)")
        if path:
            try:
                self.settings.import_profile(Path(path))
            except ValueError as exc:
                error(self, str(exc))


class UsgsPage(SectionPage):
    section = "usgs"
    intro = "Earthquake information comes from the U.S. Geological Survey and is cached on this computer."

    def extra(self):
        self.status = QLabel(self.controller.usgs.status)
        self.status.setWordWrap(True)
        self.layout_.addLayout(row(button("Update now", self.update_now)))
        self.layout_.addWidget(self.status)

    def update_now(self):
        self.status.setText("Requesting…")
        self.controller.usgs.start()
        self.controller.usgs.refresh()

    def refresh(self):
        super().refresh()
        self.status.setText(self.controller.usgs.status)


class AlertsPage(SectionPage):
    section = "alerts"
    intro = ("Alerts work while the window is minimised. Silencing an alert never stops recording, and "
             "recording does not depend on alerts being enabled.")

    def __init__(self, controller, test_sound, stop_sound, parent=None):
        self._test, self._stop = test_sound, stop_sound
        super().__init__(controller, parent=parent)

    def extra(self):
        self.layout_.addLayout(row(button("Play alert sound", self._test), button("Stop sound", self._stop)))


class StoragePage(SectionPage):
    section = "storage"

    def extra(self):
        self.worker = Background(self)
        self.status = QLabel(f"Database: {self.controller.db.path}")
        self.status.setWordWrap(True)
        self.layout_.addLayout(row(button("Back up database now", self.backup)))
        self.layout_.addWidget(self.status)

    def backup(self):
        def done(path, problem):
            self.status.setText(f"Backup failed: {problem}" if problem else f"Backup written to {path}")

        self.worker.run(self.controller.db.backup, done)


class NetworkPage(SectionPage):
    section = "network"
    intro = ("Streams open, near real-time data from professional stations around your station, shows them "
             "on the map and estimates where a sudden shared signal came from. Estimates are automatic, "
             "unconfirmed, carry no magnitude and can be wrong. This is not an earthquake early warning "
             "system. Data: EarthScope Data Services and the contributing seismic networks.")


class SettingsView(QWidget):
    def __init__(self, pages: list[QWidget], parent=None):
        super().__init__(parent)
        self.list = QListWidget()
        self.list.setFixedWidth(220)
        self.stack = QStackedWidget()
        self.pages = {}
        for page in pages:
            self.list.addItem(SCHEMA[page.section][0])
            self.stack.addWidget(page)
            self.pages[page.section] = page
        self.list.currentRowChanged.connect(self._show)
        layout = QHBoxLayout(self)
        layout.addWidget(self.list)
        layout.addWidget(self.stack, 1)
        self.list.setCurrentRow(0)

    def _show(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.stack.currentWidget().refresh()

    def open_page(self, section: str) -> None:
        self.list.setCurrentRow(list(self.pages).index(section))

    def settings_changed(self, section: str, keys) -> None:
        if section in self.pages:
            self.pages[section].refresh()
