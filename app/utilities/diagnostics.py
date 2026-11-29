"""Evidence for crashes, and garbage collection kept on the interface thread."""
from __future__ import annotations

import faulthandler
import gc
import logging
import os
import time
from pathlib import Path

import psutil
from PySide6.QtCore import QObject, QTimer, QtMsgType, qInstallMessageHandler

from app.utilities.time_utils import iso

log = logging.getLogger(__name__)
qt_log = logging.getLogger("qt")
CRASH_LOG_LIMIT = 1_000_000
_crash_file = None            # must stay open for as long as the process runs


def enable_crash_log(log_dir: Path) -> Path:
    """Record where every thread was if the process dies below Python (logs/crash.log)."""
    global _crash_file
    path = Path(log_dir) / "crash.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if path.exists() and path.stat().st_size < CRASH_LOG_LIMIT else "w"
    faulthandler.disable()
    if _crash_file:
        _crash_file.close()
    _crash_file = path.open(mode, encoding="utf-8")
    _crash_file.write(f"--- started {iso(time.time())} (process {os.getpid()}) ---\n")
    _crash_file.flush()
    faulthandler.enable(file=_crash_file, all_threads=True)
    return path


def log_qt_messages() -> None:
    """Qt's own warnings, including the last words of a fatal error, go to the log."""
    levels = {QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
              QtMsgType.QtFatalMsg: logging.CRITICAL}
    seen: dict[str, int] = {}

    def handler(kind, _context, message):
        level = levels.get(kind)
        if level is None:
            return
        seen[message] = seen.get(message, 0) + 1
        if seen[message] <= 5 or level == logging.CRITICAL:     # a repeating warning must not fill the log
            qt_log.log(level, "%s", message)
        if len(seen) > 500:
            seen.clear()

    qInstallMessageHandler(handler)


class Housekeeping(QObject):
    """Runs Python's garbage collector on the interface thread and logs memory use.

    Left automatic, the collector runs on whichever thread happens to allocate, and can
    then destroy Qt objects from a worker thread, which Qt does not allow.
    """

    def __init__(self, parent=None, interval_ms: int = 1000, report_seconds: float = 60.0):
        super().__init__(parent)
        self.report_seconds = report_seconds
        self.started = self.reported = time.monotonic()
        self.process = psutil.Process()
        gc.disable()
        self.timer = QTimer(self, interval=interval_ms, timeout=self.run)
        self.timer.start()

    def run(self) -> None:
        for generation, (count, limit) in enumerate(zip(gc.get_count(), gc.get_threshold())):
            if count <= limit:
                break
            gc.collect(generation)
        now = time.monotonic()
        if now - self.reported >= self.report_seconds:
            self.reported = now
            log.info("Running %.0f min, memory %.0f MB, %d threads", (now - self.started) / 60,
                     self.process.memory_info().rss / 1e6, self.process.num_threads())

    def stop(self) -> None:
        self.timer.stop()
        gc.enable()
