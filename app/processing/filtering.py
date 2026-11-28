"""Butterworth band-pass filtering (display and detection copies only)."""
from __future__ import annotations

import numpy as np
from scipy import signal


def design_bandpass(low: float, high: float, rate: float, order: int = 4) -> np.ndarray | None:
    """Second order sections, with corners clamped to what the sample rate allows."""
    nyquist = rate / 2.0
    high = min(high, 0.95 * nyquist)
    low = max(low, 1e-3)
    if low >= high:
        return None
    return signal.butter(order, [low, high], btype="bandpass", fs=rate, output="sos")


def zero_phase(data: np.ndarray, low: float, high: float, rate: float) -> np.ndarray:
    """Forward-backward filter for display. Returns the input if it is too short."""
    sos = design_bandpass(low, high, rate)
    if sos is None or len(data) <= 3 * (2 * len(sos) + 1):
        return np.asarray(data, dtype=float)
    return signal.sosfiltfilt(sos, np.asarray(data, dtype=float))


class StreamingFilter:
    """Causal filter carrying its state across packets of one continuous stream."""

    def __init__(self, low: float, high: float, rate: float):
        self.sos = design_bandpass(low, high, rate)
        self.zi = None

    def __call__(self, data: np.ndarray) -> np.ndarray:
        data = np.asarray(data, dtype=float)
        if self.sos is None or not len(data):
            return data
        if self.zi is None:  # start in steady state at the first value to limit the transient
            self.zi = signal.sosfilt_zi(self.sos) * data[0]
        out, self.zi = signal.sosfilt(self.sos, data, zi=self.zi)
        return out
