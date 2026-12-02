"""Integration: UDP packets in -> detection -> recording -> matching, no UI."""
import socket
import time

import numpy as np

from app.acquisition.simulation import SyntheticGenerator
from app.acquisition.udp_parser import format_packet
from app.app_controller import AppController
from app.models.seismic_event import SeismicEvent
from app.models.usgs_event import UsgsEvent
from app.processing import event_matcher
from app.recording.recording_manager import load_info
from app.recording.sac_importer import load_files
from conftest import wait_for


def test_full_pipeline_over_udp(tmp_path):
    controller = AppController(home=tmp_path / "app")
    controller.settings.set("usgs", enabled=False)
    controller.settings.set("station", code="R1234", latitude=0.0, longitude=0.0)
    controller.settings.set("detection", lta_seconds=10.0, separation_seconds=15.0)
    controller.settings.set("recording", pre_trigger_seconds=5.0, post_trigger_seconds=5.0, flush_seconds=0.5, continuous=True)
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    controller.settings.set("connection", mode="udp", udp_host="127.0.0.1", udp_port=port)
    t0 = float(int(time.time()) - 200)
    generator = SyntheticGenerator(100, noise=50, seed=3)
    generator.inject("earthquake", t0 + 40)
    data = generator.samples(t0, 12000)
    p, _ = event_matcher.travel_times(5.0, 10.0)
    controller.repos.usgs.upsert([UsgsEvent("synthetic1", t0 + 40 - p, 0.0, 5.0, 10.0, 6.0)])
    controller.connect_station()
    try:
        source = controller.acquisition.sources["udp"]
        assert wait_for(lambda: source.bound_port)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for i in range(0, len(data), 25):
            sender.sendto(format_packet("EHZ", t0 + i / 100, data[i:i + 25]), ("127.0.0.1", port))
            if i % 1000 == 0:
                time.sleep(0.02)
        assert wait_for(lambda: controller.repos.events.search() and
                        controller.repos.events.search()[0].recording_status == "complete", 30)
        (event,) = controller.repos.events.search()
        assert abs(event.start - (t0 + 40)) < 1.5
        assert wait_for(lambda: controller.repos.associations.for_event(event.id), 30)
        assert controller.repos.associations.for_event(event.id)[0]["category"] == "Potential match"
        info = load_info(event.recording_path)
        assert abs(info["start_epoch"] - (event.start - 5)) < 0.05
        (saved,) = load_files([f"{event.recording_path}/EHZ.sac"])
        i = int(round((saved.start - t0) * 100))
        assert np.array_equal(saved.data.astype(np.int32), data[i:i + saved.npts])
        assert controller.repos.alerts.history()
        assert controller.acquisition.status()["sources"]["udp"]["samples"] == 12000
    finally:
        controller.shutdown()
    continuous = load_files(sorted((controller.settings.recordings_dir() / "continuous").rglob("*.mseed")))
    assert sum(s.npts for s in continuous) == 12000


def test_old_matches_with_tiny_distant_quakes_are_removed_at_start(tmp_path):
    first = AppController(home=tmp_path / "app")
    first.repos.usgs.upsert([UsgsEvent("tiny", 1000.0, 61.0, -151.0, 10.0, 1.6),
                             UsgsEvent("near", 1000.0, 34.0, -118.0, 10.0, 4.1)])
    match = event_matcher.Match
    event = SeismicEvent(None, "AM.R0000.00.EHZ", 1030.0, 1040.0)
    first.repos.events.save(event)
    first.repos.associations.replace(event.id, [
        match("tiny", event_matcher.POSSIBLE, 0.2, 3500.0, 1500.0, None, ""),
        match("near", event_matcher.POTENTIAL, 0.9, 200.0, 1030.0, None, "")])
    first.shutdown()
    again = AppController(home=tmp_path / "app")
    try:
        assert [m["usgs_id"] for m in again.repos.associations.for_event(event.id)] == ["near"]
    finally:
        again.shutdown()
