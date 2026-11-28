"""Recursive STA/LTA on the squared signal, computed incrementally.

    sta[i] = a*x[i]² + (1-a)*sta[i-1],  a = 1/nsta     (likewise for lta)

The first ``nlta`` samples are a warm-up: both averages are initialised from
their mean energy and the ratio is reported as 0, suppressing start-up and
post-gap transients.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import lfilter


class StaLta:
    def __init__(self, sta_seconds: float, lta_seconds: float, rate: float):
        self.nsta = max(1, int(round(sta_seconds * rate)))
        self.nlta = max(self.nsta + 1, int(round(lta_seconds * rate)))
        self.reset()

    def reset(self) -> None:
        self.warm = 0
        self.energy = 0.0
        self.sta = self.lta = 0.0

    @property
    def ready(self) -> bool:
        return self.warm >= self.nlta

    def process(self, x: np.ndarray) -> np.ndarray:
        power = np.asarray(x, dtype=float) ** 2
        ratio = np.zeros(len(power))
        start = 0
        if self.warm < self.nlta:
            start = min(len(power), self.nlta - self.warm)
            self.energy += float(power[:start].sum())
            self.warm += start
            if self.warm >= self.nlta:
                self.sta = self.lta = self.energy / self.nlta
        rest = power[start:]
        if len(rest):
            values = []
            for n, last in ((self.nsta, self.sta), (self.nlta, self.lta)):
                a = 1.0 / n
                out, _ = lfilter([a], [1.0, a - 1.0], rest, zi=[(1.0 - a) * last])
                values.append(out)
            self.sta, self.lta = float(values[0][-1]), float(values[1][-1])
            ratio[start:] = values[0] / np.maximum(values[1], 1e-12)
        return ratio
