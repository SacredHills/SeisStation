"""Fixtures here are SYNTHETIC documents in the USGS GeoJSON layout (not real earthquakes)."""
import io
import json
import urllib.error
from urllib.parse import parse_qs, urlparse

import pytest

from app.integrations import usgs_event_details
from app.integrations.map_data import depth_color, events_geojson
from app.integrations.usgs_client import UsgsClient, UsgsError, parse_collection
from app.integrations.usgs_service import UsgsService
from app.models.station import Station


def feature(i="test1", **props):
    base = {"mag": 4.5, "place": "synthetic test location", "time": 1_750_000_000_000,
            "updated": 1_750_000_100_000, "status": "reviewed", "magType": "mb", "tsunami": 0,
            "types": ",origin,shakemap,", "type": "earthquake",
            "url": "https://earthquake.usgs.gov/earthquakes/eventpage/" + i,
            "detail": f"https://earthquake.usgs.gov/earthquakes/feed/v1.0/detail/{i}.geojson"}
    base.update(props)
    return {"type": "Feature", "id": i, "properties": base,
            "geometry": {"type": "Point", "coordinates": [-120.0, 36.0, 12.5]}}


def collection(*features):
    return {"type": "FeatureCollection", "features": list(features)}


class Response(io.BytesIO):
    status = 200


def client(payload=None, error=None):
    def opener(request, timeout):
        assert request.get_header("User-agent").startswith("SeisStation/")
        if error:
            raise error
        return Response(payload if isinstance(payload, bytes) else json.dumps(payload).encode())
    return UsgsClient(opener=opener)


def test_parse_and_missing_values_stay_missing():
    doc = collection(feature(), feature("test2", mag=None, types=",origin,"), {"id": "broken"},
                     feature("test3", status="deleted"))
    events, deleted, invalid = parse_collection(doc)
    first, second = sorted(events, key=lambda e: e.id)
    assert first.time == 1_750_000_000 and first.depth_km == 12.5 and first.has_shakemap
    assert second.magnitude is None and not second.has_shakemap
    assert deleted == ["test3"] and invalid == 1


def test_duplicates_keep_latest():
    doc = collection(feature(mag=4.0, updated=1), feature(mag=4.8, updated=2), feature(mag=4.1, updated=0))
    (event,), _, _ = parse_collection(doc)
    assert event.magnitude == 4.8


@pytest.mark.parametrize("kwargs", [
    {"error": TimeoutError()}, {"error": urllib.error.URLError("offline")},
    {"error": urllib.error.HTTPError("u", 503, "x", {}, None)}, {"payload": b"<html>"},
    {"payload": {"hello": 1}}])
def test_errors_become_usgs_errors(kwargs):
    with pytest.raises(UsgsError):
        client(**kwargs).fetch_feed("2.5_day")


def test_query_parameters():
    url = UsgsClient.build_query(start=0, end=3600, min_magnitude=2, max_depth=70, latitude=10,
                                 longitude=20, max_radius_km=500)
    q = parse_qs(urlparse(url).query)
    assert q["starttime"] == ["1970-01-01T00:00:00Z"] and q["maxradiuskm"] == ["500"]
    assert q["minmagnitude"] == ["2"] and q["format"] == ["geojson"]
    q = parse_qs(urlparse(UsgsClient.build_query(bbox=(-10, 10, 170, -170))).query)
    assert q["maxlongitude"] == ["190"]
    with pytest.raises(UsgsError):
        UsgsClient.build_query(max_radius_km=10)


def test_service_caches_and_survives_outage(repos, settings):
    updates = []
    service = UsgsService(repos.usgs, settings, client(collection(feature())),
                          lambda new, upd, feed: updates.append((len(new), upd, feed)))
    assert service.update_feed() and service.update_feed()
    assert updates == [(1, 0, True), (0, 0, True)] and repos.usgs.get("test1")
    service.client = client(error=urllib.error.URLError("offline"))
    assert not service.update_feed()
    assert "cached" in service.status and repos.usgs.get("test1")


def test_details_and_shakemap():
    doc = feature()
    doc["properties"]["products"] = {"shakemap": [{"preferredWeight": 1, "properties": {"maxmmi": "5.1"},
        "contents": {"download/intensity.jpg": {"url": "https://earthquake.usgs.gov/x.jpg"}}}]}
    result = usgs_event_details.parse_details(doc)
    assert result["shakemap"]["image"].endswith("x.jpg") and result["shakemap"]["max_mmi"] == "5.1"
    doc["properties"]["products"] = {}
    assert usgs_event_details.parse_details(doc)["shakemap"] is None
    with pytest.raises(UsgsError):
        usgs_event_details.fetch_details(client(doc), "https://example.com/x")


def test_map_features():
    events, _, _ = parse_collection(collection(feature()))
    data = events_geojson(events, Station(latitude=36, longitude=-121))
    properties = data["features"][0]["properties"]
    assert "km from station" in properties["summary"] and properties["color"] == depth_color(12.5)
    assert depth_color(None) != depth_color(0)


def test_a_cut_off_response_is_reported():
    import http.client

    def opener(*args, **kwargs):
        raise http.client.IncompleteRead(b"")

    with pytest.raises(UsgsError, match="cannot reach USGS"):
        UsgsClient(1, opener=opener).fetch_feed("all_day")


def test_shorter_update_interval_applies_straight_away(repos, settings, monkeypatch):
    import time as real

    from app.integrations import usgs_service
    now, polls = [1000.0], []

    class Clock:
        monotonic = staticmethod(lambda: now[0])
        time = staticmethod(real.time)

    monkeypatch.setattr(usgs_service, "time", Clock)
    settings.set("usgs", interval_seconds=3600)
    service = UsgsService(repos.usgs, settings, client(collection(feature())),
                          lambda new, upd, feed: polls.append(now[0]))

    def wait(count):
        end = real.monotonic() + 5
        while len(polls) < count and real.monotonic() < end:
            real.sleep(0.05)
        return len(polls)

    service.start()
    try:
        assert wait(1) == 1
        now[0] += 16
        real.sleep(1.3)
        assert len(polls) == 1                      # an hour has not passed
        settings.set("usgs", interval_seconds=15)
        assert wait(2) == 2
    finally:
        service.stop()
    settings.set("usgs", interval_seconds=10)
    assert settings.get("usgs", "interval_seconds") == 15      # held to the shortest allowed
