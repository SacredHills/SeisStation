"""Turn raw source state and stream statistics into the status shown to users."""
from __future__ import annotations

import time

from app.acquisition.source import Source, State

LATENCY_WARNING = 15.0
PROBLEM_MEMORY = 15.0


def effective_state(source: Source, stale_after: float = 10.0, now: float | None = None) -> tuple[State, str]:
    now = time.time() if now is None else now
    if source.state not in (State.CONNECTED, State.NO_DATA):
        return source.state, source.message
    totals = source.validator.totals()
    if totals["last_received"] and now - totals["last_received"] > stale_after:
        return State.NO_DATA, f"No data for {now - totals['last_received']:.0f} s"
    if source.state == State.CONNECTED:
        if totals["latency"] > LATENCY_WARNING:
            return State.WARNING, f"Latency {totals['latency']:.1f} s (check the Shake and PC clocks)"
        if now - source.validator.last_problem < PROBLEM_MEMORY:
            return State.WARNING, "Recent data gap or invalid data"
    return source.state, source.message
