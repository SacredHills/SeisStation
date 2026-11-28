"""All internal times are UTC POSIX seconds (float)."""
from __future__ import annotations

import time
from datetime import datetime, timezone


def now() -> float:
    return time.time()


def to_datetime(t: float) -> datetime:
    return datetime.fromtimestamp(t, tz=timezone.utc)


def iso(t: float, millis: bool = True) -> str:
    text = to_datetime(t).strftime("%Y-%m-%dT%H:%M:%S.%f")
    return (text[:-3] if millis else text[:-7]) + "Z"


def display(t: float) -> str:
    return to_datetime(t).strftime("%Y-%m-%d %H:%M:%S UTC")


def parse_iso(text: str) -> float:
    value = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()
