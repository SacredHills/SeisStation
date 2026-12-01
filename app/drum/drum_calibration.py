"""Waveform samples -> stylus deflection in millimetres.

1. counts - zero offset
2. optional auto-zero: subtract the trailing mean over ``auto_zero_seconds``
3. instrument calibration
      physical input:  value = counts / sensitivity * calibration_factor
                       mm    = value * mm_per_unit
      counts input:    mm    = counts * mm_per_count
4. display only: mm *= stylus_gain * needle_sensitivity * amplitude_gain
5. optional pen dynamics: second order low pass (natural frequency, damping ratio)
6. + needle zero adjustment, limited to the maximum deflection (with full travel
   only the edges of the paper stop it)

Both filters are finite impulse response, so a sample's deflection depends only
on a fixed amount of preceding data and is reproducible on replay.
"""
from __future__ import annotations

import functools

import numpy as np
from scipy import signal

from app.models.calibration_profile import CalibrationProfile

MAX_PEN_SECONDS = 2.0


@functools.lru_cache(maxsize=64)
def pen_kernel(rate: float, frequency: float, damping: float) -> np.ndarray:
    if damping <= 0:
        return np.ones(1)
    frequency = min(frequency, 0.45 * rate)
    wn = 2 * np.pi * frequency
    wn = 2 * rate * np.tan(wn / (2 * rate))          # pre-warp for the bilinear transform
    b, a = signal.bilinear([wn ** 2], [1.0, 2 * damping * wn, wn ** 2], fs=rate)
    length = int(min(MAX_PEN_SECONDS, 8.0 / (min(damping, 1.0) * wn) + 0.1) * rate) + 1
    impulse = np.zeros(length)
    impulse[0] = 1.0
    response = signal.lfilter(b, a, impulse)
    return response / response.sum()


def history_seconds(drum: dict) -> float:
    return drum["auto_zero_seconds"] + (MAX_PEN_SECONDS if drum["damping"] > 0 else 0.0)


def mm_per_count(profile: CalibrationProfile) -> float:
    if profile.input_units == "physical":
        return profile.calibration_factor / profile.sensitivity * profile.mm_per_unit
    return profile.mm_per_count


def display_gain(profile: CalibrationProfile, drum: dict) -> float:
    return profile.stylus_gain * profile.needle_sensitivity * drum["amplitude_gain"]


def deflection_mm(data: np.ndarray, rate: float, profile: CalibrationProfile, drum: dict) -> np.ndarray:
    """``data`` is one continuous stretch of counts, including any history."""
    x = np.asarray(data, dtype=float) - profile.zero_offset_counts
    if not len(x):
        return x
    window = int(round(drum["auto_zero_seconds"] * rate))
    if window > 1:
        total = np.concatenate([[0.0], np.cumsum(x)])
        index = np.arange(1, len(x) + 1)
        first = np.maximum(index - window, 0)
        x = x - (total[index] - total[first]) / (index - first)
    mm = x * mm_per_count(profile) * display_gain(profile, drum)
    kernel = pen_kernel(rate, drum["pen_frequency"], drum["damping"])
    if len(kernel) > 1:
        padded = np.concatenate([np.full(len(kernel) - 1, mm[0]), mm])
        mm = signal.oaconvolve(padded, kernel, mode="valid") if len(mm) > 2000 else np.convolve(padded, kernel, "valid")
    # with full travel no sample needs to go further than the paper is wide; the edges stop it
    limit = drum["width_mm"] if drum["full_travel"] else drum["max_deflection_mm"]
    return np.clip(mm + drum["zero_adjust_mm"], -limit, limit)
