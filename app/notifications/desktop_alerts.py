"""Desktop pop-ups through the system tray (works while minimised)."""
from __future__ import annotations

import logging

from PySide6.QtWidgets import QSystemTrayIcon

log = logging.getLogger(__name__)


class DesktopAlerts:
    def __init__(self, tray: QSystemTrayIcon | None):
        self.tray = tray

    @property
    def available(self) -> bool:
        return bool(self.tray) and QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()

    def show(self, title: str, message: str) -> None:
        if self.available:
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Warning, 15000)
        else:
            log.warning("No system tray notifications available: %s - %s", title, message)
