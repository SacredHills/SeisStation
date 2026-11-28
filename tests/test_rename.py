"""Installations made under the first name keep their data."""
from pathlib import Path

from app.utilities import platform_utils as pu


def test_old_folders_are_kept_until_new_ones_exist(tmp_path, monkeypatch):
    monkeypatch.delenv("SEISSTATION_HOME")
    monkeypatch.setattr(pu.sys, "platform", "linux")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    assert pu.data_dir() == tmp_path / "share" / "seisstation"           # fresh installation
    assert pu.default_recordings_dir() == tmp_path / "SeisStation" / "Recordings"
    (tmp_path / "share" / "seisstation").rmdir()
    old = tmp_path / "share" / "seismograph"
    old.mkdir()
    (old / "seismograph.db").touch()
    (tmp_path / "SEISMOGRAPH" / "Recordings").mkdir(parents=True)
    assert pu.data_dir() == old
    assert pu.default_recordings_dir() == tmp_path / "SEISMOGRAPH" / "Recordings"
