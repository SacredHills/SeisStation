"""The IASP91 first P and S arrival table used for event matching, made with ObsPy TauP.

The phases are the desktop program's (app/processing/event_matcher.py).

    PYTHONPATH=. python android/tools/make_traveltimes.py android/core/src/main/resources/iasp91.bin \
        android/core/src/test/resources/traveltimes.txt
"""
import struct
import sys

import numpy as np

from app.processing.event_matcher import travel_times

DEPTHS = [0, 3, 6, 10, 15, 20, 25, 30, 35, 45, 60, 80, 100, 130, 165, 210, 260, 310, 360, 410, 460, 510, 560,
          610, 660, 700]
DISTANCES = ([i * 0.1 for i in range(30)] + [3 + i * 0.25 for i in range(68)] + [20 + i * 0.5 for i in range(40)]
             + list(range(40, 181)))

with open(sys.argv[1], "wb") as out:
    out.write(struct.pack(">ii", len(DEPTHS), len(DISTANCES)))
    out.write(struct.pack(f">{len(DEPTHS)}f", *DEPTHS))
    out.write(struct.pack(f">{len(DISTANCES)}f", *DISTANCES))
    for phase in (0, 1):
        for depth in DEPTHS:
            row = [travel_times(round(float(d), 2), float(depth))[phase] for d in DISTANCES]
            out.write(struct.pack(f">{len(row)}h", *(-1 if t is None else round(t * 10) for t in row)))
        print("phase", phase, "done", flush=True)

rng = np.random.default_rng(11)
with open(sys.argv[2], "w") as out:
    for i in range(600):
        degrees = round(float(rng.uniform(0, 12) if i % 2 else rng.uniform(0, 180)), 2)
        depth = float(round(rng.uniform(0, 60) if i % 3 else rng.uniform(0, 700)))
        p, s = travel_times(degrees, depth)
        out.write(f"{degrees} {depth} {-1 if p is None else round(p, 3)} {-1 if s is None else round(s, 3)}\n")
