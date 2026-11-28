"""SIMULATION MODE: synthetic waveforms for testing. Never real ground motion.

Simulated streams use network ``XX`` and station ``SIMUL`` and carry
``source="simulation"`` everywhere downstream.
"""
from __future__ import annotations

import queue
import time

import numpy as np

from app.acquisition.source import Source, State
from app.models.station import Station
from app.models.waveform import Segment, make_nslc

KINDS = {
    "small_impulse": "Small impulse",
    "large_impulse": "Large impulse",
    "sine": "Sine wave (5 Hz, 20 s)",
    "multi": "Multiple frequencies (2, 8, 20 Hz)",
    "earthquake": "Earthquake-like signal",
    "gap": "Data gap (8 s)",
    "packet_loss": "Packet loss (30 %, 20 s)",
    "interrupt": "Interrupted connection (15 s)",
}


class SyntheticGenerator:
    """Deterministic for a given seed; time is expressed in seconds of signal."""

    def __init__(self, rate: float = 100.0, noise: float = 60.0, seed: int = 1):
        self.rate = rate
        self.noise = noise
        self.rng = np.random.default_rng(seed)
        self.signals: list[tuple[str, float]] = []  # (kind, start time)

    def inject(self, kind: str, t: float) -> None:
        if kind not in KINDS:
            raise ValueError(kind)
        self.signals.append((kind, t))

    def active(self, kind: str, t: float, duration: float) -> bool:
        return any(k == kind and s <= t < s + duration for k, s in self.signals)

    def samples(self, t0: float, n: int, phase: float = 0.0) -> np.ndarray:
        t = t0 + np.arange(n) / self.rate
        y = self.rng.normal(0.0, self.noise, n) + 15.0 * self.noise * 0.05 * np.sin(2 * np.pi * 0.2 * t + phase)
        for kind, start in self.signals:
            x = t - start
            on = x >= 0
            if not on.any():
                continue
            if kind in ("small_impulse", "large_impulse"):
                amp = 900.0 if kind == "small_impulse" else 20000.0
                y[on] += amp * np.exp(-x[on] / 1.2) * np.sin(2 * np.pi * 7.0 * x[on])
            elif kind == "sine":
                on &= x < 20
                y[on] += 3000.0 * np.sin(2 * np.pi * 5.0 * x[on])
            elif kind == "multi":
                on &= x < 20
                y[on] += sum(a * np.sin(2 * np.pi * f * x[on]) for f, a in ((2, 1500), (8, 1000), (20, 600)))
            elif kind == "earthquake":
                xo = x[on]
                p = 2500 * np.minimum(xo / 0.5, 1) * np.exp(-xo / 9) * (
                    np.sin(2 * np.pi * 6.1 * xo + phase) + 0.5 * np.sin(2 * np.pi * 9.3 * xo))
                xs = np.clip(xo - 12.0, 0, None)
                s = 9000 * np.minimum(xs / 1.5, 1) * np.exp(-xs / 18) * (
                    np.sin(2 * np.pi * 2.3 * xs + phase) + 0.6 * np.sin(2 * np.pi * 3.7 * xs + 1))
                y[on] += p + s
        return np.clip(np.round(y), -8388608, 8388607).astype(np.int32)


class SimulationSource(Source):
    name = "simulation"
    PACKET = 25

    def __init__(self, channels, on_segment, rate: float = 100.0, seed: int = 1):
        station = Station(network="XX", code="SIMUL", location="00")
        wanted = [c for c in channels if c in ("EHZ", "EHN", "EHE")] or ["EHZ", "EHN", "EHE"]
        super().__init__(station, wanted, on_segment)
        self.rate = rate
        self.commands: queue.Queue = queue.Queue()
        self.generators = {c: SyntheticGenerator(rate, seed=seed + i) for i, c in enumerate(self.wanted)}

    def inject(self, kind: str) -> None:
        if kind not in KINDS:
            raise ValueError(kind)
        self.commands.put(kind)

    def run(self) -> None:
        t = float(int(time.time())) - 2.0
        step = self.PACKET / self.rate
        rng = np.random.default_rng(0)
        self.set_state(State.CONNECTED, "SIMULATION - synthetic data, not from a seismometer")
        while not self._stop.is_set():
            while not self.commands.empty():
                kind = self.commands.get()
                for gen in self.generators.values():
                    gen.inject(kind, t)
            wait = t + step - time.time()
            if wait > 0 and self._stop.wait(wait):
                break
            probe = next(iter(self.generators.values()))
            interrupted = probe.active("interrupt", t, 15)
            if interrupted:
                self.set_state(State.RECONNECTING, "SIMULATION - interrupted connection")
            else:
                self.set_state(State.CONNECTED, "SIMULATION - synthetic data, not from a seismometer")
            for i, (channel, gen) in enumerate(self.generators.items()):
                data = gen.samples(t, self.PACKET, phase=i * 2.1)
                if interrupted or gen.active("gap", t, 8):
                    continue
                if gen.active("packet_loss", t, 20) and rng.random() < 0.3:
                    continue
                s = self.station
                self.emit(Segment(make_nslc(s.network, s.code, s.location, channel), t, self.rate,
                                  data, self.name))
            t += step
