"""Seismic sonification: ground motion data played faster so it becomes audible.

This is NOT a microphone recording of an earthquake.

* Time compression ``speed``: the data are played ``speed`` times faster, which
  also raises every frequency by that factor.
* ``playback_rate``: playing the samples at fewer per second than the output
  rate slows the sound and lowers its pitch by the same factor.
* ``pitch``: additional frequency factor applied without changing the duration
  (phase vocoder).
The result is peak-normalised, then multiplied by ``gain`` and clipped. The
source data are never modified.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

from app.processing.resampling import resample_ratio

MAX_OUTPUT_SECONDS = 1200


def phase_vocoder(x: np.ndarray, stretch: float, n: int = 2048) -> np.ndarray:
    """Time-stretch by ``stretch`` (>1 is longer) keeping frequencies."""
    hop = n // 4
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    window = np.hanning(n)
    frames = np.array([np.fft.rfft(window * x[i:i + n]) for i in range(0, len(x) - n + 1, hop)])
    positions = np.arange(0, len(frames) - 1, 1.0 / stretch)
    if not len(positions):
        return x
    expected = 2 * np.pi * hop * np.arange(n // 2 + 1) / n
    phase = np.angle(frames[0])
    out = np.zeros(len(positions) * hop + n)
    norm = np.zeros_like(out)
    for k, position in enumerate(positions):
        i, frac = int(position), position % 1.0
        magnitude = (1 - frac) * np.abs(frames[i]) + frac * np.abs(frames[i + 1])
        out[k * hop:k * hop + n] += window * np.fft.irfft(magnitude * np.exp(1j * phase))
        norm[k * hop:k * hop + n] += window ** 2
        delta = np.angle(frames[i + 1]) - np.angle(frames[i]) - expected
        phase += expected + delta - 2 * np.pi * np.round(delta / (2 * np.pi))
    return out / np.maximum(norm, 1e-3)


def assemble(segments) -> tuple[np.ndarray, float, float]:
    """One channel on a continuous time axis (gaps become silence). Returns (data, rate, start)."""
    segments = sorted(segments, key=lambda s: s.start)
    if not segments:
        raise ValueError("no data to play")
    if len({s.nslc for s in segments}) != 1:
        raise ValueError("choose a single channel")
    rate = segments[0].sample_rate
    if any(abs(s.sample_rate - rate) > 1e-6 for s in segments):
        raise ValueError("sample rate changes within the selection")
    start = segments[0].start
    end = max(s.end for s in segments)
    total = int(round((end - start) * rate))
    if total > 20_000_000:
        raise ValueError("selection too long for audio playback")
    out = np.zeros(total)
    for s in segments:
        values = s.data.astype(float) - np.mean(s.data)
        ramp = min(len(values) // 2, int(rate * 0.1))
        if ramp:
            taper = np.linspace(0, 1, ramp)
            values[:ramp] *= taper
            values[-ramp:] *= taper[::-1]
        i = int(round((s.start - start) * rate))
        n = min(len(values), total - i)
        out[i:i + n] = values[:n]
    return out, rate, start


def slow_factor(playback_rate: str | float, out_rate: int) -> float:
    """How many times slower a playback sample rate sounds ("normal" = 1; never faster)."""
    if playback_rate == "normal":
        return 1.0
    return max(1.0, out_rate / float(playback_rate))


def sonify(segments, speed: float = 100.0, pitch: float = 1.0, gain: float = 1.0,
           out_rate: int = 44100, slow: float = 1.0) -> np.ndarray:
    data, rate, _ = assemble(segments)
    if len(data) / rate / speed * slow > MAX_OUTPUT_SECONDS:
        raise ValueError("audio would exceed 20 minutes; increase time compression or the playback rate")
    if len(data) < 4:
        raise ValueError("selection too short")
    if len(data) > 30:
        sos = signal.butter(2, min(0.1, rate / 10), "highpass", fs=rate, output="sos")
        data = signal.sosfiltfilt(sos, data)
    # stretched here, so the sound device always receives its normal output rate
    audio = resample_ratio(data, out_rate * slow / (rate * speed))
    if abs(pitch - 1.0) > 1e-3:
        length = len(audio)
        audio = resample_ratio(phase_vocoder(audio, pitch), 1.0 / pitch)[:length]
        audio = np.pad(audio, (0, length - len(audio)))
    peak = np.max(np.abs(audio)) if len(audio) else 0
    if peak > 0:
        audio = audio / peak * 0.9
    return np.clip(audio * gain, -1.0, 1.0)
