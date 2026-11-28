"""Platform specific locations. ``SEISSTATION_HOME`` overrides everything."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from app import APP_NAME


OLD_NAME = "SEISMOGRAPH"      # the application's first name


def _keep_existing(new: Path, old: Path, marker: str = "") -> Path:
    """``old`` if an earlier installation left data there and nothing is at ``new`` yet."""
    if (old / marker).exists() and not (new / marker).exists():
        return old
    return new


def data_dir() -> Path:
    """Directory holding the database, logs and caches."""
    override = os.environ.get("SEISSTATION_HOME")
    if override:
        base = Path(override)
    elif sys.platform.startswith("win"):
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        base = _keep_existing(root / APP_NAME, root / OLD_NAME, "seismograph.db")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
        base = _keep_existing(root / APP_NAME, root / OLD_NAME, "seismograph.db")
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        base = _keep_existing(root / "seisstation", root / OLD_NAME.lower(), "seismograph.db")
    base.mkdir(parents=True, exist_ok=True)
    return base


def default_recordings_dir() -> Path:
    if os.environ.get("SEISSTATION_HOME"):
        return data_dir() / "Recordings"
    return _keep_existing(Path.home() / APP_NAME / "Recordings", Path.home() / OLD_NAME / "Recordings")


def resource_root() -> Path:
    """Root containing ``assets``; handles PyInstaller bundles."""
    frozen = getattr(sys, "_MEIPASS", None)
    return Path(frozen) if frozen else Path(__file__).resolve().parents[2]


def asset_path(*parts: str) -> Path:
    return resource_root().joinpath("assets", *parts)
