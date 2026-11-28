"""Appearance settings with colour presets."""
from __future__ import annotations

from app.ui.general_settings import SectionPage
from app.ui.widgets import button, row

PRESETS = {"Deep blue": ("#2f6fed", "#7c6cf2"), "Violet": ("#7457e8", "#3b82f6"),
           "Teal": ("#0f8f8a", "#5b8def"), "Amber": ("#b7791f", "#7c6cf2")}


class AppearancePage(SectionPage):
    section = "appearance"
    intro = "Waveform and spectrogram colours are set on their own pages."

    def extra(self):
        buttons = [button(name, lambda _=False, c=colors: self._apply(*c)) for name, colors in PRESETS.items()]
        self.layout_.addLayout(row(*buttons))

    def _apply(self, accent, secondary):
        self.settings.set("appearance", accent=accent, secondary=secondary)
        self.refresh()
