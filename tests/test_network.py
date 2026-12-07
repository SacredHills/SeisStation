"""Station selection, picking, locating and the monitor, with synthetic data."""
import socket
import threading
import time

import numpy as np
import pytest

from app.app_config import defaults
from app.integrations import map_data
from app.models.station import Station
from app.network import associator
from app.network.monitor import NetworkMonitor
from app.network.picker import Picker
from app.network.seedlink import NetworkSource
from app.network.stations import RemoteStation, StationError, choose, parse_station_text, spread_out
from app.utilities.unit_conversion import haversine_km
from conftest import noise, segment, wait_for

HEADER = ("#Network|Station|Location|Channel|Latitude|Longitude|Elevation|Depth|Azimuth|Dip|"
          "SensorDescription|Scale|ScaleFreq|ScaleUnits|SampleRate|StartTime|EndTime\n")
HOME = Station("AM", "R0000", "00", 36.5, -119.5)


def line(sta, cha, lat, lon, loc=""):
    return f"CI|{sta}|{loc}|{cha}|{lat}|{lon}|0|0|0|-90|x|1|1|m/s|100.0|2010-01-01T00:00:00|\n"


def ring(count=16):
    rng = np.random.default_rng(4)
    return [RemoteStation("XT", f"S{i:02}", "", "HHZ", 36.5 + rng.uniform(-1.8, 1.8),
                          -119.5 + rng.uniform(-2.2, 2.2), 100.0, 10.0 * i) for i in range(count)]


def test_station_text_keeps_one_best_vertical_channel():
    text = HEADER + line("AAA", "EHZ", 36, -119) + line("AAA", "HHZ", 36, -119) + line("AAA", "HHN", 36, -119) \
        + line("BBB", "BHZ", 37, -120, "10") + line("BBB", "BHZ", 37, -120, "00") + "garbage|line\n"
    found = parse_station_text(text, 36.0, -119.0)
    assert [(s.code, s.channel, s.location) for s in found] == [("AAA", "HHZ", ""), ("BBB", "BHZ", "00")]
    assert found[0].distance_km == pytest.approx(0)
    only = parse_station_text(text, 36.0, -119.0, {"CI.AAA..EHZ"})
    assert [(s.code, s.channel) for s in only] == [("AAA", "EHZ")]     # what the server really carries
    with pytest.raises(StationError):
        parse_station_text("<html>error</html>", 0, 0)


def test_choice_is_spread_out():
    cluster = [RemoteStation("CI", f"C{i}", "", "HHZ", 36.0 + i * 0.001, -119.0, 100, i) for i in range(20)]
    far = [RemoteStation("CI", f"F{i}", "", "HHZ", 36.0 + i, -117.0, 100, 200 + i) for i in range(1, 4)]
    picked = choose(cluster + far, 6, 400)
    assert len(picked) == 6 and {"F1", "F2", "F3"} <= {s.code for s in picked}


def test_picker_finds_onset_once():
    rate = 100.0
    data = noise(90, rate)
    data[6000:6600] += noise(6, rate, 2000, seed=3)
    picker = Picker(5.0)
    picks = []
    for i in range(0, len(data), 100):
        picks += picker.process(segment(start=1000 + i / rate, data=data[i:i + 100]))
    assert len(picks) == 1 and picks[0] == pytest.approx(1060.0, abs=0.3)


def picks_for(stations, latitude, longitude, origin, reach=400, jitter=0.4, seed=2):
    rng = np.random.default_rng(seed)
    out = []
    for s in stations:
        d = haversine_km(latitude, longitude, s.latitude, s.longitude)
        if d < reach:
            t = origin + float(associator.travel_time(d)) + rng.normal(0, jitter)
            out.append(associator.Pick(s.key, s.latitude, s.longitude, t))
    return out


def active(stations):
    return [(s.key, s.latitude, s.longitude) for s in stations]


def test_locates_a_synthetic_source_despite_a_stray_pick():
    stations = ring()
    picks = picks_for(stations, 36.9, -119.0, 5000.0)
    picks.append(associator.Pick("XT.BAD", 36.0, -120.0, 4985.0))
    found = associator.locate(picks, active(stations), 5)
    assert haversine_km(36.9, -119.0, found.latitude, found.longitude) < 15
    assert found.origin == pytest.approx(5000.0, abs=2.0)
    assert all(p.station != "XT.BAD" for p in found.picks)


def test_unrelated_triggers_give_no_estimate():
    stations = ring()
    rng = np.random.default_rng(9)
    false = 0
    for _ in range(40):
        picks = [associator.Pick(s.key, s.latitude, s.longitude, rng.uniform(0, 100))
                 for s in rng.choice(np.array(stations, dtype=object), 8, replace=False)]
        false += associator.locate(picks, active(stations), 5) is not None
    assert false <= 1
    assert associator.locate(picks_for(stations, 36.9, -119.0, 0.0)[:4], active(stations), 5) is None


