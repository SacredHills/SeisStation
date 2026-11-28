"""Alert sounds. A default two-tone chime is generated on first use."""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from app.audio.wav_exporter import write_wav

log = logging.getLogger(__name__)


def default_sound(folder: Path) -> Path:
    path = Path(folder) / "alert.wav"
    if not path.exists():
        rate = 22050
        t = np.arange(int(rate * 0.35)) / rate
        envelope = np.minimum(1, np.minimum(t / 0.02, (t[-1] - t) / 0.05))
        tones = [0.6 * envelope * np.sin(2 * np.pi * f * t) for f in (880.0, 660.0, 880.0)]
        write_wav(path, np.concatenate(tones), rate)
    return path


class SoundAlerts:
    """Must be used from the Qt GUI thread."""

    def __init__(self, settings, folder: Path):
        self.settings = settings
        self.folder = Path(folder)
        self._effect = None

    def source(self) -> Path:
        custom = self.settings.get("alerts", "sound_file")
        if custom and Path(custom).is_file():
            return Path(custom)
        if custom:
            log.warning("Custom alert sound %s not found; using the default", custom)
        return default_sound(self.folder)

    def play(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QSoundEffect
        if self._effect is None:
            self._effect = QSoundEffect()
        url = QUrl.fromLocalFile(str(self.source()))
        if self._effect.source() != url:
            self._effect.setSource(url)
        self._effect.setVolume(self.settings.get("alerts", "volume"))
        self._effect.play()

    def stop(self) -> None:
        if self._effect:
            self._effect.stop()
