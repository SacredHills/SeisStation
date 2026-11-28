import json

import pytest

from app.integrations import map_data
from app.models.station import Station
from app.models.usgs_event import UsgsEvent
from app.utilities.unit_conversion import haversine_km

STATION = Station("AM", "R0000", "00", 37.9, -122.1)


def quake(ident, t, lat, lon):
    return UsgsEvent(ident, t, lat, lon, 10.0, 3.0)


def test_radius_circle_has_requested_radius():
    ring = map_data.radius_circle(60.0, 10.0, 500.0)["features"][0]["geometry"]["coordinates"]
    for lon, lat in ring[::10]:
        assert haversine_km(60.0, 10.0, lat, lon) == pytest.approx(500.0, rel=1e-3)


def test_fit_bounds_takes_short_way_across_antimeridian():
    west, _, east, _ = map_data.fit_bounds([(179.0, 0.0), (-179.0, 1.0)])
    assert east - west < 10


def test_auto_zoom_moves_once_and_respects_manual_interaction():
    now = [0.0]
    zoom = map_data.AutoZoom(lambda: now[0])
    events = [quake("a", 1, 38, -122)]
    args = ("fit_all", "world", events, STATION, None, 300)
    assert zoom.next_view(*args)
    assert zoom.next_view(*args) is None            # unchanged target: leave the view alone
    zoom.interacted()
    events.append(quake("b", 2, -20, -70))
    assert zoom.next_view(*args) is None            # the person is exploring
    now[0] = zoom.suspend_seconds + 1
    assert zoom.next_view(*args)


@pytest.mark.parametrize("mode", ["off", "fit_selected"])
def test_auto_zoom_without_target_does_nothing(mode):
    assert map_data.AutoZoom().next_view(mode, "world", [], STATION, None, 300) is None


def test_follow_newest_and_local_radius():
    zoom = map_data.AutoZoom()
    events = [quake("old", 1, 0, 0), quake("new", 2, 10, 20)]
    _, (west, south, east, north) = zoom.next_view("follow_newest", "world", events, STATION, None, 300)
    assert west < 20 < east and south < 10 < north
    _, (west, south, east, north) = zoom.next_view("fit_radius", "local", events, STATION, None, 300)
    assert west < STATION.longitude < east and north - south == pytest.approx(5.4, abs=0.1)


def test_labels_do_not_overlap_and_respect_zoom():
    labels = [[0, 0, "First", 1.0, "city"], [0.001, 0, "Hidden by first", 1.0, "city"],
              [5, 5, "Second", 2.0, "city"], [8, 8, "Needs more zoom", 9.0, "city"]]
    args = (lambda lon, lat: (lon * 20 + 10, 190 - lat * 20), 400, 200, lambda text, kind: (60, 12))
    assert [t for *_, t, _ in map_data.visible_labels(labels, 3.0, *args)] == ["First", "Second"]
    assert map_data.visible_labels(labels, 0.5, *args) == []


def test_detail_data_has_state_lines_and_places():
    from app.integrations.map_provider import detail_path
    detail = json.loads(detail_path().read_text(encoding="utf-8"))
    assert len(detail["states"]["features"]) > 1000 and detail["counties"]["features"]
    names = {(item[2], item[4]) for item in detail["labels"]}
    assert {("California", "state"), ("Los Angeles", "city")} <= names
    zooms = [item[3] for item in detail["labels"]]
    assert zooms == sorted(zooms)
