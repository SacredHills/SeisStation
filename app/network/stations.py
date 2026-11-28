"""Station list from an FDSN station web service (EarthScope by default)."""
from __future__ import annotations

from dataclasses import dataclass

import requests

from app import USER_AGENT
from app.utilities.time_utils import iso
from app.utilities.unit_conversion import KM_PER_DEGREE, haversine_km

# vertical channels, most useful first: broadband, then short period
CHANNELS = ("HHZ", "BHZ", "EHZ", "SHZ")


class StationError(Exception):
    pass


@dataclass(frozen=True)
class RemoteStation:
    network: str
    code: str
    location: str
    channel: str
    latitude: float
    longitude: float
    sample_rate: float = 0.0
    distance_km: float = 0.0

    @property
    def key(self) -> str:
        return f"{self.network}.{self.code}"

    @property
    def nslc(self) -> str:
        return f"{self.network}.{self.code}.{self.location}.{self.channel}"


def parse_station_text(text: str, latitude: float, longitude: float,
                       available: set | None = None) -> list[RemoteStation]:
    """One vertical channel per station from the pipe separated "text" format.

    ``available`` limits the choice to these NET.STA.LOC.CHA stream names.
    """
    columns: dict[str, int] = {}
    best: dict[str, tuple] = {}
    for line in text.splitlines():
        if line.startswith("#"):
            columns = {name.strip().lower(): i for i, name in enumerate(line.lstrip("#").split("|"))}
            continue
        if not line.strip() or not columns:
            continue
        cells = [c.strip() for c in line.split("|")]
        try:
            def get(name):
                return cells[columns[name]]
            channel = get("channel")
            if channel not in CHANNELS:
                continue
            lat, lon = float(get("latitude")), float(get("longitude"))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            rate = float(cells[columns["samplerate"]] or 0) if "samplerate" in columns else 0.0
            location = get("location").replace("-", "")
            station = RemoteStation(get("network"), get("station"), location, channel, lat, lon, rate,
                                    haversine_km(latitude, longitude, lat, lon))
        except (KeyError, IndexError, ValueError):
            continue
        if available is not None and station.nslc not in available:
            continue
        rank = (CHANNELS.index(channel), {"00": 0, "": 1}.get(location, 2), location)
        if station.key not in best or rank < best[station.key][0]:
            best[station.key] = (rank, station)
    if text.strip() and not columns:
        raise StationError("the station service did not return a station table")
    return sorted((s for _, s in best.values()), key=lambda s: s.distance_km)


def choose(stations: list[RemoteStation], count: int, radius_km: float) -> list[RemoteStation]:
    """Nearby stations that are spread out: locating a source needs different directions."""
    spacing = radius_km / (count ** 0.5) * 0.7
    picked: list[RemoteStation] = []
    while spacing >= 0 and len(picked) < count:
        for s in stations:
            if len(picked) >= count:
                break
            if s not in picked and all(haversine_km(s.latitude, s.longitude, o.latitude, o.longitude) >= spacing
                                       for o in picked):
                picked.append(s)
        if spacing == 0:
            break
        spacing = spacing / 2 if spacing > 2 else 0
    return sorted(picked, key=lambda s: s.distance_km)


def live_streams(host: str, port: int, timeout: float = 60.0) -> set:
    """Names of every stream the SeedLink server carries (the station service lists many more)."""
    from obspy.clients.seedlink.basic_client import Client
    listing = Client(host, port=int(port), timeout=timeout).get_info(level="channel", cache=False)
    return {".".join(item) for item in listing}


def fetch_stations(url: str, latitude: float, longitude: float, radius_km: float, now: float,
                   available: set | None = None, timeout: float = 30.0) -> list[RemoteStation]:
    params = {"latitude": f"{latitude:.4f}", "longitude": f"{longitude:.4f}",
              "maxradius": f"{radius_km / KM_PER_DEGREE:.3f}", "level": "channel", "format": "text",
              "channel": ",".join(CHANNELS), "endafter": iso(now)[:19], "includerestricted": "false",
              "nodata": "204"}
    try:
        response = requests.get(url, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT})
    except requests.RequestException as exc:
        raise StationError(f"cannot reach the station service: {exc}") from exc
    if response.status_code == 204:
        return []
    if response.status_code != 200:
        raise StationError(f"station service answered HTTP {response.status_code}")
    return parse_station_text(response.text, latitude, longitude, available)
