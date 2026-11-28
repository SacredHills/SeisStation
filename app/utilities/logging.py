"""Rotating file + console logging."""
from __future__ import annotations

import logging
import logging.handlers
import sys
import threading
import time
from pathlib import Path


def setup_logging(log_dir: Path, level: str = "INFO") -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "seismograph.log"
    fmt = logging.Formatter("%(asctime)sZ %(levelname)-7s %(threadName)s %(name)s: %(message)s")
    fmt.converter = time.gmtime
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_seismograph", False):
            root.removeHandler(handler)
            handler.close()
    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    ]
    if sys.stderr is not None:  # windowed PyInstaller builds have no stderr
        handlers.append(logging.StreamHandler())
    for handler in handlers:
        handler.setFormatter(fmt)
        handler._seismograph = True  # type: ignore[attr-defined]
        root.addHandler(handler)
    root.setLevel(level.upper())

    def hook(exc_type, exc, tb):
        logging.getLogger("uncaught").critical("Unhandled exception", exc_info=(exc_type, exc, tb))

    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)
    return path
