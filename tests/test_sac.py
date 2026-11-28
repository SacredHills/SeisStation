import numpy as np
import pytest
from obspy import UTCDateTime, read

from app.recording.csv_exporter import export_csv
from app.recording.miniseed_exporter import read_segments, write_miniseed
from app.recording.sac_exporter import export_sac
from app.recording.sac_importer import load_files, sac_headers
from conftest import T0, noise, segment

STATION = {"latitude": 34.05, "longitude": -118.25, "elevation_m": 100.0}


def test_roundtrip_preserves_samples_and_metadata(tmp_path):
    data = noise(30, amplitude=3_000_000)
    data[:2] = [8388607, -8388608]
    seg = segment(T0 + 0.123, data=data)
    original = data.copy()
    event = {"origin_time": T0 - 20.0, "latitude": 35.0, "longitude": -117.0, "depth_km": 8.0,
             "magnitude": 4.2, "id": "ci12345678"}
    (path,) = export_sac([seg], tmp_path, station=STATION, event=event, sensitivities={"EHZ": 3.9965e8})
    assert path.name == "EHZ.sac"
    trace = read(str(path), format="SAC")[0]
    assert np.array_equal(trace.data.astype(np.int64), original)
    assert np.array_equal(data, original)
    assert trace.id == "AM.R0000.00.EHZ"
    assert trace.stats.delta == pytest.approx(0.01)
    assert trace.stats.starttime.timestamp == pytest.approx(T0 + 0.123, abs=1e-3)
    sac = trace.stats.sac
    assert sac.stla == pytest.approx(34.05) and sac.evlo == pytest.approx(-117.0)
    assert sac.evdp == pytest.approx(8.0) and sac.user0 == pytest.approx(3.9965e8, rel=1e-6)
    assert sac.kuser2.strip() == "UNCONFRM"
    reference = trace.stats.starttime - sac.b
    assert (reference + sac.o) - UTCDateTime(T0 - 20) == pytest.approx(0, abs=2e-3)
    headers = sac_headers(path)
    assert headers["npts"] == 3000 and headers["kstnm"].strip() == "R0000"


def test_missing_information_is_not_invented(tmp_path):
    (path,) = export_sac([segment(n=50)], tmp_path, station={"latitude": None, "longitude": None})
    headers = sac_headers(path)
    for key in ("stla", "stlo", "evla", "evlo", "evdp", "mag", "o", "user0", "kevnm"):
        assert key not in headers, key


def test_gaps_become_separate_files_and_nothing_is_overwritten(tmp_path):
    parts = [segment(T0, 100), segment(T0 + 1, 100), segment(T0 + 10, 100), segment(T0, 100, channel="EHN")]
    names = sorted(p.name for p in export_sac(parts, tmp_path))
    assert names == ["EHN.sac", "EHZ.sac", "EHZ_02.sac"]
    again = export_sac(parts, tmp_path)
    assert len(set(tmp_path.glob("*.sac"))) == 6 and all("-2" in p.name for p in again)
    loaded = load_files(sorted(tmp_path.glob("EHZ*.sac"))[:1])
    assert loaded[0].source == "file"


def test_simulated_data_is_marked(tmp_path):
    (path,) = export_sac([segment(nslc="XX.SIMUL.00.EHZ", source="simulation")], tmp_path,
                         sensitivities={"EHZ": 1.0})
    assert sac_headers(path)["kuser2"].strip() == "SIMULATD"
    assert "user0" not in sac_headers(path)


def test_bad_file_and_empty_selection(tmp_path):
    bad = tmp_path / "x.sac"
    bad.write_text("nonsense")
    with pytest.raises(ValueError):
        load_files([bad])
    with pytest.raises(ValueError):
        sac_headers(bad)
    with pytest.raises(ValueError):
        export_sac([], tmp_path)


def test_miniseed_and_csv(tmp_path):
    parts = [segment(T0, 100), segment(T0 + 5, 100)]
    loaded = read_segments(write_miniseed(tmp_path / "a.mseed", parts))
    assert [p.npts for p in loaded] == [100, 100] and loaded[0].data.dtype == np.int32
    lines = export_csv(parts, tmp_path / "a.csv").read_text().splitlines()
    assert len(lines) == 201 and lines[2].endswith(",1")
