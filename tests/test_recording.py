import numpy as np
import pytest

from app.models.seismic_event import SeismicEvent
from app.recording import event_recorder as er
from app.recording.miniseed_exporter import read_segments
from app.recording.recording_manager import RecordingManager, load_info
from app.recording.rolling_recorder import RollingRecorder
from app.recording.sac_importer import load_files
from conftest import T0, noise, segment, wait_for

HOUR = 3600 * (T0 // 3600)


def packets(start, seconds, data=None):
    data = noise(seconds) if data is None else data
    return [segment(start + i / 100, data=data[i:i + 100]) for i in range(0, int(seconds * 100), 100)]


def test_continuous_splits_hours_and_preserves_data(tmp_path, repos):
    recorder = RollingRecorder(tmp_path, repos.recordings, flush_seconds=999)
    data = noise(20)
    start = HOUR + 3590
    for p in packets(start, 20, data):
        recorder.add([p])
        recorder.flush()
    recorder.close()
    files = sorted(tmp_path.rglob("*.mseed"))
    assert len(files) == 2
    loaded = [s for f in files for s in read_segments(f)]
    assert np.array_equal(np.concatenate([s.data for s in loaded]), data)
    assert [r.status for r in repos.recordings.all()] == ["complete", "complete"]


def test_continuous_recovery_trims_partial_record(tmp_path, repos):
    recorder = RollingRecorder(tmp_path, repos.recordings, flush_seconds=999)
    recorder.add(packets(HOUR + 10, 10))
    recorder.flush()                                   # "crash": never closed
    (path,) = tmp_path.rglob("*.mseed")
    with open(path, "ab") as handle:
        handle.write(b"x" * 100)
    assert RollingRecorder(tmp_path, repos.recordings).recover() == 1
    (rec,) = repos.recordings.all()
    assert rec.status == "interrupted" and rec.end == pytest.approx(HOUR + 20)
    assert path.stat().st_size % 512 == 0


def test_event_has_pre_and_post_trigger(tmp_path, repos):
    manager = RecordingManager(tmp_path, repos, {"continuous": False, "pre_trigger_seconds": 5,
                                                 "post_trigger_seconds": 3, "flush_seconds": 0.1})
    data = noise(60)
    parts = packets(T0, 60, data)
    event = SeismicEvent(None, parts[0].nslc, T0 + 20)
    repos.events.save(event)
    for p in parts[:21]:
        manager.submit([p])
    folder = manager.start_event(event, parts[:21], {"station": {}, "sensitivities": {}})
    for p in parts[21:35]:
        manager.submit([p])
    event.end = T0 + 30
    manager.end_event(event, {})
    for p in parts[35:]:
        manager.submit([p])
    manager.flush()
    manager.close()
    info = load_info(folder)
    assert info["status"] == "complete"
    assert info["start_epoch"] == pytest.approx(T0 + 15) and info["end_epoch"] == pytest.approx(T0 + 33)
    (seg,) = load_files([folder / "EHZ.sac"])
    assert np.array_equal(seg.data.astype(np.int32), data[1500:3300])
    assert not (folder / er.PART).exists()
    stored = repos.events.get(event.id)
    assert stored.recording_status == "complete" and stored.recording_path == str(folder)
    assert folder.name.startswith("Event_") and folder.parent.parent.name.isdigit()


def test_unfinished_event_is_recovered(tmp_path, repos):
    folder = er.event_folder(tmp_path, T0, False)
    active = er.ActiveRecording(folder, {"kind": "event", "event_id": None, "window_start": T0})
    active.add(packets(T0, 4))
    active.flush()                                     # crash before finalisation
    manager = RecordingManager(tmp_path, repos)
    manager.recover()
    manager.flush()
    manager.close()
    assert load_info(folder)["status"] == "interrupted" and (folder / "EHZ.sac").exists()


def test_manual_recording_and_safe_delete(tmp_path, repos):
    root = tmp_path / "rec"
    manager = RecordingManager(root, repos, {"continuous": False})
    folder = manager.start_manual([], T0, {})
    for p in packets(T0, 5):
        manager.submit([p])
    manager.stop_manual(T0 + 4)
    assert wait_for(lambda: load_info(folder) is not None)
    assert load_info(folder)["end_epoch"] == pytest.approx(T0 + 4)
    with pytest.raises(ValueError):
        manager.delete(str(tmp_path))
    with pytest.raises(ValueError):
        manager.delete(str(root))
    with pytest.raises(ValueError):
        manager.delete(str(folder.parent))
    manager.delete(str(folder))
    assert not folder.exists()
    manager.close()


def test_shutdown_keeps_active_recording(tmp_path, repos):
    manager = RecordingManager(tmp_path, repos, {"continuous": False})
    event = SeismicEvent(None, "AM.R0000.00.EHZ", T0 + 1)
    repos.events.save(event)
    folder = manager.start_event(event, packets(T0, 3), {})
    manager.close()
    assert load_info(folder)["status"] == "interrupted"


def test_retention(tmp_path, repos):
    recorder = RollingRecorder(tmp_path, repos.recordings, flush_seconds=999)
    recorder.add(packets(HOUR, 2))
    recorder.close()
    assert recorder.apply_retention(0) == 0
    assert recorder.apply_retention(1, now=HOUR + 3 * 86400) == 1
    assert not list(tmp_path.rglob("*.mseed")) and not repos.recordings.all()


def test_low_disk_space_is_reported_without_losing_pending_data(tmp_path):
    recorder = RollingRecorder(tmp_path, min_free_mb=10 ** 9, flush_seconds=999)
    recorder.add(packets(HOUR, 2))
    recorder.flush()
    assert "free" in recorder.error and recorder._pending
    recorder.min_free_mb = 0
    recorder.flush()
    assert not recorder.error and list(tmp_path.rglob("*.mseed"))
