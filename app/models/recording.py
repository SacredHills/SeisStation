from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Recording:
    id: int | None
    kind: str                      # "continuous" | "manual" | "event" | "import"
    path: str
    start: float
    end: float | None = None
    channels: list[str] = field(default_factory=list)
    status: str = "recording"      # recording | complete | interrupted | failed
    event_id: int | None = None
    simulated: bool = False