def test_wave_radius_grows_and_ends():
    p = [associator.wave_radius_km(t, "P") for t in (0, 10, 30, 60)]
    assert p == sorted(p) and p[0] == 0 and 300 < p[-1] < 500
    assert associator.wave_radius_km(60, "S") < p[-1]
    assert associator.wave_radius_km(5000, "P") is None
    waves = map_data.wave_geojson([(36.0, -119.0, 100.0, "estimate")], 140.0, associator.wave_radius_km)
    assert [f["properties"].get("phase") for f in waves["features"]] == ["P", "S", None]
    assert map_data.wave_geojson([(36.0, -119.0, 100.0, "usgs")], 9000.0,
                                 associator.wave_radius_km)["features"] == []


class _Source:
    def __init__(self, stations, callback, host, port):
        self.callback, self.message = callback, ""

    def start(self):
        pass

    def stop(self):
        pass


def test_monitor_estimates_once_from_streamed_waveforms():
    stations = ring()
    now = [2000.0]
    announced = []
    config = {**defaults()["network"], "max_stations": 16}
    monitor = NetworkMonitor(lambda: config, lambda: HOME, lambda e, new: announced.append(new),
                             clock=lambda: now[0], fetch=lambda *a: stations, source_factory=_Source,
                             lookup=lambda *a: None)
    monitor.start()
    assert wait_for(lambda: monitor.source is not None, 20)
    origin = 2040.0
    onsets = {p.station: p.time for p in picks_for(stations, 36.9, -119.0, origin, jitter=0.05)}
    for second in range(110):
        for i, s in enumerate(stations):
            data = noise(1, seed=1000 * i + second)
            start = 2000.0 + second
            onset = onsets.get(s.key)
            if onset is not None:
                k = int(max(0, (onset - start) * 100))
                if k < 100 and start < onset + 8:
                    data[k:] += noise(1, amplitude=3000, seed=i)[k:]
            monitor._segment("stations", segment(start=start, data=data, nslc=s.nslc, source="stations"))
        now[0] = 2001.0 + second
        monitor.tick()
    estimates = monitor.current_estimates()
    states = {state for _, state, _ in monitor.station_states()}
    monitor.add_home_segment(segment(start=2110.0, data=noise(1), nslc="AM.R0000.00.EHZ"))
    monitor.stop()
    assert len(estimates) == 1 and announced.count(True) == 1
    assert haversine_km(36.9, -119.0, estimates[0].latitude, estimates[0].longitude) < 20
    assert estimates[0].origin == pytest.approx(origin, abs=3)
    assert states <= {"live", "triggered", "silent"}


def test_monitor_needs_station_coordinates():
    monitor = NetworkMonitor(lambda: defaults()["network"], lambda: Station("AM", "R0000", "00"))
    monitor.start()
    assert not monitor.running and "latitude" in monitor.status


def test_multi_station_handshake_against_a_server():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    commands = []

    def serve():
        connection, _ = server.accept()
        buffered = b""
        with connection:
            while True:
                chunk = connection.recv(100)
                if not chunk:
                    return
                buffered += chunk
                while b"\r" in buffered:
                    command, buffered = buffered.split(b"\r", 1)
                    command = command.decode().strip()
                    commands.append(command)
                    if command == "HELLO":
                        connection.sendall(b"SeedLink v3.1 (test)\r\nTest\r\n")
                    elif command == "END":
                        time.sleep(1.0)
                        return
                    else:
                        connection.sendall(b"ERROR\r\n" if "NOPE" in command else b"OK\r\n")

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    stations = [RemoteStation("CI", "AAA", "", "HHZ", 0, 0), RemoteStation("CI", "NOPE", "", "HHZ", 0, 0),
                RemoteStation("US", "BBB", "00", "BHZ", 0, 0)]
    source = NetworkSource(stations, lambda *_: None, "127.0.0.1", server.getsockname()[1], timeout=3)
    source.start()
    assert wait_for(lambda: "END" in commands, 5)
    source.stop()
    server.close()
    assert commands == ["HELLO", "STATION AAA CI", "SELECT HHZ.D", "DATA", "STATION NOPE CI",
                        "STATION BBB US", "SELECT 00BHZ.D", "DATA", "END"]


def test_station_count_and_radius_are_not_capped(settings):
    settings.set("network", radius_km=20000.0, max_stations=0, min_stations=40)
    settings.set("map", local_radius_km=20000.0)
    assert settings.get("network", "radius_km") == 20000.0 and settings.get("network", "max_stations") == 0
    stations = ring(600)
    assert len(choose(stations, 0, 20000.0)) == 600                # 0 means every station found
    assert len(choose(stations, 500, 20000.0)) == 500
    assert len({s.key for s in choose(stations, 500, 20000.0)}) == 500


