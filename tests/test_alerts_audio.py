import wave
from datetime import datetime

import numpy as np
import pytest

from app.audio.sonification import slow_factor, sonify
from app.audio.wav_exporter import write_wav
from app.models.seismic_event import SeismicEvent
from app.models.station import Station
from app.models.usgs_event import UsgsEvent
from app.notifications.notification_manager import NotificationManager, in_quiet_hours
from conftest import T0, segment


def manager(repos, settings, now):
    m = NotificationManager(repos.alerts, settings, clock=lambda: now[0])
    log = []
    m.desktop = lambda t, msg: log.append("desktop")
    m.sound = lambda: log.append("sound")
    m.silence = lambda: log.append("silence")
    return m, log


def event(ratio=10.0, i=1):
    return SeismicEvent(i, "AM.R0000.00.EHZ", T0, peak_ratio=ratio)


def test_threshold_cooldown_repeat_and_acknowledge(repos, settings):
    now = [T0]
    settings.set("alerts", repeat=True, repeat_seconds=5.0)
    m, log = manager(repos, settings, now)
    assert not m.local_event(event(2.0))
    assert m.local_event(event()) and not m.local_event(event(i=2))
    assert log == ["desktop", "sound"]
    now[0] += 6
    m.tick()
    assert log[-1] == "sound" and len(log) == 3
    m.acknowledge()
    now[0] += 60
    m.tick()
    assert log[-1] == "silence" and m.active is None
    assert repos.alerts.history()[0]["acknowledged"]


def test_alert_clears_from_the_screen_but_stays_in_history(repos, settings):
    now = [T0]
    m, log = manager(repos, settings, now)
    assert m.local_event(event())
    now[0] += 29
    m.tick()
    assert m.active
    now[0] += 2
    m.tick()
    assert m.active is None and "silence" not in log
    assert len(repos.alerts.history()) == 1 and not repos.alerts.history()[0]["acknowledged"]
    settings.set("alerts", display_seconds=0)               # 0: until acknowledged
    now[0] += 120
    assert m.local_event(event(i=2))
    now[0] += 3600
    m.tick()
    assert m.active
    m.acknowledge()
    settings.set("alerts", display_seconds=30, repeat=True, repeat_max_seconds=100.0)
    now[0] += 120
    assert m.local_event(event(i=3))
    now[0] += 60
    m.tick()
    assert m.active                                          # a repeating alarm stays until it stops
    now[0] += 60
    m.tick()
    m.tick()
    assert m.active is None


def test_quiet_hours(repos, settings):
    assert in_quiet_hours("22:00", "07:00", datetime(2026, 1, 1, 23, 0))
    assert not in_quiet_hours("22:00", "07:00", datetime(2026, 1, 1, 12, 0))
    assert not in_quiet_hours("bad", "07:00", datetime(2026, 1, 1, 1, 0))
    settings.set("alerts", quiet_enabled=True, quiet_start="00:00", quiet_end="23:59")
    now = [datetime(2026, 6, 1, 12, 0).timestamp()]
    m, log = manager(repos, settings, now)
    assert m.local_event(event()) and log == []
    assert repos.alerts.history()[0]["delivered"] == "quiet hours"


def test_usgs_alerts_only_new_recent_nearby(repos, settings):
    settings.set("alerts", usgs_enabled=True, usgs_min_magnitude=4.0, usgs_radius_km=500.0,
                 usgs_cooldown=0.0)
    now = [T0]
    m, _ = manager(repos, settings, now)
    station = Station(latitude=0, longitude=0)
    quakes = [UsgsEvent("near", T0 - 60, 0, 1, 10, 5.0), UsgsEvent("far", T0 - 60, 0, 40, 10, 6.0),
              UsgsEvent("old", T0 - 7200, 0, 1, 10, 6.0), UsgsEvent("small", T0 - 60, 0, 1, 10, 2.0),
              UsgsEvent("nomag", T0 - 60, 0, 1, 10, None)]
    assert m.usgs_events(quakes, station) == 1 and m.usgs_events(quakes, station) == 0
    assert repos.alerts.history()[0]["reference"] == "near"


def tone(seconds=200, f=2.0):
    t = np.arange(int(seconds * 100)) / 100
    return np.round(1000 * np.sin(2 * np.pi * f * t)).astype(np.int32)


def dominant(audio, rate):
    spectrum = np.abs(np.fft.rfft(audio * np.hanning(len(audio))))
    return np.fft.rfftfreq(len(audio), 1 / rate)[spectrum.argmax()]


def test_time_compression_and_pitch(tmp_path):
    data = tone()
    seg = segment(data=data)
    audio = sonify([seg], speed=100, out_rate=22050)
    assert len(audio) / 22050 == pytest.approx(2.0, rel=0.01)
    assert dominant(audio, 22050) == pytest.approx(200, rel=0.02)
    shifted = sonify([seg], speed=100, pitch=2.0, out_rate=22050)
    assert len(shifted) == len(audio) and dominant(shifted, 22050) == pytest.approx(400, rel=0.03)
    assert np.abs(sonify([seg], speed=100, gain=0.5, out_rate=22050)).max() <= 0.46
    assert np.array_equal(seg.data, tone())
    path = write_wav(tmp_path / "a.wav", audio, 22050)
    with wave.open(str(path)) as handle:
        assert (handle.getframerate(), handle.getnchannels(), handle.getsampwidth()) == (22050, 1, 2)
        assert handle.getnframes() == len(audio)


def test_lower_playback_rate_is_slower_and_lower():
    seg = segment(data=tone())
    assert slow_factor("normal", 44100) == 1.0 and slow_factor("11025", 44100) == 4.0
    assert slow_factor("32000", 22050) == 1.0                      # never faster than normal
    normal = sonify([seg], speed=100, out_rate=22050)
    slower = sonify([seg], speed=100, out_rate=22050, slow=slow_factor("11025", 22050))
    assert len(slower) == pytest.approx(2 * len(normal), rel=0.01)
    assert dominant(slower, 22050) == pytest.approx(dominant(normal, 22050) / 2, rel=0.02)
    assert np.array_equal(seg.data, tone())


def test_gaps_are_silence_and_bad_input_rejected():
    parts = [segment(T0, data=tone(50)), segment(T0 + 150, data=tone(50))]
    audio = sonify(parts, speed=100, out_rate=22050)
    assert np.abs(audio[int(0.8 * 22050):int(1.2 * 22050)]).max() < 0.05
    with pytest.raises(ValueError):
        sonify([segment(), segment(channel="EHN")])
    with pytest.raises(ValueError):
        sonify([])
