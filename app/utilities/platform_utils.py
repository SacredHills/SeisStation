"""Platform specific locations. ``SEISMOGRAPH_HOME`` overrides everything."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from app import APP_NAME


def data_dir() -> Path:
    """Directory holding the database, logs and caches."""
    override = os.environ.get("SEISMOGRAPH_HOME")
    if override:
        base = Path(override)
    elif sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "seismograph"
    base.mkdir(parents=True, exist_ok=True)
    return base


def default_recordings_dir() -> Path:
    if os.environ.get("SEISMOGRAPH_HOME"):
        return data_dir() / "Recordings"
    return Path.home() / APP_NAME / "Recordings"


def resource_root() -> Path:
    """Root containing ``assets``; handles PyInstaller bundles."""
    frozen = getattr(sys, "_MEIPASS", None)
    return Path(frozen) if frozen else Path(__file__).resolve().parents[2]


def asset_path(*parts: str) -> Path:
    return resource_root().joinpath("assets", *parts)
