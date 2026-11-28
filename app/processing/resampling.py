"""Display decimation and audio-quality resampling."""
from __future__ import annotations

from fractions import Fraction

import numpy as np
from scipy import signal


def minmax_envelope(t: np.ndarray, y: np.ndarray, max_points: int) -> tuple[np.ndarray, np.ndarray]:
    """Reduce points for drawing while keeping every peak (min and max per bin)."""
    n = len(y)
    if n <= max_points or max_points < 4:
        return t, y
    size = int(np.ceil(n / (max_points // 2)))
    full = n // size
    blocks = y[:full * size].reshape(full, size)
    base = np.arange(full) * size
    lo, hi = base + blocks.argmin(axis=1), base + blocks.argmax(axis=1)
    index = np.sort(np.concatenate([lo, hi]))
    if full * size < n:
        tail = y[full * size:]
        extra = full * size + np.array(sorted({int(tail.argmin()), int(tail.argmax())}))
        index = np.concatenate([index, extra])
    return t[index], y[index]


def resample_ratio(data: np.ndarray, ratio: float) -> np.ndarray:
    """Band-limited resampling by ``output_rate / input_rate``."""
    fraction = Fraction(ratio).limit_denominator(2000)
    if fraction <= 0:
        raise ValueError("ratio too small")
    return signal.resample_poly(data, fraction.numerator, fraction.denominator)
