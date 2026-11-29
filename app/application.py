"""Application start-up."""
from __future__ import annotations

import argparse
import importlib
import logging
import os
import sys
from pathlib import Path

from app import APP_NAME, __version__
from app.utilities.logging import setup_logging
from app.utilities.platform_utils import asset_path, data_dir

log = logging.getLogger(__name__)


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="seisstation", description="SeisStation desktop seisstation")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--home", type=Path, help="folder for database, logs and settings")
    parser.add_argument("--simulate", action="store_true",
                        help="start in SIMULATION mode with synthetic data (saved as the connection mode)")
    parser.add_argument("--selftest", action="store_true",
                        help="run a short end-to-end check in a temporary folder and exit")
    parser.add_argument("--report", type=Path, help="with --selftest: also write the results to this file")
    return parser.parse_known_args(argv)


def follow_mac_habits(application, window) -> None:
    """Command+Q really quits, and clicking the Dock icon brings a hidden window back.

    Without this, "Keep running in tray" would turn every quit request into hiding the window.
    ``application`` must come from ``create_application``. A Python event filter on the whole
    application must not be used here: wrapping the web map's internal objects crashes macOS.
    """
    from PySide6.QtCore import Qt

    def quit_requested():
        window.quitting = True

    application.on_quit_request = quit_requested

    def activated(state):
        if state == Qt.ApplicationState.ApplicationActive and window.isHidden() and not window.quitting:
            window.restore()

    application.applicationStateChanged.connect(activated)


def create_application(argv):
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    # required before the application object when web and 3D views share a window
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    try:
        importlib.import_module("PySide6.QtWebEngineWidgets")   # must be imported early
    except ImportError as exc:
        log.warning("Qt WebEngine is unavailable: %s", exc)
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    class Application(QApplication):
        on_quit_request = None           # called before a request to quit closes the windows

        def event(self, event):          # sees only events addressed to the application itself
            if event.type() == QEvent.Type.Quit and self.on_quit_request:
                self.on_quit_request()
            return super().event(event)

    application = QApplication.instance() or Application(argv)
    application.setApplicationName(APP_NAME)
    application.setApplicationVersion(__version__)
    application.setDesktopFileName("seisstation")
    application.setWindowIcon(QIcon(str(asset_path("icons", "seisstation.png"))))
    application.setStyle("Fusion")
    application.setQuitOnLastWindowClosed(False)
    return application


def run(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    args, qt_args = parse_args(argv)
    if args.selftest:
        from app.selftest import run_selftest
        if not args.report:
            return run_selftest()
        with args.report.open("w", encoding="utf-8") as handle:
            def report(line):
                print(line)
                print(line, file=handle, flush=True)
            return run_selftest(report)
    if args.home:
        os.environ["SEISSTATION_HOME"] = str(args.home.resolve())
    home = data_dir()
    log_file = setup_logging(home / "logs", "INFO")
    log.info("%s %s starting; data folder %s", APP_NAME, __version__, home)
    from app.utilities.diagnostics import Housekeeping, enable_crash_log, log_qt_messages
    enable_crash_log(home / "logs")
    log_qt_messages()
    application = create_application([sys.argv[0], *qt_args])
    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QMessageBox
    lock = QLockFile(str(home / "seismograph.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        QMessageBox.warning(None, APP_NAME, "SeisStation is already running with this data folder.")
        return 1
    try:
        from app.app_controller import AppController
        from app.ui.main_window import MainWindow
        from app.ui.widgets import destroy_widget
        controller = AppController(home)
    except Exception as exc:
        log.exception("Start-up failed")
        QMessageBox.critical(None, APP_NAME, f"SeisStation could not start:\n{exc}\n\nLog: {log_file}")
        return 1
    logging.getLogger().setLevel(controller.settings.get("general", "log_level"))
    controller.settings.subscribe(lambda section, keys: section == "general" and logging.getLogger().setLevel(
        controller.settings.get("general", "log_level")))
    if args.simulate:
        controller.settings.set("connection", mode="simulation")
    window = MainWindow(controller)
    window.show()
    if sys.platform == "darwin":
        follow_mac_habits(application, window)
    housekeeping = Housekeeping(application)
    if controller.db.recovered_from:
        QMessageBox.warning(window, APP_NAME, "The database was damaged and has been restored from a backup:\n"
                                              f"{controller.db.recovered_from}")
    controller.usgs.start()
    controller.apply_network()
    if args.simulate or controller.settings.get("general", "autoconnect"):
        window.connect_station()
    try:
        return application.exec()
    finally:
        housekeeping.stop()
        controller.shutdown()
        destroy_widget(window)
        lock.unlock()
