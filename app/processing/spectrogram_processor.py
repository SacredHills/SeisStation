"""STFT spectrogram (power spectral density in dB), aware of gaps.

Level = 10*log10(PSD) where PSD has units²/Hz (counts²/Hz unless a physical
scale is supplied).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import signal

WINDOWS = ("hann", "hamming", "blackman")


@dataclass
class Spectrogram:
    times: np.ndarray        # centre time of each column (uniform spacing)
    freqs: np.ndarray
    db: np.ndarray           # shape (len(freqs), len(times)); NaN where data are missing
    column_seconds: float


def compute(segments, t0: float, t1: float, *, fft_size: int = 256, overlap: float = 0.75,
            window: str = "hann", scale: float = 1.0, max_columns: int = 2000) -> Spectrogram | None:
    if window not in WINDOWS:
        raise ValueError(f"unsupported window {window}")
    segments = [s for s in segments if s.end > t0 and s.start < t1]
    if not segments:
        return None
    rate = segments[-1].sample_rate
    segments = [s for s in segments if abs(s.sample_rate - rate) < 1e-6]
    hop = max(1, int(round(fft_size * (1.0 - overlap))))
    # Limit work for long windows by widening the hop (columns stay evenly spaced).
    hop = max(hop, int(np.ceil((t1 - t0) * rate / max_columns)))
    column = hop / rate
    count = int((t1 - t0) / column + 1e-3)
    if count < 1:
        return None
    freqs = np.fft.rfftfreq(fft_size, 1.0 / rate)
    db = np.full((len(freqs), count), np.nan, dtype=np.float32)
    taper = signal.get_window(window, fft_size)
    norm = rate * np.sum(taper ** 2)
    centres = t0 + (np.arange(count) + 0.5) * column
    for seg in segments:
        if seg.npts < fft_size:
            continue
        starts = np.round((centres - seg.start) * rate - fft_size / 2).astype(np.int64)
        columns = np.nonzero((starts >= 0) & (starts + fft_size <= seg.npts))[0]
        if not len(columns):
            continue
        data = seg.data.astype(float) * scale
        for chunk in range(0, len(columns), 512):
            cols = columns[chunk:chunk + 512]
            frames = data[starts[cols][:, None] + np.arange(fft_size)]
            frames -= frames.mean(axis=1, keepdims=True)
            power = np.abs(np.fft.rfft(frames * taper, axis=1)) ** 2 / norm
            power[:, 1:-1 if fft_size % 2 == 0 else None] *= 2  # one sided
            db[:, cols] = (10 * np.log10(power + 1e-30)).T
    return Spectrogram(centres, freqs, db, column)


def to_log_frequency(spec: Spectrogram, fmin: float, fmax: float, rows: int = 256):
    """Resample rows onto a logarithmic frequency axis for drawing."""
    fmin = max(fmin, spec.freqs[1])
    target = np.logspace(np.log10(fmin), np.log10(max(fmax, fmin * 1.01)), rows)
    index = np.clip(np.searchsorted(spec.freqs, target), 1, len(spec.freqs) - 1)
    index -= (target - spec.freqs[index - 1]) < (spec.freqs[index] - target)
    return target, spec.db[index, :]
