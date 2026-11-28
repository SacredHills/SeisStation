"""Station event detection from per-channel STA/LTA triggers.

An event opens when enough channels (1, or the coincidence count) have a trigger
that lasted the minimum duration. It closes once every channel has been below the
deactivation threshold for the separation time. No magnitude is estimated: the
amplitudes are uncalibrated for that purpose.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

import numpy as np

from app.models.seismic_event import SeismicEvent
from app.models.waveform import Segment
from app.processing.filtering import StreamingFilter
from app.processing.sta_lta import StaLta

log = logging.getLogger(__name__)
OVERRIDABLE = ("sta_seconds", "lta_seconds", "on_threshold", "off_threshold", "min_trigger_seconds",
               "filter_enabled", "filter_low", "filter_high", "clip_level")


@dataclass
class Trigger:
    """One channel's trigger episode."""
    nslc: str
    on: float
    off: float | None = None
    peak_ratio: float = 0.0
    peak_amplitude: float = 0.0
    confirmed: bool = False
    clipped: bool = False
    gap: bool = False


class _Channel:
    def __init__(self, nslc: str, rate: float, config: dict):
        self.nslc, self.rate, self.config = nslc, rate, config
        self.stalta = StaLta(config["sta_seconds"], config["lta_seconds"], rate)
        self.new_filter()
        self.next_time: float | None = None
        self.baseline = 0.0
        self.trigger: Trigger | None = None
        self.last_ratio = 0.0
        self.updated = 0.0

    def new_filter(self):
        c = self.config
        self.filter = StreamingFilter(c["filter_low"], c["filter_high"], self.rate) if c["filter_enabled"] else None
        self.mean = None

    def reset(self):
        self.stalta.reset()
        self.new_filter()


