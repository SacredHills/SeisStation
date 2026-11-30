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
