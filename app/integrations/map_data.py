"""GeoJSON for the maps."""
from __future__ import annotations

import math
import time

from app.integrations import places
from app.utilities.time_utils import display
from app.utilities.unit_conversion import EARTH_RADIUS_KM, haversine_km

DEPTH_COLORS = ((35.0, "#ef4444", "0–35 km"), (70.0, "#f59e0b", "35–70 km"), (150.0, "#eab308", "70–150 km"),
                (300.0, "#22c55e", "150–300 km"), (float("inf"), "#3b82f6", "> 300 km"))
UNKNOWN_DEPTH = "#9ca3af"


def depth_color(depth: float | None) -> str:
    if depth is None:
        return UNKNOWN_DEPTH
    return next(color for limit, color, _ in DEPTH_COLORS if depth < limit)


def marker_radius(magnitude: float | None) -> float:
    return 4.0 if magnitude is None else max(3.0, min(26.0, 2.0 + 1.9 * max(magnitude, 0) ** 1.3))


def summary(event, station=None) -> str:
    mag = "M ?" if event.magnitude is None else f"M {event.magnitude:.1f} {event.magnitude_type}".strip()
    depth = "depth unknown" if event.depth_km is None else f"{event.depth_km:.0f} km deep"
    text = f"{mag} · {event.place or 'unnamed location'}\n{display(event.time)} · {depth}"
    if station and station.has_coordinates:
        d = haversine_km(station.latitude, station.longitude, event.latitude, event.longitude)
        text += f"\n{d:,.0f} km from station"
    return text


def events_geojson(events, station=None, newest: str = "") -> dict:
    features = []
    for event in sorted(events, key=lambda e: e.magnitude or 0, reverse=True):
        features.append({"type": "Feature",
                         "geometry": {"type": "Point", "coordinates": [event.longitude, event.latitude]},
                         "properties": {"id": event.id, "time": event.time, "color": depth_color(event.depth_km),
                                        "radius": marker_radius(event.magnitude),
                                        "summary": summary(event, station), "newest": event.id == newest}})
    return {"type": "FeatureCollection", "features": features}


def radius_circle(latitude: float, longitude: float, radius_km: float, points: int = 120) -> dict:
    """Geodesic circle; longitudes stay continuous around the centre."""
    d = radius_km / EARTH_RADIUS_KM
    lat1 = math.radians(latitude)
    ring = []
    for i in range(points + 1):
        b = 2 * math.pi * i / points
        lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(b))
        dlon = math.atan2(math.sin(b) * math.sin(d) * math.cos(lat1),
                          math.cos(d) - math.sin(lat1) * math.sin(lat2))
        ring.append([longitude + math.degrees(dlon), math.degrees(lat2)])
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": ring}}]}


STATION_COLORS = {"triggered": "#facc15", "live": "#34d399", "silent": "#6b7280"}
WAVE_COLORS = {"P": "#38bdf8", "S": "#fb923c"}


def station_geojson(states: list) -> dict:
    """``states`` is a list of (station, state, delay seconds) from the station monitor."""
    features = []
    for station, state, delay in states:
        text = f"{station.key} · {station.channel} · {station.distance_km:,.0f} km away\n"
        text += places.label(round(station.latitude, 3), round(station.longitude, 3)) + "\n"
        text += "no data yet" if delay is None else f"data {delay:,.0f} s behind real time"
        if state == "triggered":
            text += "\nsudden signal detected"
        features.append({"type": "Feature",
                         "geometry": {"type": "Point", "coordinates": [station.longitude, station.latitude]},
                         "properties": {"id": f"station:{station.key}", "color": STATION_COLORS[state],
                                        "state": state, "summary": text}})
    return {"type": "FeatureCollection", "features": features}


def wave_geojson(sources: list, now: float, radius_of) -> dict:
    """Wave fronts of recent sources.

    ``sources`` are (latitude, longitude, origin time, "estimate" or "usgs");
    ``radius_of(elapsed, phase)`` gives km, or None once out of range.
    """
    features = []
    for latitude, longitude, origin, kind in sources:
        drawn = False
        for phase, color in WAVE_COLORS.items():
            radius = radius_of(now - origin, phase)
            if radius is None or radius <= 0:
                continue
            ring = radius_circle(latitude, longitude, radius)["features"][0]
            ring["properties"] = {"phase": phase, "source": kind, "color": color, "radius_km": radius}
            features.append(ring)
            drawn = True
        if drawn or 0 <= now - origin < 60:
            features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
                             "properties": {"source": kind,
                                            "color": "#f43f5e" if kind == "estimate" else "#ffffff"}})
    return {"type": "FeatureCollection", "features": features}


