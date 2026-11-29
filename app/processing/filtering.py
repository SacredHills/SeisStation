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


def warmup_seconds(low: float) -> float:
    """Earlier data to run through the filter so its start-up has died away."""
    return min(120.0, max(10.0, 8.0 / max(low, 1e-3)))


class StreamingFilter:
    """Causal filter carrying its state across packets of one continuous stream.

    Causal means each output depends only on earlier input, so a sample already
    drawn does not change when newer data arrives.
    """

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
