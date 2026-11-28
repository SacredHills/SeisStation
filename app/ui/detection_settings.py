"""STA/LTA detection settings."""
from __future__ import annotations

import json

from PySide6.QtWidgets import QLabel

from app.ui.general_settings import SectionPage


def problems(cfg: dict) -> list[str]:
    out = []
    if cfg["sta_seconds"] >= cfg["lta_seconds"]:
        out.append("The STA window must be shorter than the LTA window.")
    if cfg["off_threshold"] >= cfg["on_threshold"]:
        out.append("The deactivation threshold should be below the trigger threshold.")
    if cfg["filter_enabled"] and cfg["filter_low"] >= cfg["filter_high"]:
        out.append("The low filter corner must be below the high corner.")
    try:
        overrides = json.loads(cfg["channel_overrides"] or "{}")
        if not isinstance(overrides, dict) or not all(isinstance(v, dict) for v in overrides.values()):
            raise ValueError
    except ValueError:
        out.append("Per-channel overrides are not valid JSON objects; they are ignored.")
    if cfg["coincidence_enabled"]:
        count = len([c for c in cfg["channels"].split(",") if c.strip()])
        if count < cfg["coincidence_channels"]:
            out.append("Coincidence needs at least as many monitored channels as the number required.")
    return out


class DetectionPage(SectionPage):
    section = "detection"
    intro = ("The detector reports unusual signal energy (STA/LTA). It cannot tell earthquakes from traffic or "
             "footsteps by itself and does not estimate magnitude.")

    def extra(self):
        self.warnings = QLabel()
        self.warnings.setWordWrap(True)
        self.layout_.addWidget(self.warnings)
        self._check()

    def refresh(self):
        super().refresh()
        self._check()

    def _check(self):
        found = problems(self.settings.section("detection"))
        self.warnings.setText("\n".join("⚠ " + p for p in found) or "✔ Configuration is consistent.")
