"""Row <-> model conversion."""
from __future__ import annotations

import json

from app.models.recording import Recording
from app.models.seismic_event import SeismicEvent
from app.models.usgs_event import UsgsEvent


def event_from_row(row) -> SeismicEvent:
    data = dict(row)
    data["channels"] = json.loads(data["channels"])
    for key in ("clipped", "data_gap", "simulated"):
        data[key] = bool(data[key])
    return SeismicEvent(**data)


def usgs_from_row(row) -> UsgsEvent:
    data = dict(row)
    data["tsunami"] = bool(data["tsunami"])
    data["has_shakemap"] = bool(data["has_shakemap"])
    return UsgsEvent(**data)


def recording_from_row(row) -> Recording:
    data = dict(row)
    data["channels"] = json.loads(data["channels"])
    data["simulated"] = bool(data["simulated"])
    return Recording(**data)
