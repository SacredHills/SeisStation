"""Build assets/maps/faults.geojson from the GEM Global Active Faults Database.

    python tools/make_faults.py FILE

FILE is geojson/gem_active_faults_harmonized.geojson from
github.com/GEMScienceTools/gem-global-active-faults (CC BY-SA 4.0). Lines are simplified,
coordinates rounded and all attributes dropped. The result keeps the same license.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_basemap import parts, simplify  # noqa: E402

TOLERANCE = 0.01        # degrees, roughly 1 km
OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "maps" / "faults.geojson"


def build(source: dict) -> dict:
    features = []
    for feature in source["features"]:
        for line in parts(feature["geometry"]):
            if len(line) > 1:
                features.append({"type": "Feature", "properties": {},
                                 "geometry": {"type": "LineString", "coordinates": simplify(line, TOLERANCE)}})
    return {"type": "FeatureCollection",
            "license": "CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/",
            "source": "GEM Global Active Faults Database (Styron and Pagani, 2020), "
                      "https://github.com/GEMScienceTools/gem-global-active-faults; simplified, attributes removed",
            "features": features}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    result = build(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    OUTPUT.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    print(f"{OUTPUT}: {len(result['features'])} lines, {OUTPUT.stat().st_size / 1e6:.1f} MB")
