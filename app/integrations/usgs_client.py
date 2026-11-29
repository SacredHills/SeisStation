"""USGS feed and FDSN event API access. Nothing is invented: missing values stay missing."""
from __future__ import annotations

import http.client
import json
import logging
import math
import urllib.error
import urllib.parse
import urllib.request

from app import USER_AGENT
from app.integrations.usgs_feed import feed_url
from app.models.usgs_event import UsgsEvent
from app.utilities.time_utils import iso

log = logging.getLogger(__name__)
QUERY_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
MAX_BYTES = 40 * 1024 * 1024


class UsgsError(Exception):
    pass


def _number(value) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def parse_feature(feature: dict) -> UsgsEvent:
    try:
        props = feature["properties"]
        longitude, latitude, *rest = feature["geometry"]["coordinates"]
        latitude, longitude = _number(latitude), _number(longitude)
        when = _number(props["time"])
        if latitude is None or longitude is None or when is None or not feature["id"]:
            raise ValueError("missing id, time or position")
        if not (-90 <= latitude <= 90 and -360 <= longitude <= 360):
            raise ValueError("coordinates out of range")
        types = str(props.get("types") or "")
        products = props.get("products") or {}
        return UsgsEvent(
            id=str(feature["id"]), time=when / 1000.0, latitude=latitude, longitude=longitude,
            depth_km=_number(rest[0]) if rest else None, magnitude=_number(props.get("mag")),
            magnitude_type=str(props.get("magType") or ""), place=str(props.get("place") or ""),
            url=str(props.get("url") or ""), detail_url=str(props.get("detail") or ""),
            updated=(_number(props.get("updated")) or 0.0) / 1000.0, status=str(props.get("status") or ""),
            tsunami=bool(props.get("tsunami")), has_shakemap=",shakemap," in types or "shakemap" in products,
            event_type=str(props.get("type") or "earthquake"))
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise UsgsError(f"invalid event record: {exc}") from exc


def parse_collection(document: dict) -> tuple[list[UsgsEvent], list[str], int]:
    """Returns (events, ids marked deleted, number of invalid records)."""
    if not isinstance(document, dict) or document.get("type") not in ("FeatureCollection", "Feature"):
        raise UsgsError("response is not GeoJSON")
    features = [document] if document["type"] == "Feature" else document.get("features")
    if not isinstance(features, list):
        raise UsgsError("response has no feature list")
    events: dict[str, UsgsEvent] = {}
    deleted, invalid = [], 0
    for feature in features:
        try:
            event = parse_feature(feature)
        except UsgsError as exc:
            invalid += 1
            log.warning("Skipping USGS record: %s", exc)
            continue
        if event.status.lower() == "deleted":
            deleted.append(event.id)
        elif event.id not in events or event.updated >= events[event.id].updated:
            events[event.id] = event
    return list(events.values()), deleted, invalid


class UsgsClient:
    def __init__(self, timeout: float = 15.0, opener=None):
        self.timeout = timeout
        self._open = opener or urllib.request.urlopen

    def get_json(self, url: str) -> dict:
        if urllib.parse.urlparse(url).scheme != "https":
            raise UsgsError("only https requests are allowed")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with self._open(request, timeout=self.timeout) as response:
                if getattr(response, "status", 200) == 204:
                    return {"type": "FeatureCollection", "features": []}
                body = response.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise UsgsError(f"USGS returned HTTP {exc.code}") from exc
        except TimeoutError as exc:
            raise UsgsError("USGS request timed out") from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            raise UsgsError(f"cannot reach USGS: {getattr(exc, 'reason', exc)}") from exc
        if len(body) > MAX_BYTES:
            raise UsgsError("response too large; narrow the query")
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise UsgsError("response is not valid JSON") from exc

    def fetch_feed(self, name: str):
        return parse_collection(self.get_json(feed_url(name)))

    @staticmethod
    def build_query(**filters) -> str:
        """Filters: start, end (epoch), min_magnitude, max_magnitude, min_depth, max_depth,
        latitude, longitude, max_radius_km, bbox (min_lat, max_lat, min_lon, max_lon), limit."""
        params: dict[str, object] = {"format": "geojson", "orderby": "time"}
        if filters.get("start") is not None:
            params["starttime"] = iso(filters["start"], millis=False)
        if filters.get("end") is not None:
            params["endtime"] = iso(filters["end"], millis=False)
        for key, name in (("min_magnitude", "minmagnitude"), ("max_magnitude", "maxmagnitude"),
                          ("min_depth", "mindepth"), ("max_depth", "maxdepth")):
            if filters.get(key) is not None:
                params[name] = filters[key]
        if filters.get("max_radius_km") is not None:
            if filters.get("latitude") is None or filters.get("longitude") is None:
                raise UsgsError("a distance filter needs station coordinates")
            params.update(latitude=filters["latitude"], longitude=filters["longitude"],
                          maxradiuskm=min(filters["max_radius_km"], 20001.6))
        elif filters.get("bbox"):
            min_lat, max_lat, min_lon, max_lon = filters["bbox"]
            if min_lon > max_lon:
                max_lon += 360  # the API accepts longitudes to 360 across the antimeridian
            params.update(minlatitude=min_lat, maxlatitude=max_lat, minlongitude=min_lon, maxlongitude=max_lon)
        params["limit"] = min(int(filters.get("limit") or 2000), 20000)
        return f"{QUERY_URL}?{urllib.parse.urlencode(params)}"

    def query(self, **filters):
        return parse_collection(self.get_json(self.build_query(**filters)))
