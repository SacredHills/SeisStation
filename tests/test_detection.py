import numpy as np
import pytest
from obspy.signal.trigger import recursive_sta_lta

from app.acquisition.simulation import SyntheticGenerator
from app.app_config import defaults
from app.models.usgs_event import UsgsEvent
from app.processing import event_matcher as em
from app.processing.event_detector import EventDetector
from app.processing.sta_lta import StaLta
from conftest import T0, noise, segment


def config(**changes):
    return {**defaults()["detection"], "lta_seconds": 10.0, "separation_seconds": 15.0, **changes}


def run(detector, data, start=T0, channel="EHZ", packet=25):
    for i in range(0, len(data), packet):
        detector.process(segment(start + i / 100, data=data[i:i + packet], channel=channel))


def quake(seconds=120, at=40.0, amplitude=1.0, seed=3):
    gen = SyntheticGenerator(100, noise=50, seed=seed)
    gen.inject("earthquake", T0 + at)
    data = gen.samples(T0, seconds * 100)
    if amplitude != 1.0:
        data = np.round(data * amplitude).astype(np.int32)
    return data


def collect(**changes):
    events = []
    detector = EventDetector(config(**changes), lambda kind, e: events.append((kind, e)))
    return detector, events


def test_sta_lta_incremental_matches_batch_and_obspy():
    x = np.random.default_rng(0).normal(0, 1, 5000)
    x[3000:3100] *= 20
    whole = StaLta(0.5, 5, 100).process(x)
    chunked = StaLta(0.5, 5, 100)
    pieces = np.concatenate([chunked.process(x[i:i + 37]) for i in range(0, len(x), 37)])
    assert np.allclose(whole, pieces)
    assert whole[:500].max() == 0                      # warm-up suppressed
    reference = recursive_sta_lta(x, 50, 500)
    assert np.allclose(whole[2800:], reference[2800:], rtol=0.02)


def test_detects_synthetic_earthquake_once():
    detector, events = collect()
    run(detector, quake())
    kinds = [k for k, _ in events]
    assert kinds == ["start", "end"]
    event = events[-1][1]
    assert event.start == pytest.approx(T0 + 40, abs=1.0)
    assert event.duration > 10 and event.peak_ratio > 4 and event.peak_amplitude > 3000
    assert not event.clipped and not event.data_gap


def test_quiet_noise_and_startup_do_not_trigger():
    detector, events = collect()
    run(detector, noise(600) + 20000)                 # large DC offset
    assert events == []


def test_offset_step_during_warmup_is_ignored():
    detector, events = collect()
    data = noise(60)
    data[200:260] += 30000
    run(detector, data)
    assert events == []


def test_short_glitch_is_not_an_event():
    detector, events = collect(min_trigger_seconds=1.0, filter_enabled=False, sta_seconds=0.1)
    data = noise(60)
    data[3000:3003] += 800
    run(detector, data)
    assert [k for k, _ in events] in ([], ["start", "cancel"])
    assert not any(k == "end" for k, _ in events)


def test_gap_resets_warmup_and_flags_open_event():
    detector, events = collect()
    data = quake()
    run(detector, data[:4300])                         # event open
    assert detector.event
    run(detector, data[6000:6500], start=T0 + 60)      # 17 s gap
    assert events[-1][1].data_gap
    assert detector.ratio("AM.R0000.00.EHZ") == 0      # warming up again


def test_stream_stop_closes_event():
    now = [0.0]
    events = []
    detector = EventDetector(config(), lambda k, e: events.append(k), clock=lambda: now[0])
    run(detector, quake()[:4400])
    now[0] = 100.0
    detector.tick()
    assert events == ["start", "end"]


def test_clipping_flag_and_invalid_samples():
    detector, events = collect(clip_level=5000)
    run(detector, quake())
    assert events[-1][1].clipped
    detector, events = collect()
    data = noise(30).astype(float)
    data[2000] = np.nan
    run(detector, data)
    assert events == []


def test_events_separate_or_merge():
    gen = SyntheticGenerator(100, noise=50, seed=1)
    gen.inject("large_impulse", T0 + 20)
    gen.inject("large_impulse", T0 + 50)
    data = gen.samples(T0, 8000)
    detector, events = collect(separation_seconds=5.0, min_trigger_seconds=0.2, min_event_seconds=0.0)
    run(detector, data)
    assert [k for k, _ in events].count("start") == 2
    detector, events = collect(separation_seconds=40.0, min_trigger_seconds=0.2, min_event_seconds=0.0)
    run(detector, data)
    assert [k for k, _ in events].count("start") == 1


def test_coincidence_requires_two_channels():
    cfg = dict(coincidence_enabled=True, channels="EHZ,EHN")
    detector, events = collect(**cfg)
    z, n = quake(), noise(120, seed=9)
    for i in range(0, len(z), 25):
        run(detector, z[i:i + 25], T0 + i / 100, "EHZ")
        run(detector, n[i:i + 25], T0 + i / 100, "EHN")
    assert events == []
    detector, events = collect(**cfg)
    n = quake(seed=11)
    for i in range(0, len(z), 25):
        run(detector, z[i:i + 25], T0 + i / 100, "EHZ")
        run(detector, n[i:i + 25], T0 + i / 100, "EHN")
    assert [k for k, _ in events] == ["start", "end"]
    assert events[-1][1].channels == ["AM.R0000.00.EHN", "AM.R0000.00.EHZ"]


def test_per_channel_override_and_disable():
    detector, events = collect(channel_overrides='{"EHZ": {"on_threshold": 90}}')
    run(detector, quake())
    assert events == []
    detector, events = collect(enabled=False)
    run(detector, quake())
    assert events == []


def catalogue(**changes):
    values = dict(id="us1", time=T0, latitude=0.0, longitude=5.0, depth_km=10.0, magnitude=6.0)
    values.update(changes)
    return UsgsEvent(**values)


@pytest.mark.parametrize("magnitude, distance, dropped", [
    (1.6, 3500, True), (4.2, 11000, True), (0.2, 700, True), (1.8, 4000, True),
    (4.1, 200, False), (3.0, 200, False), (2.0, 100, False), (6.0, 9000, False), (1.5, 10, False),
    (None, 9000, False)])
def test_quakes_too_small_for_their_distance_are_not_matched(magnitude, distance, dropped):
    assert em.too_small(magnitude, distance) is dropped


def test_matching_categories():
    p, s = em.travel_times(5.0, 10.0)
    assert 60 < p < 90 and s > p
    (match,) = em.match_event(T0 + p + 3, 0.0, 0.0, [catalogue()])
    assert match.category == em.POTENTIAL and match.distance_km == pytest.approx(556, abs=2)
    (late,) = em.match_event(T0 + s + 20, 0.0, 0.0, [catalogue()])
    assert late.category == em.POSSIBLE
    (weak,) = em.match_event(T0 + p, 0.0, 0.0, [catalogue(magnitude=3.5)])      # a little small
    assert weak.category == em.POSSIBLE and "small" in weak.explanation
    assert em.match_event(T0 + p, 0.0, 0.0, [catalogue(magnitude=1.5)]) == []   # far too small
    (unknown,) = em.match_event(T0 + p, 0.0, 0.0, [catalogue(magnitude=None, depth_km=None)])
    assert unknown.category == em.POSSIBLE
    assert em.match_event(T0 - 100, 0.0, 0.0, [catalogue()]) == []
    assert em.match_event(T0 + 3000, 0.0, 0.0, [catalogue()]) == []
    assert em.match_event(T0 + p, 0.0, 0.0, [catalogue()], max_distance_km=100) == []
