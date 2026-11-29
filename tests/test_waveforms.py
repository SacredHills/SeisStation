import numpy as np

from app.acquisition.acquisition_manager import AcquisitionManager, ReorderStage
from app.acquisition.data_buffer import DataBuffer
from app.models.station import Station
from app.models.waveform import Segment, merge_segments
from app.processing import waveform_processor
from app.processing.resampling import minmax_envelope
from conftest import T0, segment, wait_for

NSLC = "AM.R0000.00.EHZ"


def test_contiguous_data_merge_and_gaps_stay_gaps():
    buffer = DataBuffer()
    for i in (0, 1, 3):
        buffer.add(segment(T0 + i, 100))
    parts = buffer.get(NSLC)
    assert [(p.start, p.npts) for p in parts] == [(T0, 200), (T0 + 3, 100)]
    assert buffer.gaps(NSLC) == [(T0 + 2, T0 + 3)]


def test_late_packet_fills_gap_and_duplicates_are_dropped():
    buffer = DataBuffer()
    for i in (0, 2, 1):
        assert sum(p.npts for p in buffer.add(segment(T0 + i, 100))) == 100
    assert buffer.add(segment(T0 + 1, 100)) == []
    assert sum(p.npts for p in buffer.get(NSLC)) == 300
    assert buffer.stats.duplicate_samples == 100 and buffer.stats.conflicting_samples == 0
    times = np.concatenate([p.times() for p in buffer.get(NSLC)])
    assert np.all(np.diff(times) > 0)


def test_partial_overlap_returns_only_new_samples_and_flags_conflicts():
    buffer = DataBuffer()
    buffer.add(segment(T0, 100))
    new = buffer.add(segment(T0 + 0.5, 100))     # different values on the overlap
    assert [(p.start, p.npts) for p in new] == [(T0 + 1.0, 50)]
    assert new[0].data[0] == 50
    assert buffer.stats.conflicting_samples == 50
    assert buffer.get(NSLC)[0].data[:100].tolist() == list(range(100))   # original kept
    buffer.add(segment(T0 + 0.005, 50))
    assert buffer.stats.misaligned_overlaps == 1


def test_get_is_half_open_and_returns_copies():
    buffer = DataBuffer()
    buffer.add(segment(T0, 100))
    (part,) = buffer.get(NSLC, T0 + 0.1, T0 + 0.2)
    assert part.data.tolist() == list(range(10, 20))
    part.data[:] = 0
    assert buffer.get(NSLC)[0].data[10] == 10


def test_buffer_is_bounded_by_time_and_memory():
    buffer = DataBuffer(seconds=10)
    for i in range(60):
        buffer.add(segment(T0 + i, 100))
    start, end = buffer.bounds()
    assert end - start <= 10.01 and end == T0 + 60
    small = DataBuffer(seconds=3600, memory_limit_bytes=40_000)
    for i in range(600):
        small.add(segment(T0 + i, 100))
    assert small.nbytes <= 45_000 and small.get(NSLC)[-1].data[-1] == 99


def test_reorder_stage_waits_for_late_packet():
    now = [0.0]
    stage = ReorderStage(1.0, clock=lambda: now[0])
    assert len(stage.push(segment(T0, 100))) == 1
    assert stage.push(segment(T0 + 2, 100)) == []
    out = stage.push(segment(T0 + 1, 100))
    assert [s.start for s in out] == [T0 + 1, T0 + 2]
    assert stage.push(segment(T0 + 5, 100)) == []
    now[0] = 2.0
    assert [s.start for s in stage.poll()] == [T0 + 5]


def test_envelope_preserves_extremes():
    y = np.zeros(100_000)
    y[12345], y[98765] = 7.0, -9.0
    x, reduced = minmax_envelope(np.arange(len(y)), y, 1000)
    assert len(reduced) <= 1010 and reduced.max() == 7 and reduced.min() == -9
    assert np.all(np.diff(x) >= 0)


def test_display_processing_marks_gaps_and_leaves_source_alone():
    data = np.full(100, 1000, dtype=np.int32)
    parts = [segment(T0, data=data), segment(T0 + 3, data=data)]
    trace = waveform_processor.prepare(parts, T0, T0 + 10)
    assert trace.gaps == [(T0 + 1, T0 + 3)] and np.isnan(trace.y).sum() == 1
    assert np.nanmax(np.abs(trace.y)) == 0 and data[0] == 1000
    physical = waveform_processor.prepare(parts, T0, T0 + 10, remove_mean=False, scale=0.001, units="m/s")
    assert physical.peak == 1.0


def test_manager_failover_backfills_without_duplicates(settings):
    buffer = DataBuffer()
    manager = AcquisitionManager(buffer)
    manager.sources = {"udp": object(), "seedlink": object()}
    manager.mode, manager.active, manager.preferred, manager.failover_seconds = "failover", "udp", "udp", 0.2
    import time
    manager._started = time.monotonic()
    seen = []
    manager.consumers.append(lambda segs: seen.extend(segs))
    for i in range(3):
        manager.route("udp", segment(T0 + i, source="udp"))
        manager.route("seedlink", segment(T0 + i, source="seedlink"))
    time.sleep(0.3)
    for i in range(3, 6):
        manager.route("seedlink", segment(T0 + i, source="seedlink"))
    manager.check_failover()
    assert manager.active == "seedlink" and manager.switches == 1
    (merged,) = merge_segments([s.__class__(s.nslc, s.start, s.sample_rate, s.data, "x") for s in seen])
    assert merged.npts == 600 and merged.start == T0


def test_simulation_end_to_end(settings):
    buffer = DataBuffer()
    manager = AcquisitionManager(buffer)
    settings.set("connection", mode="simulation")
    manager.start(settings.section("connection"), Station())
    try:
        assert wait_for(lambda: len(buffer.channels()) == 3, 5)
        assert all(c.startswith("XX.SIMUL") for c in buffer.channels())
        assert all(s.simulated for s in buffer.snapshot())
    finally:
        manager.stop()
    assert not manager.running


def test_bandpassed_samples_do_not_change_when_newer_data_arrives():
    rate = 100.0
    noise = np.random.default_rng(1).normal(0, 50, 6000)
    swell = 600 * np.sin(2 * np.pi * 0.2 * np.arange(6000) / rate)
    data = (16000 + noise + swell).astype(np.int32)

    def shown(count):
        segment = Segment("AM.R0000.00.EHZ", T0, rate, data[:count])
        return waveform_processor.prepare([segment], T0 + 20, T0 + count / rate,
                                          max_points=20000, band=(0.7, 10.0))

    before, after = shown(5000), shown(5100)
    # every sample drawn before the new second arrived is still where it was
    old = np.interp(before.x, after.x, after.y)
    assert np.allclose(old, before.y, atol=0.5)
    assert np.std(before.y) > 5          # the filter still passes the noise band
