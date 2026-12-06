"""Station list from an FDSN station web service (EarthScope by default)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import requests

from app import USER_AGENT
from app.network.associator import distances_km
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


def spread_out(stations: list[RemoteStation], min_km: float, keep_all_km: float = 0.0) -> list[RemoteStation]:
    """Every station within ``keep_all_km`` of home is kept. Further out a station is kept only if it is at
    least ``min_km`` from every station kept before it, nearest first: a crowded area gives one station per
    neighbourhood instead of dozens that see the same ground. A ``min_km`` of 0 keeps everything."""
    ordered = sorted(stations, key=lambda s: s.distance_km)
    if min_km <= 0 or not ordered:
        return ordered
    lats = np.array([s.latitude for s in ordered])
    lons = np.array([s.longitude for s in ordered])
    nearest = np.full(len(ordered), np.inf)           # from each station to the closest one kept
    kept: list[RemoteStation] = []
    for i, s in enumerate(ordered):
        if s.distance_km <= keep_all_km or nearest[i] >= min_km:
            kept.append(s)
            nearest = np.minimum(nearest, distances_km(lats[i:i + 1], lons[i:i + 1], lats, lons)[0])
    return kept


def choose(stations: list[RemoteStation], count: int, radius_km: float) -> list[RemoteStation]:
    """Nearby stations that are spread out: locating a source needs different directions.

    A ``count`` of 0, or one covering every station found, takes them all.
    """
    if count <= 0 or count >= len(stations):
        return sorted(stations, key=lambda s: s.distance_km)
    spacing = radius_km / (count ** 0.5) * 0.7
    lats = np.array([s.latitude for s in stations])
    lons = np.array([s.longitude for s in stations])
    nearest = np.full(len(stations), np.inf)          # distance from each station to the closest chosen one
    taken = np.zeros(len(stations), dtype=bool)
    picked: list[RemoteStation] = []
    while len(picked) < count:
        for i, s in enumerate(stations):
            if len(picked) >= count:
                break
            if not taken[i] and nearest[i] >= spacing:
                picked.append(s)
                taken[i] = True
                nearest = np.minimum(nearest, distances_km(lats[i:i + 1], lons[i:i + 1], lats, lons)[0])
        if spacing == 0:
            break
        spacing = spacing / 2 if spacing > 2 else 0
    return sorted(picked, key=lambda s: s.distance_km)


STALE_SECONDS = 900.0       # a stream whose last sample is older than this is not streaming now


def parse_live(text: str, now: float, stale: float = STALE_SECONDS) -> set:
    """Names (NET.STA.LOC.CHA) of streams with recent data, from lines such as
    ``FDSN:CI_PASC_00_H_H_Z/MSEED <first sample time> <last sample time>``."""
    from datetime import datetime, timezone
    live = set()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 3 or not parts[0].startswith("FDSN:"):
            continue
        ident = parts[0][5:].split("/")[0].split("_")
        if len(ident) != 6:
            continue
        try:
            last = datetime.fromisoformat(parts[-1].replace("Z", "+00:00"))
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if now - last.timestamp() > stale:
            continue
        live.add(f"{ident[0]}.{ident[1]}.{ident[2]}.{ident[3]}{ident[4]}{ident[5]}")
    return live


def live_streams(host: str, port: int, timeout: float = 60.0) -> set:
    """Names of the streams the SeedLink server carries and that have sent data in the last 15 minutes.

    The server remembers streams that went quiet long ago, so its plain list would include offline
    stations. If its web listing of last-sample times cannot be read, the plain list is used instead.
    """
    import time
    try:
        response = requests.get(f"https://{host}/streams", params={"match": "_[HBES]_H_Z/"}, timeout=timeout,
                                headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        live = parse_live(response.text, time.time())
        if live:
            return live
    except (requests.RequestException, ValueError):
        pass
    from obspy.clients.seedlink.basic_client import Client
    listing = Client(host, port=int(port), timeout=timeout).get_info(level="channel", cache=False)
    return {".".join(item) for item in listing}


def fetch_stations(url: str, latitude: float, longitude: float, radius_km: float, now: float,
                   available: set | None = None, timeout: float = 120.0) -> list[RemoteStation]:
    params = {"latitude": f"{latitude:.4f}", "longitude": f"{longitude:.4f}",
              "maxradius": f"{min(180.0, radius_km / KM_PER_DEGREE):.3f}", "level": "channel", "format": "text",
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