def test_far_away_noise_does_not_hide_a_nearby_source():
    near = ring()
    far = [RemoteStation("ZZ", f"F{i:03}", "", "HHZ", -40 + (i % 20) * 4.0, 20 + (i // 20) * 7.0, 100.0, 9000.0)
           for i in range(300)]
    origin = 5000.0
    monitor = NetworkMonitor(lambda: defaults()["network"], lambda: HOME, clock=lambda: origin + 90)
    monitor.stations = near + far
    rng = np.random.default_rng(8)
    for station in far:                                            # unrelated triggers around the world
        monitor._add_pick(associator.Pick(station.key, station.latitude, station.longitude,
                                          origin - 20 + float(rng.uniform(0, 80))))
    for pick in picks_for(near, 36.9, -119.0, origin, jitter=0.05):
        monitor._add_pick(pick)
    for station in near:
        monitor._last_data[station.key] = origin + 89
    for _ in range(40):                                            # a pass is limited in time
        monitor.tick()
        if monitor.estimates:
            break
    found = monitor.current_estimates()
    assert found and abs(found[0].latitude - 36.9) < 0.2 and abs(found[0].longitude + 119.0) < 0.2


def test_stations_are_spaced_out_beyond_the_keep_all_radius():
    def st(code, lat, d):
        return RemoteStation("AM", code, "00", "EHZ", lat, -117.0, 100, d)
    stations = [st("FAR", 34.6, 66.0), st("NEAR", 34.0, 1.0), st("CLOSE", 34.01, 2.0),     # CLOSE: 1 km from NEAR
                st("OK", 34.2, 22.0), st("FARTWIN", 34.605, 66.5)]                          # FARTWIN: 0.5 km from FAR
    assert [s.code for s in spread_out(stations, 16.09)] == ["NEAR", "OK", "FAR"]
    assert [s.code for s in spread_out(stations, 16.09, 30.0)] == ["NEAR", "CLOSE", "OK", "FAR"]
    assert len(spread_out(stations, 0)) == 5


def test_following_map_stays_on_a_possible_earthquake_for_a_minute():
    from types import SimpleNamespace as NS
    from app.ui.map_view import MapView
    fits, refreshed, resets = [], [], []
    estimate = NS(origin=1000.0, latitude=34.0, longitude=-117.0, updated=1010.0, ident="x")
    view = NS(map=NS(fit=lambda *box: fits.append(box)), selected_event=None, newest=None, _held=None,
              settings=NS(get=lambda *a: "follow_newest"), zoom=NS(suspended=False, reset=lambda: resets.append(1)),
              refresh=lambda: refreshed.append(1))
    monitor = NS(current_estimates=lambda: [estimate])
    MapView.follow_estimate(view, 1020.0, monitor)
    MapView.follow_estimate(view, 1030.0, monitor)
    assert len(fits) == 1 and not refreshed                       # went there once
    MapView.follow_estimate(view, 1080.0, monitor)                # a minute after the last estimate
    assert resets and refreshed
    view._held = None
    view.newest = NS(time=990.0)                                  # a listed report of the same event
    MapView.follow_estimate(view, 1020.0, monitor)
    assert len(fits) == 1


def test_magnitude_colours_in_the_list():
    from app.ui.map_view import magnitude_color
    assert magnitude_color(0.0) == magnitude_color(2.4) == "#22c55e"
    assert magnitude_color(2.5) == magnitude_color(5.0) == "#f59e0b"
    assert magnitude_color(5.1) == "#ef4444" and magnitude_color(None) == "#9ca3af"


def test_nearest_town_label():
    from app.integrations import places
    assert places.label(33.95, -117.4).startswith("near Riverside, California")
    assert places.nearest(48.85, 2.35)[0].startswith("Paris")
    assert places.label(33.93, -117.55).startswith("near Norco, California")


def test_only_recently_streaming_stations_are_live():
    from app.network.stations import parse_live
    text = ("FDSN:AM_R1111_00_E_H_Z/MSEED 2024-01-01T00:00:00.0Z 2026-12-06T20:59:00.0Z\\n".replace("\\n", "\n") +
            "FDSN:AM_OLD01_00_E_H_Z/MSEED 2024-01-01T00:00:00.0Z 2026-11-01T00:00:00.0Z\n")
    from datetime import datetime, timezone
    now = datetime(2026, 12, 6, 21, 0, tzinfo=timezone.utc).timestamp()
    assert parse_live(text, now) == {"AM.R1111.00.EHZ"}


def test_source_outside_the_network_is_not_reported():
    stations = ring()
    # a source far to the north of every station: all of them lie to its south
    outside = [s for s in stations if s.latitude < 36.0]
    picks = picks_for(outside, 39.5, -119.0, 5000.0, reach=2000)
    assert associator.locate(picks, active(outside), 5) is None