def radius_bounds(latitude: float, longitude: float, radius_km: float) -> tuple:
    dlat = math.degrees(radius_km / EARTH_RADIUS_KM)
    dlon = min(180.0, dlat / max(0.05, math.cos(math.radians(latitude))))
    return (longitude - dlon, max(-85.0, latitude - dlat), longitude + dlon, min(85.0, latitude + dlat))


def fit_bounds(points: list[tuple[float, float]]) -> tuple | None:
    """(west, south, east, north) of (lon, lat) points, choosing the short way round the globe."""
    if not points:
        return None
    lons = sorted(p[0] % 360 for p in points)
    # the largest empty arc of longitude is left outside the box
    gaps = [((lons[(i + 1) % len(lons)] - lons[i]) % 360, i) for i in range(len(lons))]
    width_gap, i = max(gaps)
    west = lons[(i + 1) % len(lons)] if len(lons) > 1 else lons[0]
    width = 360 - width_gap if len(lons) > 1 else 0.0
    if west > 180:
        west -= 360
    south, north = min(p[1] for p in points), max(p[1] for p in points)
    pad = 1.0
    return (west - pad, max(-85.0, south - pad), west + width + pad, min(85.0, north + pad))


def visible_labels(labels: list, zoom: float, project, width: float, height: float, measure,
                   limit: int = 140) -> list:
    """Place names that fit on screen without overlapping.

    ``labels`` are [lon, lat, text, minimum zoom, kind], most important first.
    ``project(lon, lat)`` gives screen x, y and ``measure(text, kind)`` width, height.
    Returns (x, y, text, kind) with x, y at the anchor.
    """
    taken, out = [], []
    for lon, lat, text, minimum, kind in labels:
        if minimum > zoom:
            break                    # sorted by minimum zoom
        if (kind == "country" and zoom > 6) or (kind == "state" and zoom > 8.5):
            continue
        x, y = project(lon, lat)
        if not (0 <= x <= width and 0 <= y <= height):
            continue
        w, h = measure(text, kind)
        left = x + 5 if kind == "city" else x - w / 2
        box = (left - 3, y - h / 2 - 1, left + w + 3, y + h / 2 + 1)
        if any(box[0] < r and box[2] > a and box[1] < b and box[3] > t for a, t, r, b in taken):
            continue
        taken.append(box)
        out.append((x, y, text, kind))
        if len(out) >= limit:
            break
    return out


class AutoZoom:
    """Decides when the map may move by itself.

    The view is only changed when the target changes, and never while the user's
    own interaction is recent.
    """

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.suspend_seconds = 60.0
        self._until = 0.0
        self._applied = None

    def interacted(self) -> None:
        self._until = self.clock() + self.suspend_seconds
        self._applied = None

    def reset(self) -> None:
        self._until, self._applied = 0.0, None

    @property
    def suspended(self) -> bool:
        return self.clock() < self._until

    def next_view(self, mode: str, view: str, events, station, selected, radius_km: float):
        """Returns ("bounds", (w, s, e, n)) when the map should move, else None."""
        if mode == "off" or self.suspended:
            return None
        has = bool(station and station.has_coordinates)
        local = (radius_bounds(station.latitude, station.longitude, radius_km) if has else None)
        centre = station.longitude if has else 0.0
        world = (centre - 179.0, -60.0, centre + 179.0, 75.0)
        key, bounds = None, None
        if mode == "fit_all":
            points = [(e.longitude, e.latitude) for e in events]
            if view == "local" and has:
                points.append((station.longitude, station.latitude))
            bounds = fit_bounds(points)
            key = tuple(sorted(e.id for e in events))
        elif mode == "fit_selected" and selected:
            bounds = fit_bounds([(selected.longitude, selected.latitude)])
            bounds = (bounds[0] - 3, bounds[1] - 3, bounds[2] + 3, bounds[3] + 3)
            key = selected.id
        elif mode == "fit_radius" and local:
            bounds, key = local, (station.latitude, station.longitude, radius_km)
        elif mode == "follow_newest" and events:
            newest = max(events, key=lambda e: e.time)
            b = fit_bounds([(newest.longitude, newest.latitude)])
            bounds, key = (b[0] - 5, b[1] - 5, b[2] + 5, b[3] + 5), newest.id
        elif mode == "automatic":
            if view == "local" and local:
                bounds, key = local, ("local", station.latitude, station.longitude, radius_km)
            else:
                bounds, key = world, "world"
        if bounds is None or (mode, view, key) == self._applied:
            return None
        self._applied = (mode, view, key)
        return ("bounds", bounds)