class EventDetector:
    def __init__(self, config: dict, on_event=None, clock=time.monotonic):
        """``on_event(kind, event)`` with kind "start", "end" or "cancel"."""
        self.on_event = on_event or (lambda kind, event: None)
        self.clock = clock
        self.event: SeismicEvent | None = None
        self.triggers: list[Trigger] = []
        self.last_off = 0.0
        self._channels: dict[str, _Channel] = {}
        self.configure(config)

    def configure(self, config: dict) -> None:
        """New settings take effect immediately (channels warm up again)."""
        self.finish(gap=False)
        self.config = dict(config)
        try:
            overrides = json.loads(self.config.get("channel_overrides") or "{}")
            assert isinstance(overrides, dict)
        except (ValueError, AssertionError):
            log.error("Per-channel detection overrides are not valid JSON; ignoring them")
            overrides = {}
        self.overrides = overrides
        self.monitored = {c.strip().upper() for c in self.config["channels"].split(",") if c.strip()}
        self._channels.clear()
        self.triggers.clear()

    def channel_config(self, channel: str) -> dict:
        merged = dict(self.config)
        merged.update({k: v for k, v in self.overrides.get(channel, {}).items() if k in OVERRIDABLE})
        merged["off_threshold"] = min(merged["off_threshold"], merged["on_threshold"])
        return merged

    def ratio(self, nslc: str) -> float:
        channel = self._channels.get(nslc)
        return channel.last_ratio if channel else 0.0

    @property
    def required_channels(self) -> int:
        return int(self.config["coincidence_channels"]) if self.config["coincidence_enabled"] else 1

    def process(self, seg: Segment) -> None:
        if not self.config["enabled"] or (self.monitored and seg.channel not in self.monitored):
            return
        channel = self._channels.get(seg.nslc)
        if channel is None or abs(channel.rate - seg.sample_rate) > 1e-6:
            channel = self._channels[seg.nslc] = _Channel(seg.nslc, seg.sample_rate,
                                                          self.channel_config(seg.channel))
        if channel.next_time is not None:
            if seg.start < channel.next_time - 0.5 * seg.delta:
                return  # late data: already past this point in the detector
            if seg.start > channel.next_time + 0.5 * seg.delta:
                self._interrupt(channel)
        channel.updated = self.clock()
        if not np.isfinite(seg.data).all():  # invalid samples are treated like a gap
            self._interrupt(channel)
            return
        step = max(1, int(seg.sample_rate))  # evaluate event state at least once per second
        for i in range(0, seg.npts, step):
            piece = seg.slice_index(i, i + step)
            channel.next_time = piece.end
            self._run(channel, piece)
            self._update_event()

    def _run(self, channel: _Channel, seg: Segment) -> None:
        config = channel.config
        raw = seg.data.astype(float)
        if channel.mean is None:
            channel.mean = float(raw.mean())
            channel.baseline = channel.mean
        # remove the (slowly tracked) offset so the energy ratio reflects motion
        values = raw - channel.mean
        channel.mean += min(1.0, seg.npts / (channel.rate * 60.0)) * (raw.mean() - channel.mean)
        filtered = channel.filter(values) if channel.filter else values
        ratio = channel.stalta.process(filtered)
        channel.last_ratio = float(ratio[-1])
        clipped = np.abs(raw) >= config["clip_level"]
        i = 0
        while i < len(ratio):
            trig = channel.trigger
            if trig is None:
                hits = np.nonzero(ratio[i:] >= config["on_threshold"])[0]
                if not len(hits):
                    channel.baseline = float(np.mean(raw[i:]))
                    break
                i += int(hits[0])
                trig = channel.trigger = Trigger(seg.nslc, seg.start + i / seg.sample_rate)
            below = np.nonzero(ratio[i:] < config["off_threshold"])[0]
            stop = i + int(below[0]) if len(below) else len(ratio)
            if stop > i:
                trig.peak_ratio = max(trig.peak_ratio, float(ratio[i:stop].max()))
                trig.peak_amplitude = max(trig.peak_amplitude,
                                          float(np.abs(raw[i:stop] - channel.baseline).max()))
                trig.clipped |= bool(clipped[i:stop].any())
            end_time = seg.start + stop / seg.sample_rate
            if not trig.confirmed and end_time - trig.on >= config["min_trigger_seconds"]:
                trig.confirmed = True
                self.triggers.append(trig)
            if len(below):
                trig.off = end_time
                channel.trigger = None
                i = stop
            else:
                break

    def _interrupt(self, channel: _Channel) -> None:
        trig = channel.trigger
        if trig:
            trig.off = channel.next_time
            trig.gap = True
            channel.trigger = None
        channel.reset()

    def _watermark(self) -> float:
        newest = max((c.next_time or 0.0) for c in self._channels.values())
        recent = [c.next_time for c in self._channels.values() if c.next_time and newest - c.next_time < 10]
        return min(recent, default=newest)

    def _update_event(self) -> None:
        if self.event is None:
            self._maybe_open()
        if self.event is None:
            return
        event, config = self.event, self.config
        window = [t for t in self.triggers if t.off is None or t.off >= event.start]
        for t in window:
            event.peak_ratio = max(event.peak_ratio, t.peak_ratio)
            if t.nslc not in event.channels:
                event.channels.append(t.nslc)
            if t.peak_amplitude > event.peak_amplitude:
                event.peak_amplitude, event.nslc = t.peak_amplitude, t.nslc
            event.clipped |= t.clipped
            event.data_gap |= t.gap
        now = self._watermark()
        if any(t.off is None for t in window):
            if now - event.start >= config["max_event_seconds"]:
                self._close(now)
            return
        self.last_off = max(t.off for t in window)
        if now - self.last_off >= config["separation_seconds"]:
            self._close(self.last_off)

    def _maybe_open(self) -> None:
        need = self.required_channels
        span = self.config["coincidence_seconds"]
        # forget triggers too old to take part in a coincidence
        if self.triggers and self._channels:
            now = self._watermark()
            self.triggers = [t for t in self.triggers if t.off is None or now - t.off <= span]
        ordered = sorted(self.triggers, key=lambda t: t.on)
        for i, first in enumerate(ordered):
            group = {t.nslc: t for t in ordered[i:] if t.on - first.on <= span}
            if len(group) >= need:
                self.triggers = [t for t in ordered if t.on >= first.on]
                self.event = SeismicEvent(None, first.nslc, first.on, channels=sorted(group),
                                          simulated=first.nslc.startswith("XX.SIMUL"))
                self.on_event("start", self.event)
                return

    def _close(self, end: float) -> None:
        event, self.event = self.event, None
        event.end = max(end, event.start)
        self.triggers = [t for t in self.triggers if t.off is None]
        for channel in self._channels.values():  # a forced close must not instantly retrigger
            if channel.trigger:
                channel.trigger = None
                channel.reset()
        self.triggers.clear()
        short = event.end - event.start < self.config["min_event_seconds"]
        self.on_event("cancel" if short and not event.data_gap else "end", event)

    def tick(self, stale_seconds: float = 15.0) -> None:
        """Close an event whose data stream stopped."""
        if self.event and self._channels:
            if all(self.clock() - c.updated > stale_seconds for c in self._channels.values()):
                self.finish(gap=True)

    def finish(self, gap: bool = True) -> None:
        if getattr(self, "event", None):
            self.event.data_gap |= gap
            for channel in self._channels.values():
                if channel.trigger:
                    channel.trigger.off = channel.next_time
            self._update_event()
            if self.event:
                ends = [c.next_time for c in self._channels.values() if c.next_time]
                self._close(self.last_off if self.last_off > self.event.start else max(ends, default=self.event.start))
