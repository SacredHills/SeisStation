"""Qt Multimedia playback of a sonified array (GUI thread)."""
from __future__ import annotations

import logging

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QTimer, Signal

from app.audio.wav_exporter import to_pcm16

log = logging.getLogger(__name__)


class AudioPlayer(QObject):
    position_changed = Signal(float)   # 0..1
    state_changed = Signal(str)        # stopped | playing | paused

    def __init__(self, parent=None):
        super().__init__(parent)
        self.loop = False
        self.state = "stopped"
        self.error = ""
        self._data = QByteArray()
        self._buffer: QBuffer | None = None
        self._sink = None
        self._rate = 44100
        self._offset = 0
        self._timer = QTimer(self, interval=50, timeout=self._poll)

    def load(self, samples, rate: int) -> None:
        self.stop()
        self._rate = int(rate)
        self._data = QByteArray(to_pcm16(samples))

    @property
    def duration(self) -> float:
        return self._data.size() / 2 / self._rate

    def play(self) -> bool:
        if self.state == "paused" and self._sink:
            self._sink.resume()
            self._set("playing")
            return True
        if self._data.isEmpty():
            return False
        return self._start(0)

    def _start(self, byte_offset: int) -> bool:
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            self.error = "No audio output device is available"
            log.warning(self.error)
            return False
        fmt = QAudioFormat()
        fmt.setSampleRate(self._rate)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._release()
        self._offset = byte_offset
        self._buffer = QBuffer(self)
        self._buffer.setData(self._data.mid(byte_offset))
        self._buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._sink = QAudioSink(device, fmt, self)
        self._sink.start(self._buffer)
        self.error = ""
        self._timer.start()
        self._set("playing")
        return True

    def pause(self) -> None:
        if self.state == "playing":
            self._sink.suspend()
            self._set("paused")

    def seek(self, fraction: float) -> None:
        offset = int(max(0.0, min(fraction, 0.999)) * self._data.size() / 2) * 2
        was_paused = self.state != "playing"
        if self._start(offset) and was_paused:
            self.pause()
        self.position_changed.emit(fraction)

    def stop(self) -> None:
        self._release()
        self._set("stopped")
        self.position_changed.emit(0.0)

    def _release(self) -> None:
        self._timer.stop()
        if self._sink:
            self._sink.stop()
            self._sink.deleteLater()
            self._sink = None
        if self._buffer:
            self._buffer.close()
            self._buffer.deleteLater()
            self._buffer = None

    def _poll(self) -> None:
        if not self._sink or self.state != "playing":
            return
        from PySide6.QtMultimedia import QtAudio
        played = self._offset + int(self._sink.processedUSecs() * 1e-6 * self._rate) * 2
        size = max(1, self._data.size())
        finished = self._sink.state() == QtAudio.State.IdleState and self._buffer.atEnd()
        if finished:
            if self.loop:
                self._start(0)
            else:
                self.stop()
            return
        self.position_changed.emit(min(1.0, played / size))

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.state_changed.emit(state)
