"""A *local* detection. Kept strictly separate from USGS catalogue events."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SeismicEvent:
    id: int | None
    nslc: str
    start: float
    end: float | None = None
    peak_amplitude: float = 0.0        # counts, after removing the pre-trigger mean
    peak_ratio: float = 0.0
    channels: list[str] = field(default_factory=list)
    clipped: bool = False
    data_gap: bool = False
    simulated: bool = False
    recording_path: str = ""
    recording_status: str = "none"     # none | recording | complete | interrupted | failed
    review_status: str = "unreviewed"  # unreviewed | confirmed | noise
    notes: str = ""

    @property
    def duration(self) -> float | None:
        return None if self.end is None else self.end - self.start
