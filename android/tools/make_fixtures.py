"""Reference data for the Android core tests, made with ObsPy, SciPy and the desktop program.

Run from the repository root:
    PYTHONPATH=. python android/tools/make_fixtures.py android/core/src/test/resources
"""
import io, sys
import numpy as np
from obspy import Trace, UTCDateTime
from app.processing.filtering import StreamingFilter
from app.processing.spectrogram_processor import compute
from app.models.waveform import Segment

out = sys.argv[1]
rng = np.random.default_rng(7)

def write(name, data, encoding, order=">"):
    tr = Trace(np.asarray(data))
    tr.stats.network, tr.stats.station, tr.stats.location, tr.stats.channel = "XX", "TEST", "00", "EHZ"
    tr.stats.sampling_rate = 100.0
    tr.stats.starttime = UTCDateTime("2026-03-04T05:06:07.123456")
    buf = io.BytesIO()
    tr.write(buf, format="MSEED", encoding=encoding, reclen=512, byteorder=order)
    open(f"{out}/{name}.mseed", "wb").write(buf.getvalue())
    np.savetxt(f"{out}/{name}.txt", np.asarray(data), fmt="%d")

# differences of every size, so that every packing mode occurs
steps = np.concatenate([rng.integers(-7, 8, 700), rng.integers(-15, 16, 500), rng.integers(-31, 32, 400),
                        rng.integers(-120, 121, 400), rng.integers(-500, 501, 400), rng.integers(-16000, 16001, 300),
                        rng.integers(-300000, 300001, 200), rng.integers(-7, 8, 300),
                        rng.integers(-100_000_000, 100_000_001, 60)])
walk = np.cumsum(steps)
walk = np.clip(walk, -400_000_000, 400_000_000).astype(np.int32)
write("steim2", walk, "STEIM2")
write("steim1", walk, "STEIM1")
write("steim2le", walk[:900], "STEIM2", "<")
write("int32", walk[:300], "INT32")
write("int16", rng.integers(-30000, 30000, 400).astype(np.int16), "INT16")

# filter and spectrogram reference from the desktop program's own code
x = (1000 * np.sin(2 * np.pi * 3 * np.arange(2000) / 100) + rng.normal(0, 200, 2000) + 5000).astype(np.int32)
np.savetxt(f"{out}/signal.txt", x, fmt="%d")
for name, lo, hi in (("band_a", 0.7, 9.0), ("band_b", 0.1, 2.0), ("band_c", 1.0, 45.0), ("band_d", 5.0, 20.0)):
    np.savetxt(f"{out}/{name}.txt", StreamingFilter(lo, hi, 100.0)(x.astype(float)), fmt="%.5f")
spec = compute([Segment("XX.TEST.00.EHZ", 0.0, 100.0, x)], 0.0, 20.0, fft_size=256, max_columns=20)
np.savetxt(f"{out}/spectrogram.txt", spec.db.T, fmt="%.4f")

# detection reference from the desktop program's picker, associator and station choice
from app.network import associator
from app.network.picker import Picker
from app.network.stations import RemoteStation, choose
from app.utilities.unit_conversion import haversine_km

# three bursts, the second too close to the first to count, and a gap before the third
trace = rng.normal(0, 100, 30000) + 2000
for at, length, size in ((6000, 600, 2500), (7200, 300, 2500), (12000, 800, 900), (22000, 500, 3000)):
    trace[at:at + length] += rng.normal(0, size, length)
trace = trace.astype(np.int32)
np.savetxt(f"{out}/picker_signal.txt", trace, fmt="%d")
picker, picks = Picker(5.0), []
for i in range(0, len(trace), 137):
    start = 1000 + i / 100
    if i >= 137 * 120:
        start += 30                                     # the gap
    picks += picker.process(Segment("XX.TEST.00.EHZ", start, 100.0, trace[i:i + 137]))
np.savetxt(f"{out}/picker_picks.txt", picks, fmt="%.4f")

def network(seed, count):
    r = np.random.default_rng(seed)
    return [RemoteStation("XT", f"S{i:02}", "", "HHZ", round(36.5 + r.uniform(-1.8, 1.8), 4),
                          round(-119.5 + r.uniform(-2.2, 2.2), 4), 100.0, 0.0) for i in range(count)]

lines = []
for case in range(60):
    r = np.random.default_rng(100 + case)
    stations = network(case % 7, 16 + case % 3 * 8)
    lat, lon = 36.5 + r.uniform(-1.2, 1.2), -119.5 + r.uniform(-1.5, 1.5)
    found_picks = []
    if case % 6 == 5:                                   # unrelated triggers
        found_picks = [associator.Pick(s.key, s.latitude, s.longitude, round(5000 + r.uniform(0, 100), 3))
                       for s in stations[:10]]
    else:
        for s in stations:
            d = haversine_km(lat, lon, s.latitude, s.longitude)
            if d < 150 + case * 6 and r.random() > 0.08:
                t = 5000 + float(associator.travel_time(d)) + r.normal(0, 0.15 + 0.1 * (case % 4))
                found_picks.append(associator.Pick(s.key, s.latitude, s.longitude, round(t, 3)))
        if case % 3 == 0:
            s = stations[-1]
            found_picks.append(associator.Pick("XT.BAD", s.latitude, s.longitude, 4980.0))
    minimum = 4 + case % 3
    e = associator.locate(found_picks, [(s.key, s.latitude, s.longitude) for s in stations], minimum)
    lines.append(f"case {minimum}")
    lines += [f"station {s.key} {s.latitude} {s.longitude}" for s in stations]
    lines += [f"pick {p.station} {p.latitude} {p.longitude} {p.time}" for p in found_picks]
    lines.append("none" if e is None else
                 f"estimate {e.latitude:.5f} {e.longitude:.5f} {e.origin:.4f} {e.rms:.4f} {e.stations}")
open(f"{out}/associator.txt", "w").write("\n".join(lines) + "\n")

many = sorted((RemoteStation("CI", f"C{i:03}", "", "HHZ", s.latitude, s.longitude, 100.0,
                             round(haversine_km(36.5, -119.5, s.latitude, s.longitude), 4))
               for i, s in enumerate(network(11, 120))), key=lambda s: s.distance_km)
lines = [f"station {s.key} {s.latitude} {s.longitude} {s.distance_km}" for s in many]
for count in (0, 5, 12, 30, 60, 119, 200):
    lines.append(f"choose {count} " + " ".join(s.key for s in choose(many, count, 400.0)))
open(f"{out}/choose.txt", "w").write("\n".join(lines) + "\n")

# pen reference from the desktop program's drum calibration
from app.drum.drum_calibration import deflection_mm, pen_kernel
from app.models.calibration_profile import CalibrationProfile

for name, damping, freq in (("pen_a", 0.7, 15.0), ("pen_b", 0.2, 5.0), ("pen_c", 1.5, 40.0)):
    np.savetxt(f"{out}/{name}.txt", pen_kernel(100.0, freq, damping), fmt="%.12e")
profile = CalibrationProfile(input_units="counts", mm_per_count=0.004, zero_offset_counts=5000.0,
                             stylus_gain=1.5, needle_sensitivity=0.8)
drum = {"auto_zero_seconds": 10.0, "amplitude_gain": 1.2, "damping": 0.7, "pen_frequency": 15.0,
        "zero_adjust_mm": 1.5, "max_deflection_mm": 4.0}
np.savetxt(f"{out}/deflection.txt", deflection_mm(x, 100.0, profile, drum), fmt="%.6f")
