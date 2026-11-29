"""Showing another live station on the main waveform, spectrogram and drum."""
import time

import numpy as np

from app.app_config import defaults
from app.app_controller import AppController
from app.drum.drum_controller import DrumController
from app.drum.drum_calibration import mm_per_count
from app.integrations.usgs_client import UsgsClient
from app.models.calibration_profile import CalibrationProfile
from app.acquisition.data_buffer import DataBuffer

import test_ui
from conftest import segment, wait_for
from test_network import _Source, ring
from test_ui import pump

window = test_ui.window             # the main window fixture


def noisy(nslc, start, seconds, size=40000, offset=250000):
    data = (offset + np.random.default_rng(int(start)).normal(0, size, int(seconds * 100))).astype(np.int32)
    return segment(start=start, data=data, nslc=nslc, source="stations")


def use_fake_network(controller, stations):
    controller.settings.set("station", latitude=36.0, longitude=-119.0)
    monitor = controller.network
    monitor.fetch, monitor.source_factory = lambda *a: stations, _Source
    monitor.lookup = lambda *a: None
    controller.settings.set("network", enabled=True, max_stations=0)
    assert wait_for(lambda: monitor.source is not None, 30)
    return monitor


def test_chosen_station_keeps_history_and_only_changes_the_display(tmp_path):
    controller = AppController(tmp_path, usgs_client=UsgsClient(1))
    heard = []
    controller.subscribe(lambda topic, payload: topic == "main_station" and heard.append(payload))
    try:
        controller.show_station("XX.A")          # live stations are off
        assert controller.main_station == "" and controller.live_source() == (controller.buffer, False)
        stations = ring()
        monitor = use_fake_network(controller, stations)
        first, other = stations[0], stations[1]
        now = time.time()
        monitor._segment("stations", noisy(first.nslc, now - 40, 20))
        controller.show_station(first.key)
        buffer, network = controller.live_source()
        assert network and buffer.channels() == [first.nslc]        # starts with what was held
        monitor._segment("stations", noisy(first.nslc, now - 20, 20))
        monitor._segment("stations", noisy(other.nslc, now - 20, 20))
        assert buffer.channels() == [first.nslc]
        assert buffer.bounds()[1] - buffer.bounds()[0] > 39.9
        assert buffer.seconds == controller.buffer.seconds and controller.buffer.channels() == []
        assert monitor.delay(first.key) < 10 and heard == [first.key]
        assert controller.repos.preferences.get("ui.main_station") == first.key
        controller.settings.set("network", enabled=False)
        assert controller.main_station == "" and heard == [first.key, ""]
    finally:
        controller.shutdown()


def test_drum_sizes_a_network_station_from_its_own_data(qapp):
    nslc = "CI.AAA..HHZ"
    buffer = DataBuffer(600.0)
    home = CalibrationProfile(input_units="physical", needle_sensitivity=2.0)
    drum = {**defaults()["drum"], "channel": "EHZ", "auto_zero_seconds": 0.0}
    controller = DrumController(buffer, drum, home)
    controller.set_source(buffer, network=True)
    now = time.time()
    buffer.add(noisy(nslc, now - 3, 2))
    assert controller.update().channel == nslc          # the home channel setting does not hide it
    assert mm_per_count(controller.profile) == 0         # too little data to choose a size yet
    buffer.add(noisy(nslc, now - 1, 30))
    state = controller.update()
    typical = 40000 * 1.645                              # 90th percentile of the test noise
    assert 0.7 < typical * mm_per_count(controller.profile) < 0.9
    assert abs(state.pose.deflection_mm) < drum["max_deflection_mm"]     # the large offset is removed
    chosen = controller.profile.mm_per_count
    buffer.add(noisy(nslc, now + 29, 10, size=400000))
    controller.update()
    controller.configure(drum, home)
    assert controller.profile.mm_per_count == chosen     # one size for the whole chart
    assert controller.profile.needle_sensitivity == 2.0
    controller.set_source(DataBuffer(600.0))
    assert controller.profile is home and controller.channel == ""


def test_main_displays_follow_the_selected_station(qapp, window):
    controller = window.controller
    window.digital.waveform.settings.set("waveform", hidden_channels="HHZ", units="physical")
    stations = ring()
    monitor = use_fake_network(controller, stations)
    window.update_status()
    box = window.header.show_box
    assert box.count() == len(stations) + 1 and box.currentData() == ""
    first = stations[0]
    box.setCurrentIndex(box.findData(first.key))
    box.activated.emit(box.currentIndex())
    now = time.time()
    monitor._segment("stations", noisy(first.nslc, now - 70, 65))
    digital = window.digital
    assert digital.waveform.visible_channels() == [first.nslc]
    assert pump(qapp, 8, lambda: digital.spectrogram.last is not None and digital.waveform._data)
    assert digital.waveform._data[first.nslc].units == "counts"
    assert not digital.units.isEnabled() and not digital.channels.isEnabled()
    assert digital.spectrogram.own is not None
    window.update_status()
    assert "behind" in window.header.show_note.text()
    assert box.itemText(0) == f"{controller.station().label} (mine)"
    window.settings.set("drum", digital_panel=True)
    assert pump(qapp, 5, lambda: digital.drum_panel.state and digital.drum_panel.state.channel == first.nslc)
    window.sidebar.setCurrentRow(1)
    assert pump(qapp, 5, lambda: window.drum.state and window.drum.state.channel == first.nslc)
    assert "automatic size" in window.drum.status.text() and not window.drum.channel.isEnabled()
    window.connect_station()                             # connecting keeps the choice
    assert digital.waveform.network and window.drum.drum.network
    controller.show_station("")                          # as the station window's button would
    assert digital.waveform.buffer is controller.buffer and window.drum.drum.buffer is controller.buffer
    assert digital.spectrogram.own is None and digital.units.isEnabled() is True
    assert box.count() and window.drum.drum.profile == controller.calibration()
