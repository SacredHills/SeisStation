import numpy as np
import pytest

from app.processing import spectrogram_processor as sp
from conftest import T0, segment


def sine(frequency, seconds=20, rate=100.0, amplitude=1000.0):
    t = np.arange(int(seconds * rate)) / rate
    return amplitude * np.sin(2 * np.pi * frequency * t)


@pytest.mark.parametrize("window", sp.WINDOWS)
@pytest.mark.parametrize("frequency", [1.5625, 12.5, 37.5])
def test_peak_at_known_frequency(window, frequency):
    result = sp.compute([segment(data=sine(frequency))], T0, T0 + 20, fft_size=256, window=window)
    column = result.db[:, result.db.shape[1] // 2]
    assert result.freqs[np.nanargmax(column)] == pytest.approx(frequency, abs=100 / 256)


def test_two_tones_and_density_calibration():
    data = sine(5, amplitude=100) + sine(20, amplitude=100)
    result = sp.compute([segment(data=data)], T0, T0 + 20, fft_size=512)
    power = np.nanmean(10 ** (result.db / 10), axis=1)
    peaks = sorted(result.freqs[np.argsort(power)[-8:]])
    assert any(abs(f - 5) < 0.4 for f in peaks) and any(abs(f - 20) < 0.4 for f in peaks)
    # Parseval: integrated PSD equals the signal variance (2 * 100^2 / 2)
    assert power.sum() * (100 / 512) == pytest.approx(10_000, rel=0.03)


def test_matches_scipy_psd():
    from scipy import signal
    data = np.random.default_rng(1).normal(0, 10, 256)
    _, _, ref = signal.spectrogram(data, 100, window="hann", nperseg=256, noverlap=0, detrend="constant")
    result = sp.compute([segment(data=data)], T0, T0 + 2.56, fft_size=256, overlap=0.0)
    assert np.allclose(10 ** (result.db[:, 0] / 10), ref[:, 0], rtol=1e-3)


def test_gap_columns_are_blank_and_time_aligned():
    parts = [segment(T0, data=sine(5, 5)), segment(T0 + 10, data=sine(5, 5))]
    result = sp.compute(parts, T0, T0 + 15, fft_size=128)
    inside_gap = (result.times > T0 + 5) & (result.times < T0 + 10)
    assert np.isnan(result.db[:, inside_gap]).all()
    middle = (result.times > T0 + 11) & (result.times < T0 + 14)
    assert np.isfinite(result.db[:, middle]).all()


def test_long_windows_limit_columns_and_log_axis():
    result = sp.compute([segment(data=sine(5, 600))], T0, T0 + 600, fft_size=256, max_columns=500)
    assert result.db.shape[1] <= 500
    freqs, image = sp.to_log_frequency(result, 0.5, 50, rows=100)
    assert freqs[0] == pytest.approx(0.5) and freqs[-1] == pytest.approx(50) and image.shape[0] == 100
