"""Reference data for the Android detection, matching and audio tests, made with the desktop program.

    PYTHONPATH=. python android/tools/make_record_fixtures.py android/core/src/test/resources
"""
import sys

import numpy as np

from app.app_config import SCHEMA
from app.audio.sonification import sonify
from app.models.usgs_event import UsgsEvent
from app.models.waveform import Segment
from app.processing import event_matcher
from app.processing.event_detector import EventDetector

out = sys.argv[1]
rng = np.random.default_rng(23)

# ---- detection: bursts of several kinds, a clipped one, a short one and a gap in the middle of one
trace = rng.normal(0, 100, 120000) + 3000
for at, length, size in ((6000, 800, 3000), (15000, 150, 900), (24000, 1500, 1500), (26200, 400, 2000),
                         (40000, 60, 5000), (55000, 700, 9_000_000), (76000, 2000, 2500), (100000, 600, 1200)):
    trace[at:at + length] += rng.normal(0, size, length) * np.linspace(1, 0.3, length)
trace = np.clip(trace, -8388608, 8388607).astype(np.int32)
np.savetxt(f"{out}/detector_signal.txt", trace, fmt="%d")
gaps = ((70000, 70100), (100250, 100400))
base = {f.key: f.default for f in SCHEMA["detection"][1]}
cases = {"usual": {}, "unfiltered": {"filter_enabled": False, "separation_seconds": 5.0, "min_event_seconds": 4.0},
         "short_max": {"max_event_seconds": 8.0, "on_threshold": 3.0}}
with open(f"{out}/detector_events.txt", "w") as f:
    for name, change in cases.items():
        events = []
        def record(kind, e):
            if kind != "start":
                events.append(f"{name} {kind} {e.start:.4f} {e.end:.4f} {e.peak_ratio:.4f} {e.peak_amplitude:.3f} "
                              f"{int(e.clipped)} {int(e.data_gap)}")
        detector = EventDetector({**base, **change}, record, clock=lambda: 0.0)
        i = 0
        while i < len(trace):
            n = 137
            inside = next((b for a, b in gaps if a <= i < b), None)
            if inside:
                i = inside
                continue
            for a, _ in gaps:
                if i < a < i + n:
                    n = a - i
            detector.process(Segment("XX.TEST.00.EHZ", 1000.0 + i / 100, 100.0, trace[i:i + n]))
            i += n
        detector.finish()
        f.write("\n".join(events) + "\n")
        print(name, len(events))

# ---- matching
quakes, home = [], (34.0, -118.0)
start = 1_800_000_000.0
for i in range(400):
    near = i % 2 == 0
    lat = home[0] + rng.uniform(-3, 3) if near else rng.uniform(-80, 80)
    lon = home[1] + rng.uniform(-3, 3) if near else rng.uniform(-180, 180)
    from app.utilities.unit_conversion import haversine_km, KM_PER_DEGREE
    d = haversine_km(*home, lat, lon)
    depth = None if i % 11 == 0 else float(rng.uniform(0, 40) if i % 5 else rng.uniform(40, 600))
    p = event_matcher.travel_times(round(d / KM_PER_DEGREE, 2), round(min(max(depth or 10.0, 0), 700)))[0] or 800.0
    offset = float(rng.uniform(-10, 10) if i % 3 == 0 else rng.uniform(-60, 200))
    magnitude = None if i % 13 == 0 else float(round(rng.uniform(0.5, 7.5), 1))
    quakes.append(UsgsEvent(f"q{i}", start - p - offset, lat, lon, depth, magnitude))
with open(f"{out}/matcher.txt", "w") as f:
    for q in quakes:
        found = event_matcher.match_event(start, *home, [q])
        text = "none" if not found else (f"{found[0].category.split()[0]} {found[0].score} "
                                         f"{found[0].distance_km:.3f} {found[0].predicted_p - start:.2f}")
        f.write(f"{q.id} {q.time:.3f} {q.latitude:.6f} {q.longitude:.6f} {q.depth_km} {q.magnitude} {text}\n")
    ranked = event_matcher.match_event(start, *home, quakes)
    f.write("ranked " + " ".join(m.usgs_id for m in ranked) + "\n")
print("matched", sum(1 for q in quakes if event_matcher.match_event(start, *home, [q])))

# ---- audio
t = np.arange(3000) / 100
x = (800 * np.sin(2 * np.pi * 3 * t) * np.exp(-((t - 12) / 6) ** 2) + rng.normal(0, 60, 3000) + 1500).astype(np.int32)
np.savetxt(f"{out}/audio_signal.txt", x, fmt="%d")
parts = [Segment("XX.TEST.00.EHZ", 0.0, 100.0, x[:1700]), Segment("XX.TEST.00.EHZ", 19.0, 100.0, x[1700:])]
for name, args in (("usual", dict()), ("pitched", dict(pitch=1.5, gain=0.7)),
                   ("slowed", dict(speed=60.0, out_rate=22050, slow=22050 / 8000)),
                   ("lower", dict(speed=1000.0, pitch=0.5, out_rate=48000))):
    audio = sonify(parts, **args)
    audio.astype(">f4").tofile(f"{out}/audio_{name}.f32")
    print(name, len(audio))
