import os
import sys
import time
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.app_config import Settings  # noqa: E402
from app.database.database import Database  # noqa: E402
from app.database.repositories import Repositories  # noqa: E402
from app.models.waveform import Segment  # noqa: E402

T0 = 1_750_000_000.0


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("SEISMOGRAPH_HOME", str(tmp_path / "home"))


@pytest.fixture
def repos(tmp_path):
    db = Database(tmp_path / "test.db")
    yield Repositories(db)
    db.close()


@pytest.fixture
def settings(repos):
    return Settings(repos.preferences)


def segment(start=T0, n=100, rate=100.0, channel="EHZ", data=None, nslc=None, source="udp"):
    if data is None:
        data = np.arange(n, dtype=np.int32)
    return Segment(nslc or f"AM.R0000.00.{channel}", start, rate, np.asarray(data), source)


def noise(seconds, rate=100.0, amplitude=50.0, seed=0):
    rng = np.random.default_rng(seed)
    return np.round(rng.normal(0, amplitude, int(seconds * rate))).astype(np.int32)


def wait_for(condition, timeout=10.0, interval=0.02):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(interval)
    return False
