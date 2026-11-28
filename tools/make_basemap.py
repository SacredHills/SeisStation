"""Build assets/maps/detail.json from Natural Earth (public domain) GeoJSON.

    python tools/make_basemap.py FOLDER

FOLDER must hold these files from github.com/nvkelso/natural-earth-vector (geojson/):
see SOURCES below. Geometry is simplified and rounded to keep the application small.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

SOURCES = ("ne_10m_admin_1_states_provinces_lines", "ne_10m_admin_2_counties", "ne_10m_lakes",
           "ne_50m_rivers_lake_centerlines", "ne_10m_populated_places_simple", "ne_50m_admin_0_countries",
           "ne_10m_admin_1_label_points_details")
OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "maps" / "detail.json"


def simplify(points, tolerance: float):
    """Douglas-Peucker; returns rounded [lon, lat] pairs."""
    xy = np.asarray(points, float)[:, :2]
    keep = np.zeros(len(xy), bool)
    keep[[0, -1]] = True
    stack = [(0, len(xy) - 1)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        inner = xy[first + 1:last] - xy[first]
        chord = xy[last] - xy[first]
        length = np.hypot(*chord)
        if length > 0:
            distance = np.abs(inner[:, 0] * chord[1] - inner[:, 1] * chord[0]) / length
        else:
            distance = np.hypot(inner[:, 0], inner[:, 1])
        worst = int(np.argmax(distance))
        if distance[worst] > tolerance:
            middle = first + 1 + worst
            keep[middle] = True
            stack += [(first, middle), (middle, last)]
    return np.round(xy[keep], 3).tolist()


def parts(geometry):
    """Every line or ring of a geometry."""
    if geometry is None:
        return []
    kind, c = geometry["type"], geometry["coordinates"]
    if kind == "LineString":
        return [c]
    if kind in ("MultiLineString", "Polygon"):
        return c
    if kind == "MultiPolygon":
        return [ring for polygon in c for ring in polygon]
    return []


def lower(feature) -> dict:
    return {k.lower(): v for k, v in feature["properties"].items()}


def build(folder: Path) -> dict:
    data = {name: json.loads((folder / f"{name}.geojson").read_text(encoding="utf-8"))["features"]
            for name in SOURCES}

    def lines(name, tolerance, select=lambda p: True):
        out = []
        for feature in data[name]:
            p = lower(feature)
            if not select(p):
                continue
            shapes = [simplify(line, tolerance) for line in parts(feature["geometry"]) if len(line) > 1]
            if shapes:
                out.append({"type": "Feature", "properties": {"z": float(p.get("min_zoom") or 0)},
                            "geometry": {"type": "MultiLineString", "coordinates": shapes}})
        return {"type": "FeatureCollection", "features": out}

    lakes = []
    for feature in data["ne_10m_lakes"]:
        p = lower(feature)
        if (p.get("min_zoom") or 0) > 6:
            continue
        g = feature["geometry"]
        polygons = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        shapes = [[ring for ring in (simplify(r, 0.01) for r in polygon) if len(ring) > 3] for polygon in polygons]
        shapes = [s for s in shapes if s]
        if shapes:
            lakes.append({"type": "Feature", "properties": {"z": float(p.get("min_zoom") or 0)},
                          "geometry": {"type": "MultiPolygon", "coordinates": shapes}})

    labels = []     # [lon, lat, text, minimum zoom, kind]; earlier entries win when they collide

    def label(lon, lat, text, zoom, kind):
        if text and lon is not None and lat is not None:
            labels.append([round(float(lon), 3), round(float(lat), 3), text, round(float(zoom), 1), kind])

    for feature in data["ne_50m_admin_0_countries"]:
        p = lower(feature)
        label(p.get("label_x"), p.get("label_y"), p.get("name"), max(0, (p.get("min_label") or 3) - 1.5),
              "country")
    for feature in data["ne_10m_admin_1_label_points_details"]:
        p = lower(feature)
        label(p.get("longitude"), p.get("latitude"), p.get("name"), max(2.8, (p.get("min_label") or 8) - 0.7),
              "state")
    for feature in data["ne_10m_populated_places_simple"]:
        p = lower(feature)
        label(*feature["geometry"]["coordinates"][:2], p.get("name"),
              max(2.0, (p.get("min_zoom") or 9) - 0.5), "city")
    for feature in data["ne_10m_admin_2_counties"]:
        p = lower(feature)
        label(p.get("longitude"), p.get("latitude"), p.get("name_alt") or p.get("name"), 7.5, "county")
    order = {"country": 0, "state": 1, "city": 2, "county": 3}
    labels.sort(key=lambda item: (item[3], order[item[4]]))

    return {"states": lines("ne_10m_admin_1_states_provinces_lines", 0.012),
            "counties": lines("ne_10m_admin_2_counties", 0.008),
            "rivers": lines("ne_50m_rivers_lake_centerlines", 0.01),
            "lakes": {"type": "FeatureCollection", "features": lakes},
            "labels": labels}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    result = build(Path(sys.argv[1]))
    OUTPUT.write_text(json.dumps(result, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(OUTPUT, OUTPUT.stat().st_size, {k: len(v["features"] if isinstance(v, dict) else v)
                                          for k, v in result.items()})
