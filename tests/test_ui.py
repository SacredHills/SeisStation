"""Real widgets driven off-screen with SIMULATION data."""
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import Qt

from app.app_config import SCHEMA
from app.app_controller import AppController
from app.integrations.usgs_client import UsgsClient
from app.network.stations import RemoteStation


@pytest.fixture
def window(qapp, tmp_path):
    from app.ui.main_window import MainWindow
    from app.ui.widgets import destroy_widget
    controller = AppController(tmp_path, usgs_client=UsgsClient(1))
    controller.settings.set("connection", mode="simulation")
    controller.settings.set("storage", recordings_dir=str(tmp_path / "rec"), min_free_mb=0)
    controller.settings.set("map", renderer="basic")
    controller.settings.set("drum", renderer="2d")
    controller.settings.set("alerts", sound=False, desktop=False)
    main = MainWindow(controller)
    main.resize(1300, 800)
    main.show()
    yield main
    main.quitting = True
    main.close()
    controller.shutdown()
    destroy_widget(main)


def pump(qapp, seconds=0.2, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if until and until():
            return True
        time.sleep(0.01)
    return bool(until and until())


def test_every_setting_has_an_editor(window):
    for section, (_, fields) in SCHEMA.items():
        page = window.settings_view.pages[section]
        assert set(page.editors) == {f.key for f in fields}


def test_editor_changes_real_setting(window):
    window.settings_view.pages["waveform"].editors["line_width"].editor.setValue(2.5)
    assert window.controller.settings.get("waveform", "line_width") == 2.5


def test_mode_switch_keeps_acquisition_and_recording(qapp, window):
    controller = window.controller
    window.connect_station()
    assert pump(qapp, 6, lambda: controller.buffer.bounds() is not None)
    controller.start_manual_recording()
    samples = []
    for page in (0, 1, 2, 3, 4, 5, 1, 0):
        window.sidebar.setCurrentRow(page)
        pump(qapp, 0.5)
        samples.append(controller.buffer.nbytes)
    assert controller.acquisition.running and controller.manual_recording
    assert samples == sorted(samples) and samples[-1] > samples[0]
    assert window.digital.waveform.range is not None
    assert not window.simulation_banner.isHidden()


def test_replay_opens_in_each_view_and_returns_to_live(qapp, window):
    controller = window.controller
    window.connect_station()
    pump(qapp, 2.5)
    controller.start_manual_recording()
    pump(qapp, 2.5)
    controller.stop_manual_recording()
    pump(qapp, 0.5)
    assert controller.recorder.flush()
    path = controller.repos.recordings.all(kind="manual")[0].path
    for view, page in (("waveform", 0), ("drum", 1), ("audio", 4)):
        window.actions_.open(path, view)
        assert pump(qapp, 10, lambda: window.sidebar.currentRow() == page)
        window.sidebar.setCurrentRow(2)
    assert window.digital.waveform.buffer is not controller.buffer
    assert pump(qapp, 10, lambda: window.audio.samples is not None)
    panel = window.digital.drum_panel
    replay = panel.source()                       # the digital screen is replaying, so its drum does too
    assert replay is not window.drum.drum and replay.buffer is window.digital.waveform.buffer
    assert replay.playback is window.digital.playback_bar.playback and panel.source() is replay
    window.digital.show_live()
    window.drum.show_live()
    assert window.digital.waveform.buffer is controller.buffer and window.drum.drum.playback is None


def test_acknowledge_keeps_recording(qapp, window):
    controller = window.controller
    controller.notifications._raise("local", "t", "m", "1", 0)
    window.update_status()
    assert not window.alert_banner.isHidden()
    controller.start_manual_recording()
    window.acknowledge()
    assert window.alert_banner.isHidden() and controller.manual_recording


def test_history_pages_refresh(window):
    window.sidebar.setCurrentRow(2)
    for index in range(window.events.tabs.count()):
        window.events.tabs.setCurrentIndex(index)
    window.sidebar.setCurrentRow(3)


def test_detail_and_export_dialogs(window):
    from app.models.seismic_event import SeismicEvent
    from app.models.usgs_event import UsgsEvent
    from app.processing.event_matcher import Match
    from app.ui.actions import ExportDialog
    from app.ui.event_details import LocalEventDialog, UsgsEventDialog
    from app.ui.widgets import destroy_widget
    from conftest import T0, segment

    controller = window.controller
    event = SeismicEvent(None, "AM.R0000.00.EHZ", T0, T0 + 5, 100.0, 6.0)
    event_id = controller.repos.events.save(event)
    controller.repos.usgs.upsert([UsgsEvent("t1", T0 - 30, 1.0, 2.0, None, None, place="Test <place>")])
    controller.repos.associations.replace(event_id, [Match("t1", "Possible match", 0.5, 100.0, T0, None, "why")])
    local = LocalEventDialog(controller, window.actions_, event_id)
    assert "Possible match" in local.matches.toPlainText() and "Test <place>" in local.matches.toPlainText()
    local.notes.setPlainText("checked")
    local._save()
    assert controller.repos.events.get(event_id).notes == "checked"
    remote = UsgsEventDialog(controller, "t1")
    assert remote.quake.magnitude is None
    export = ExportDialog([segment(n=1000)])
    assert export.selection()[0].npts == 1000
    export.first.setValue(2.0)
    export.last.setValue(4.0)
    assert export.selection()[0].npts == 200
    window.sidebar.setCurrentRow(2)
    assert window.events.local.table.rowCount() == 1
    for dialog in (local, remote, export):
        destroy_widget(dialog)


def test_drum_panel_on_digital_screen(qapp, window):
    window.connect_station()
    window.sidebar.setCurrentRow(0)
    digital, settings = window.digital, window.controller.settings
    panel = digital.drum_panel
    assert panel.isHidden() and digital.vertical.widget(0) is panel       # above the waveform
    digital.drum_toggle.click()
    assert pump(qapp, 15, lambda: panel.state is not None and panel.state.channel)
    assert panel.isVisible() and digital.vertical.sizes()[0] > 100
    assert panel.source() is window.drum.drum and "SIMULATION" in panel.status.text()
    main_view = settings.get("drum", "view")
    panel.view.setCurrentIndex(panel.view.findData("closeup"))
    panel.view.activated.emit(panel.view.currentIndex())
    assert panel.renderer.view == "closeup" and settings.get("drum", "view") == main_view
    panel.follow.setChecked(True)
    assert panel.renderer.follow and not window.drum.follow.isChecked()
    settings.set("drum", rpm=2.0)
    assert pump(qapp, 5, lambda: panel.source().geometry.period == 30)
    digital.drum_toggle.click()
    assert panel.isHidden() and not panel.timer.isActive() and not settings.get("drum", "digital_panel")


def test_alert_leaves_the_views_alone(qapp, window):
    window.sidebar.setCurrentRow(0)
    window.connect_station()
    window.digital.drum_toggle.click()
    panel = window.digital.drum_panel
    assert pump(qapp, 15, lambda: panel.state is not None)
    measure = lambda: (panel.geometry(), panel.renderer.size(), window.digital.waveform.geometry(),
                       window.stack.geometry(), window.header.height())
    seen = [None, 0.0]

    def settled():                                 # the first layout takes a moment (map, first data)
        if measure() != seen[0]:
            seen[:] = measure(), time.monotonic()
        return time.monotonic() - seen[1] > 2
    assert pump(qapp, 20, settled)
    before = measure()
    window.controller.notifications._raise("local", "Shaking detected", "A long message " * 20, "1", 0)
    window.update_status()
    pump(qapp, 0.5)
    banner = window.alert_banner
    assert banner.isVisible() and banner.height() >= banner.sizeHint().height() - 1
    assert banner.geometry().bottom() <= window.centralWidget().height()
    assert measure() == before                     # the banner floats; nothing moves or resizes
    window.acknowledge()
    pump(qapp, 0.5)
    assert banner.isHidden() and measure() == before


def test_drum_zoom_survives_a_resize(qapp):
    from app.drum.drum_scene import Drum3DRenderer
    from app.ui.widgets import destroy_widget
    try:
        renderer = Drum3DRenderer()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    renderer.resize(800, 300)
    renderer.show()
    renderer.set_fill(True)
    pump(qapp, 0.3)
    fitted = renderer.root.property("distance")
    renderer.root.setProperty("distance", fitted * 0.5)          # as the mouse wheel does
    renderer.resize(800, 240)
    pump(qapp, 0.3)
    assert renderer.root.property("distance") < renderer._fitted * 0.55
    renderer.reset_camera()
    assert renderer.root.property("distance") == pytest.approx(renderer._fitted)
    destroy_widget(renderer)


def test_toolbar_wraps_so_the_station_panel_fits(qapp, window):
    window.sidebar.setCurrentRow(0)
    pump(qapp, 0.5)
    digital = window.digital
    toolbar = digital.layout().itemAt(0).layout()
    in_one_line = sum(toolbar.itemAt(i).sizeHint().width() for i in range(toolbar.count()))
    assert toolbar.minimumSize().width() < in_one_line / 3       # it does not dictate the window width
    window.header.watch_button.setChecked(True)
    pump(qapp, 0.8)
    assert toolbar.heightForWidth(500) > toolbar.heightForWidth(5000)
    last = digital.map_toggle
    assert last.geometry().right() <= digital.width()            # wrapped, not cut off
    assert digital.drum_toggle.isVisible() and digital.splitter.y() > last.geometry().bottom()


def test_left_menu_folds_away(qapp, window):
    window.sidebar.setCurrentRow(0)
    pump(qapp, 0.3)
    wide = window.stack.width()
    window.header.menu_button.click()
    assert pump(qapp, 5, lambda: window.sidebar.isHidden() and window.stack.width() > wide)
    assert window.controller.repos.preferences.get("ui.menu", "shown") == "hidden"
    window.sidebar.setCurrentRow(1)                  # the main views stay reachable
    assert window.stack.currentWidget() is window.drum
    window.controller.notifications._raise("local", "t", "m", "1", 0)
    window.update_status()
    assert window.alert_banner.x() == 0
    window.header.menu_button.click()
    assert pump(qapp, 5, lambda: window.sidebar.isVisible()) and window.alert_banner.x() == window.sidebar.width()
    window.open_settings("drum")
    assert window.sidebar.currentRow() == 5


def test_map_settings_fold_away(qapp, window):
    window.sidebar.setCurrentRow(0)
    panel, settings = window.digital.map, window.controller.settings
    assert panel.filters.isHidden() and panel.live.isVisible()
    panel.filters_toggle.click()
    assert pump(qapp, 3, lambda: panel.filters.isVisible()) and settings.get("map", "show_filters")
    assert panel.magnitude.isVisible()
    panel.filters_toggle.click()
    assert pump(qapp, 3, lambda: panel.filters.isHidden()) and not settings.get("map", "show_filters")


def test_drum_camera_controls(qapp, window):
    window.sidebar.setCurrentRow(1)
    pump(qapp, 0.5)
    drum = window.drum
    drum.center_needle()
    assert drum.renderer.follow and drum.follow.isChecked()
    drum.reset_camera()
    assert not drum.renderer.follow and drum.renderer.pan.isNull()
    window.controller.settings.set("drum", rotation="down")
    assert drum.drum.geometry.direction == 1


def test_spectrogram_sensitivity_and_trace_colors(qapp, window):
    window.connect_station()
    spectrogram = window.digital.spectrogram
    assert pump(qapp, 15, lambda: spectrogram._result is not None
                and np.isfinite(spectrogram._result[0][1]).any())
    window.digital.timer.stop()
    before = spectrogram.bar.levels()
    spectrogram.sensitivity_slider.setValue(20)
    assert spectrogram.bar.levels() == (before[0] - 20, before[1] - 20)
    spectrogram.auto_levels()
    cfg = window.controller.settings.section("spectrogram")
    assert cfg["sensitivity_db"] == 0 and cfg["db_max"] >= cfg["db_min"] + 10
    digital = window.digital
    digital.timer.start()
    digital.set_trace_color(["EHZ"], "#ff00ff")
    digital.set_background("#ffffff")
    assert pump(qapp, 5, lambda: any(p["curve"].opts["pen"].color().name() == "#ff00ff"
                                     for p in digital.waveform._plots.values()))
    digital._color_menu()
    assert any(a.text() == "EHZ trace…" for a in digital.color_menu.actions())
    digital.reset_colors()
    assert window.controller.settings.get("waveform", "background") == "#0b0e14"


def test_recent_earthquake_list(qapp, window):
    from app.models.usgs_event import UsgsEvent
    now = time.time()
    window.controller.repos.usgs.upsert([
        UsgsEvent("old", now - 7200, 10.0, 20.0, 5.0, 4.0, place="Older place"),
        UsgsEvent("new", now - 60, 36.0, -118.0, None, None, place="Newer place")])
    window.sidebar.setCurrentRow(0)
    panel = window.digital.map
    window.digital.map.tabs.setCurrentIndex(1)
    assert pump(qapp, 5, lambda: panel.map is not None)
    panel.refresh(True)
    assert [panel.recent.item(r, 2).text() for r in range(2)] == ["Newer place", "Older place"]
    assert panel.recent.item(0, 1).text() == "?"
    panel.recent.cellClicked.emit(1, 0)
    assert panel.selected_event.id == "old" and panel.zoom.suspended
    assert panel.map.centre == pytest.approx([20.0, 10.0])
    assert panel.clear_button.isVisible()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    def click(event_id):
        r = next(r for r in range(2) if panel._row_id(r) == event_id)
        spot = panel.recent.visualItemRect(panel.recent.item(r, 0)).center()
        QTest.mouseClick(panel.recent.viewport(), Qt.MouseButton.LeftButton, pos=spot)

    click("old")                                             # clicking it again lets go
    assert panel.selected_event is None and panel.recent.selected() is None
    assert not panel.clear_button.isVisible() and not panel.zoom.suspended
    panel.refresh(True)
    assert panel.recent.selected() is None
    click("old")
    assert panel.selected_event.id == "old"
    click("new")                                             # choosing another moves the selection
    assert panel.selected_event.id == "new" and panel.recent.selected() == "new"
    panel.clear_button.click()
    assert panel.selected_event is None and panel.recent.selected() is None
    click("new")
    panel.recent.setFocus()
    QTest.keyClick(panel.recent, Qt.Key.Key_Escape)
    assert panel.selected_event is None and panel.recent.selected() is None
    panel.map.fit(-125, 32, -114, 42)
    assert not panel.map.grab().isNull() and panel.map.zoom_level > 3


def test_earthquake_list_follows_updates_and_shows_failures(qapp, window):
    import http.client

    from app.models.usgs_event import UsgsEvent
    controller = window.controller
    controller.settings.set("station", latitude=36.0, longitude=-119.0)
    controller.usgs.stop()                                   # drive the updates by hand
    controller.usgs._stop.clear()
    window.sidebar.setCurrentRow(0)
    panel = window.digital.map
    panel.tabs.setCurrentIndex(1)
    assert pump(qapp, 5, lambda: panel.map is not None)
    now = time.time()
    reports = [UsgsEvent("near", now - 60, 36.5, -119.0, 5.0, 0.8, place="Small and near"),
               UsgsEvent("far", now - 50, -20.0, 60.0, 5.0, 1.1, place="Small and far"),
               UsgsEvent("big", now - 40, -21.0, 61.0, 5.0, 6.0, place="Large and far")]
    controller.usgs.client.fetch_feed = lambda name: (reports, [], 0)
    assert controller.settings.get("usgs", "feed") == "all_day"
    assert controller.usgs.update_feed()
    assert pump(qapp, 5, lambda: panel.recent.rowCount() == 3)
    assert panel.recent.item(0, 2).text() == "Large and far"
    assert "USGS checked" in panel.status.text()
    assert sorted(source[0] for source in panel.wave_sources(now)) == [-21.0, 36.5]

    def broken(name):
        raise http.client.IncompleteRead(b"")

    controller.usgs.client.fetch_feed = broken
    assert not controller.usgs.update_feed()
    panel.refresh()                                          # the regular timer tick
    assert "USGS unavailable" in panel.status.text() and panel.recent.rowCount() == 3
    panel.tabs.setCurrentIndex(0)
    assert "within 300 km" in panel.status.text() and panel.recent.rowCount() == 1


def test_waveform_markers_are_reused(qapp):
    from app.app_config import Settings
    from app.processing.waveform_processor import prepare
    from app.ui.waveform_view import WaveformView
    from app.ui.widgets import destroy_widget
    from conftest import noise, segment

    view = WaveformView(Settings(), lambda code: None)
    t0 = 1_700_000_000.0
    nslc = "XT.S01..HHZ"
    data = [segment(start=t0, data=noise(20), nslc=nslc), segment(start=t0 + 30, data=noise(30), nslc=nslc)]
    trace = prepare(data, t0, t0 + 60)
    view._build([nslc])
    plot = view._plots[nslc]
    view.events = [(t0 + 5, t0 + 9), (t0 + 40, None)]
    view._apply({nslc: trace}, t0, t0 + 60)
    assert [line.value() for line in plot["starts"].shown] == [t0 + 5, t0 + 40]
    assert [line.value() for line in plot["ends"].shown] == [t0 + 9]
    assert len(plot["gaps"].shown) == len(trace.gaps) > 0
    made = list(plot["item"].items)
    for shift in range(50):                                  # redrawn many times, nothing new is made
        view.events = [(t0 + 5 + shift / 10, None)]
        view._apply({nslc: trace}, t0, t0 + 60)
    assert list(plot["item"].items) == made
    assert len(plot["starts"].shown) == 1 and not plot["ends"].shown
    view._apply({}, t0, t0 + 60)
    assert not plot["gaps"].shown
    destroy_widget(view)


def test_fault_lines_checkbox(qapp, window):
    window.sidebar.setCurrentRow(0)
    panel = window.digital.map
    assert pump(qapp, 5, lambda: panel.map is not None)
    panel.map.fit(-125, 32, -114, 42)                        # California
    assert not panel.faults.isChecked() and not panel.map.show_faults
    plain = panel.map.grab().toImage()
    panel.faults.setChecked(True)
    assert pump(qapp, 5, lambda: panel.map.show_faults)
    assert window.controller.settings.get("map", "show_faults")
    assert len(panel.map._faults) > 10000
    assert panel.map.grab().toImage() != plain
    panel.faults.setChecked(False)
    assert pump(qapp, 5, lambda: not panel.map.show_faults)
    assert panel.map.grab().toImage() == plain


def test_station_marker_and_radius_checkboxes(qapp, window):
    window.sidebar.setCurrentRow(0)
    controller, panel = window.controller, window.digital.map
    assert pump(qapp, 5, lambda: panel.map is not None)
    controller.settings.set("station", latitude=36.0, longitude=-119.0)
    station = RemoteStation("CI", "ABC", "", "HHZ", 36.4, -119.2, 100.0, 48.0)
    controller.network.station_states = lambda: [(station, "live", 4.0)]
    panel.refresh(True)
    panel.refresh_network()
    assert panel.station_markers.isChecked() and panel.radius_toggle.isChecked()
    assert panel.map.stations and panel.map.circle
    panel.station_markers.setChecked(False)
    assert not panel.map.stations and panel.map.station          # your own station stays
    panel.refresh_network()
    assert not panel.map.stations
    panel.radius_toggle.setChecked(False)
    assert not panel.map.circle
    assert not controller.settings.get("map", "show_radius")
    controller.settings.set("map", show_stations=True, show_radius=True)       # from the Settings page
    assert pump(qapp, 3, lambda: bool(panel.map.stations) and bool(panel.map.circle))
    assert panel.station_markers.isChecked() and panel.radius_toggle.isChecked()


def test_live_stations_on_map_and_waveform_window(qapp, window):
    from app.network.associator import Estimate
    from app.network.stations import RemoteStation
    from conftest import noise, segment

    controller = window.controller
    station = RemoteStation("XT", "S01", "", "HHZ", 36.0, -119.0, 100.0, 50.0)
    monitor = controller.network
    monitor.stations = [station]
    now = time.time()
    monitor.buffer.add(segment(start=now - 30, data=noise(30), nslc=station.nslc))
    monitor.estimates = [Estimate(now - 30, 36.2, -119.1, 0.5, [None] * 5, "e1", updated=now - 20)]
    window.sidebar.setCurrentRow(0)
    panel = window.digital.map
    assert pump(qapp, 5, lambda: panel.map is not None)
    panel.refresh_network()
    assert len(panel.map.stations) == 1
    phases = [f["properties"].get("phase") for f in panel.map.waves]
    assert "P" in phases and "S" in phases
    assert "unconfirmed" in panel.network_status.text()
    monitor.estimates[0].updated = now - 121                 # the text goes, the circles stay
    panel.refresh_network()
    assert "unconfirmed" not in panel.network_status.text() and panel.map.waves
    monitor.estimates[0].updated = now - 20
    assert not panel.map.grab().isNull()
    window._announce_estimate(monitor.estimates[0])
    panel.select("station:XT.S01")
    dialog = panel.station_dialog
    assert pump(qapp, 5, lambda: dialog.waveform.range is not None)
    assert "XT.S01..HHZ" in dialog.header.text()
    mine = controller.settings.section("spectrogram")
    dialog.spectrogram.sensitivity_slider.setValue(30)
    dialog.spectrogram.palette_box.setCurrentText("Viridis")
    assert pump(qapp, 5, lambda: dialog.spectrogram._result is not None)
    dialog.spectrogram.auto_levels()
    dialog.spectrogram.set_sensitivity(25)
    after = controller.settings.section("spectrogram")
    for key in ("sensitivity_db", "db_min", "db_max", "palette"):
        assert after[key] == mine[key], key           # the popup leaves the main spectrogram alone
    own = controller.repos.preferences.get("ui.station_spectrograms")["XT.S01"]
    assert own["sensitivity_db"] == 25 and own["palette"] == "Viridis" and own["db_max"] > own["db_min"]
    window.digital.spectrogram.set_sensitivity(-10)
    assert dialog.spectrogram._get("sensitivity_db") == 25

    from app.ui.station_view import StationDialog
    from app.ui.widgets import destroy_widget
    other = StationDialog(controller, RemoteStation("XT", "S02", "", "HHZ", 36.1, -119.0, 100.0, 60.0))
    assert other.spectrogram.sensitivity_slider.value() == 0        # each station has its own
    assert other.spectrogram._get("db_min") is None
    other.spectrogram.set_sensitivity(-15)
    assert dialog.spectrogram._get("sensitivity_db") == 25
    destroy_widget(other)
    again = StationDialog(controller, station)                      # remembered
    assert again.spectrogram.sensitivity_slider.value() == 25 and again.spectrogram._get("palette") == "Viridis"
    destroy_widget(again)
    dialog.close()
    assert dialog.spectrogram.channel_box.isHidden() and dialog.spectrogram.info.isHidden()
    watch = window.watch
    assert watch.isHidden()
    window.watch_station("XT.S01")                      # what "Add to side panel" calls
    assert watch.isVisible() and watch.watched == ["XT.S01"]
    assert pump(qapp, 5, lambda: watch.tiles["XT.S01"].curve.getData()[0] is not None)
    assert "50 km" in watch.tiles["XT.S01"].title.text()
    assert controller.repos.preferences.get("ui.watched_stations") == ["XT.S01"]
    watch.add("XT.S01")                                  # no duplicates
    watch.add("XT.GONE")
    assert pump(qapp, 3, lambda: "not being streamed" in watch.tiles["XT.GONE"].title.text())
    watch.tiles["XT.S01"].open_requested.emit("XT.S01")
    assert watch.dialog.isVisible()
    watch.dialog.close()
    tile = watch.tiles["XT.S01"]
    assert tile.mode == "waveform" and tile.curve.isVisible() and not tile.image.isVisible()
    tile.choice.setCurrentIndex(tile.choice.findData("spectrogram"))
    assert tile.image.isVisible() and not tile.curve.isVisible() and tile.image.image is not None
    own = tile.levels.values()                                      # follows what its window set
    assert tile.db_range == (own["db_min"] - 25, own["db_max"] - 25)
    before = tile.image.image.copy()
    tile.levels.set(sensitivity_db=-40.0)
    watch.refresh()
    assert tile.db_range[0] == own["db_min"] + 40 and (tile.image.image != before).any()
    assert watch.tiles["XT.GONE"].mode == "waveform"                  # chosen one by one
    assert controller.repos.preferences.get("ui.watched_spectrograms") == ["XT.S01"]
    from app.ui.watch_panel import WatchPanel
    from app.ui.widgets import destroy_widget
    again = WatchPanel(controller)                                   # remembered next time
    assert again.tiles["XT.S01"].mode == "spectrogram" and again.tiles["XT.GONE"].mode == "waveform"
    destroy_widget(again)
    watch.show_all("spectrogram")
    assert all(t.mode == "spectrogram" for t in watch.tiles.values())
    watch.show_all("waveform")
    assert tile.curve.isVisible() and controller.repos.preferences.get("ui.watched_spectrograms") == []
    tile.choice.setCurrentIndex(tile.choice.findData("spectrogram"))
    watch.remove("XT.GONE")
    watch.remove("XT.S01")
    assert watch.watched == [] and watch.choice.currentData() == "XT.S01"
    watch.add_button.click()
    assert watch.watched == ["XT.S01"]
    watch.closed.emit()
    assert watch.isHidden() and not watch.timer.isActive() and not window.header.watch_button.isChecked()
    panel.open_settings()
    assert window.sidebar.currentRow() == 5


def test_header_quake_follows_the_map_view_and_only_the_map_blinks(qapp, window):
    from app.models.usgs_event import UsgsEvent

    controller, quake_map = window.controller, window.digital.map
    controller.settings.set("station", latitude=34.1, longitude=-117.1)
    assert pump(qapp, 3, lambda: quake_map.map is not None)
    now = time.time()
    controller.repos.usgs.upsert([
        UsgsEvent("near-old", now - 3600, 34.0, -117.0, 5.0, 4.0, place="Older nearby"),
        UsgsEvent("near-new", now - 600, 34.5, -117.5, 8.0, 1.2, place="Newer nearby"),
        UsgsEvent("far", now - 120, -20.0, 170.0, 8.0, 5.2, place="Far away"),
        UsgsEvent("blast", now - 60, 34.2, -117.2, 0.0, 1.5, place="Quarry", event_type="quarry blast")])
    headline, details = window.header.latest.headline, window.header.latest.details
    quake_map.tabs.setCurrentIndex(0)
    quake_map.refresh(True)                              # the header follows at once
    assert headline.text() == "M 1.2  ·  Newer nearby" and "Latest local earthquake" in details.text()
    assert "10 min ago" in details.text()
    quake_map.tabs.setCurrentIndex(1)
    assert headline.text() == "M 5.2  ·  Far away" and "Latest earthquake worldwide" in details.text()
    assert quake_map.newest.id == "far"
    quake_map.magnitude.setValue(6.0)                    # the map filters apply too
    assert headline.text() == "No earthquakes to show worldwide"
    quake_map.magnitude.setValue(-1)
    quake_map.blinker.stop()
    quake_map.blink_on = False
    quake_map.blink()
    assert quake_map.map.blink_on
    table = quake_map.recent
    assert all(table.item(r, 0).background().style() == Qt.BrushStyle.NoBrush for r in range(table.rowCount()))
    quake_map.blink()
    assert not quake_map.map.blink_on


def test_wave_circles_move_between_status_updates(qapp, window):
    quake_map = window.digital.map
    assert pump(qapp, 3, lambda: quake_map.map is not None)
    assert quake_map.mover.interval() <= 50
    now = time.time()
    quake_map._sources = [(35.0, -118.0, now - 30, "usgs")]

    def radius(at):
        quake_map.move_waves(at)
        return max(f["properties"].get("radius_km", 0) for f in quake_map.map.waves)

    first, second = radius(now), radius(now + 0.05)
    assert 0 < second - first < 1.0                    # a small step every frame
    background = quake_map.map._background().cacheKey()
    radius(now + 0.1)
    assert quake_map.map._background().cacheKey() == background        # the land is not redrawn
    quake_map._sources = []
    quake_map.move_waves(now)
    assert quake_map.map.waves == []


def test_mac_quit_is_not_turned_into_hiding(tmp_path):
    # in its own process: only one application object can exist, and the test run already has one
    script = """
from PySide6.QtCore import QEvent, QObject
from app.application import create_application, follow_mac_habits

class Window(QObject):
    quitting = False
    def isHidden(self):
        return False

application = create_application(["test"])
window = Window()
follow_mac_habits(application, window)
application.sendEvent(window, QEvent(QEvent.Type.Quit))      # not addressed to the application
assert not window.quitting
application.sendEvent(application, QEvent(QEvent.Type.Quit))
assert window.quitting
print("ok")
"""
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, "-c", script], cwd=root, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    assert done.returncode == 0 and "ok" in done.stdout, done.stderr


def test_station_panel_holds_any_number_of_stations(window):
    for i in range(40):
        window.watch.add(f"XT.S{i:03}")
    assert len(window.watch.watched) == 40


def test_rotate_drum_button(qapp, window):
    window.connect_station()
    window.sidebar.setCurrentRow(1)
    mode, settings = window.drum, window.controller.settings
    assert pump(qapp, 15, lambda: mode.state is not None and mode.state.channel)
    paper = mode.drum.surface
    mode.rotate.click()
    assert settings.get("drum", "rotated") and mode.renderer.rotated
    assert mode.drum.surface is paper                      # turning the view keeps the paper
    assert not settings.get("drum", "panel_rotated")       # the other drum has its own button
    pump(qapp, 0.3)
    mode.rotate.click()
    assert not settings.get("drum", "rotated") and not mode.renderer.rotated
    window.sidebar.setCurrentRow(0)
    window.digital.drum_toggle.click()
    panel = window.digital.drum_panel
    assert pump(qapp, 15, lambda: panel.renderer is not None)
    panel.rotate.click()
    assert panel.renderer.rotated and settings.get("drum", "panel_rotated") and not mode.rotate.isChecked()
