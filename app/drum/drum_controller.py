"""Keeps the paper in step with a data buffer, for live view or playback."""
from __future__ import annotations

import math
from dataclasses import dataclass

from app.drum import trace_renderer
import numpy as np

from app.drum.drum_animation import STALL, DrumClock
from app.drum.drum_calibration import history_seconds
from app.drum.drum_geometry import ChartGeometry
from app.drum.paper_surface import PaperSurface
from app.drum.stylus import StylusPose, stylus_pose
from app.models.calibration_profile import CalibrationProfile

NETWORK_STALL = 90.0         # network stations send long packets: wait longer before turning without them
SCALE_SECONDS = 5.0          # data needed to choose the trace size for a network station
TYPICAL_MM = 0.8             # where its usual background (90th percentile) is drawn


@dataclass(frozen=True)
class DrumState:
    time: float
    angle: float
    pose: StylusPose
    channel: str
    texture_revision: int


class DrumController:
    def __init__(self, buffer, drum: dict, profile: CalibrationProfile):
        self.buffer = buffer
        self.playback = None
        self.network = False                 # showing a network station instead of the user's own
        self._scale = None                   # (mm per count, zero offset) chosen for such a station
        self.clock = DrumClock()
        self.configure(drum, profile)

    def configure(self, drum: dict, profile: CalibrationProfile) -> None:
        previous = getattr(self, "geometry", None)
        self.drum, self.base_profile = dict(drum), profile
        self.profile = self._effective_profile()
        self.geometry = ChartGeometry.from_settings(self.drum)
        layout = lambda g: (g.rpm, g.circumference_mm, g.width_mm, g.advance_mm, g.chart_mode)
        if previous is None or self.drum["sheet_start"] != "left edge":
            self._anchor = None              # (re)choose where the sheet begins
        elif layout(previous) != layout(self.geometry):
            self._anchor = "now"             # a new layout starts again at the left
        elif isinstance(self._anchor, float):
            self.geometry = self.geometry.anchored_at(self._anchor)
        self.surface = PaperSurface(self.geometry, self.drum)
        self._painted = 0
        self._signature = None

    def set_source(self, buffer, playback=None, network: bool = False) -> None:
        self.buffer, self.playback, self.network = buffer, playback, network
        self._scale = None
        self.profile = self._effective_profile()
        self.clock.stall = NETWORK_STALL if network else STALL
        self.clock.reset()
        self.restart_sheet(None)

    def _effective_profile(self) -> CalibrationProfile:
        """The user's calibration describes their own instrument, not a network station."""
        if not self.network:
            return self.base_profile
        per_count, offset = self._scale or (0.0, 0.0)
        return CalibrationProfile(name="Automatic (network station)", input_units="counts",
                                  mm_per_count=per_count, zero_offset_counts=offset,
                                  stylus_gain=self.base_profile.stylus_gain,
                                  needle_sensitivity=self.base_profile.needle_sensitivity)

    def _choose_scale(self, nslc: str) -> None:
        """Size a network station's trace from its own data, once, so the chart stays consistent."""
        segments = self.buffer.get(nslc) if nslc else []
        if sum(s.npts * s.delta for s in segments) < SCALE_SECONDS:
            return
        offset = float(np.median(np.concatenate([s.data for s in segments])))
        spread = np.concatenate([np.abs(s.data - np.median(s.data)) for s in segments])
        typical = max(float(np.percentile(spread, 90)), 1.0)
        self._scale = (TYPICAL_MM / typical, offset)
        self.profile = self._effective_profile()
        self.surface.sheet = None            # repaint with the chosen size

    def restart_sheet(self, anchor="now") -> None:
        """Forget where the sheet began; "now" starts it at the current time."""
        self._anchor = anchor
        self.geometry = ChartGeometry.from_settings(self.drum)
        self.surface.geometry = self.geometry
        self.surface.sheet = None

    def _place_sheet(self, t: float, bounds) -> None:
        """In "left edge" mode, pick the time that sits at the left end of the paper."""
        if self.drum["sheet_start"] != "left edge":
            return
        if isinstance(self._anchor, float) and t >= self._anchor - self.geometry.period:
            return
        if bounds is None:
            return                           # wait for data before fixing the start
        if self.playback:
            start = self.playback.start
        elif self._anchor == "now" or t - bounds[0] >= self.geometry.sheet_seconds:
            start = t
        else:
            start = bounds[0]                # show everything already received
        self.geometry = self.geometry.anchored_at(start)
        self._anchor = self.geometry.first_revolution * self.geometry.period
        self.surface.geometry = self.geometry
        self.surface.sheet = None

    @property
    def channel(self) -> str:
        channels = self.buffer.channels()
        if self.network:                     # the channel setting belongs to the user's own station
            return channels[0] if channels else ""
        wanted = self.drum["channel"].strip()
        if wanted:
            return next((c for c in channels if c == wanted or c.endswith("." + wanted)), "")
        return next((c for c in channels if c.endswith("HZ")), channels[0] if channels else "")

    def update(self) -> DrumState:
        nslc = self.channel
        if self.network and self._scale is None:
            self._choose_scale(nslc)
        bounds = self.buffer.bounds(nslc) if nslc else None
        if self.playback:
            t = self.playback.position
        else:
            t = self.clock.now(bounds[1] if bounds else None)
        self._place_sheet(t, bounds)
        geometry, surface = self.geometry, self.surface
        sheet = geometry.sheet_of(t)
        simulated = nslc.startswith("XX.SIMUL")
        column = geometry.period / surface.width
        sheet_first = int(math.floor(geometry.sheet_start(sheet) / column + 0.5))
        data_end = min(t, bounds[1]) if bounds else sheet_first * column
        last = int(math.floor(data_end / column + 1e-6))      # only complete columns
        # Late or newly loaded data inside the painted area forces a repaint.
        redraw = (surface.sheet != sheet or surface.simulated != simulated or last < self._painted - 2
                  or self._history_changed(self._history(nslc, sheet)))
        if redraw:
            surface.new_sheet(sheet, simulated)
            self._painted = sheet_first
        history = history_seconds(self.drum) + 1.0
        if nslc and last > self._painted:
            segments = self.buffer.get(nslc, self._painted * column - history, last * column + column)
            trace_renderer.paint(surface, segments, self.profile, self.drum, self._painted, last)
            self._painted = last
        self._signature = self._history(nslc, sheet)
        recent = self.buffer.get(nslc, t - history, t + 0.5) if nslc else []
        pose = stylus_pose(t, recent, self.profile, self.drum, geometry)
        return DrumState(t, geometry.angle_degrees(t), pose, nslc, surface.revision)

    def _history(self, nslc: str, sheet: int):
        """What the buffer holds for the part of the sheet that is already painted."""
        if not nslc:
            return ("", (), None)
        start = self.geometry.sheet_start(sheet)
        painted = self._painted * self.geometry.period / self.surface.width
        segments = self.buffer.get(nslc, start, painted) if painted > start else []
        gaps = tuple((a.end, b.start) for a, b in zip(segments, segments[1:])
                     if b.start - a.end > 0.5 * a.delta)
        return (nslc, gaps, segments[0].start if segments else None)

    def _history_changed(self, signature) -> bool:
        old = self._signature
        if old is None:
            return False
        if old[0] != signature[0]:
            return True
        filled = bool(set(old[1]) - set(signature[1]))
        earlier = signature[2] is not None and (old[2] is None or signature[2] < old[2] - 1e-6)
        return filled or earlier
