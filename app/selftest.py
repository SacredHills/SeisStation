"""Headless end-to-end check, used to validate installed packages.

Uses SIMULATION data in a temporary folder; user data are never touched.
"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
import time
from pathlib import Path


def run_selftest(report=print) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    failures: list[str] = []

    def check(name, function):
        try:
            detail = function()
            report(f"PASS  {name}" + (f" ({detail})" if detail else ""))
            return True
        except Exception as exc:
            failures.append(name)
            report(f"FAIL  {name}: {type(exc).__name__}: {exc}")
            return False

    with tempfile.TemporaryDirectory(prefix="seisstation-selftest-", ignore_cleanup_errors=True) as folder:
        os.environ["SEISSTATION_HOME"] = folder
        for module in ("numpy", "scipy.signal", "obspy.io.sac", "obspy.io.mseed", "obspy.taup", "obspy.clients.seedlink.basic_client", "pyqtgraph",
                       "PySide6.QtWidgets", "PySide6.QtMultimedia", "PySide6.QtQuickWidgets",
                       "PySide6.QtQuick3D", "PySide6.QtWebEngineWidgets"):
            check(f"import {module}", lambda m=module: importlib.import_module(m) and None)

        def assets():
            from app.utilities.platform_utils import asset_path, resource_root
            needed = [asset_path("maps", "maplibre-gl.js"), asset_path("maps", "world_countries_50m.geojson"),
                      asset_path("maps", "detail.json"), asset_path("maps", "faults.geojson"),
                      asset_path("themes", "map.html"), asset_path("themes", "drum.qml"),
                      asset_path("icons", "seisstation.png"),
                      resource_root() / "docs" / "RASPBERRY_SHAKE_SETUP.md"]
            missing = [str(p) for p in needed if not p.exists()]
            if missing:
                raise FileNotFoundError(", ".join(missing))

        check("bundled files", assets)

        def travel_times():
            from app.processing.event_matcher import travel_times as times
            p, _ = times(30.0, 10.0)
            if not p:
                raise RuntimeError("no P arrival")
            return f"P at 30 degrees = {p:.0f} s"

        check("travel-time model", travel_times)

        def application():
            from app.application import create_application
            from app.app_controller import AppController
            from app.recording.library import load_recording
            from app.recording.sac_exporter import export_sac
            from app.ui.main_window import MainWindow
            from app.ui.widgets import destroy_widget
            qt = create_application([sys.argv[0]])
            controller = AppController(Path(folder))
            window = None
            try:
                controller.settings.set("connection", mode="simulation")
                controller.settings.set("storage", recordings_dir=str(Path(folder) / "recordings"),
                                        min_free_mb=0)
                controller.settings.set("map", renderer="basic")
                controller.settings.set("drum", renderer="2d")
                controller.settings.set("alerts", sound=False, desktop=False)
                window = MainWindow(controller)
                window.show()
                controller.connect_station()
                controller.start_manual_recording()

                def wait(seconds):
                    end = time.monotonic() + seconds
                    while time.monotonic() < end:
                        qt.processEvents()
                        time.sleep(0.02)

                wait(3)
                for page in range(6):
                    window.sidebar.setCurrentRow(page)
                    wait(0.3)
                for page in range(window.settings_view.list.count()):
                    window.settings_view.list.setCurrentRow(page)
                    wait(0.05)
                controller.stop_manual_recording()
                wait(0.3)
                controller.disconnect_station()
                controller.recorder.flush()
                recordings = controller.repos.recordings.all(kind="manual")
                if not recordings:
                    raise RuntimeError("no manual recording was stored")
                segments = load_recording(recordings[0].path)
                paths = export_sac(segments, Path(folder) / "export")
                if not load_recording(paths[0]):
                    raise RuntimeError("SAC round trip failed")
                window.quitting = True
                window.close()
                wait(0.2)
                return f"{sum(s.npts for s in segments)} samples recorded, {len(paths)} SAC files"
            finally:
                controller.shutdown()
                if window is not None:
                    destroy_widget(window)

        check("simulation, display, recording, SAC", application)
        import logging
        logging.shutdown()
    report("SELF-TEST " + ("PASSED" if not failures else f"FAILED: {', '.join(failures)}"))
    return 0 if not failures else 1
