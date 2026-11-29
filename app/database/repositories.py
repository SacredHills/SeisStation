"""Repository classes. Waveform samples are never stored in SQLite."""
from __future__ import annotations

import json
from dataclasses import asdict

from app.database.database import Database
from app.database.models import event_from_row, recording_from_row, usgs_from_row
from app.models.calibration_profile import CalibrationProfile
from app.models.recording import Recording
from app.models.seismic_event import SeismicEvent
from app.models.usgs_event import UsgsEvent


class Repository:
    def __init__(self, db: Database):
        self.db = db


class PreferenceRepository(Repository):
    def get(self, key: str, default=None):
        rows = self.db.query("SELECT value FROM preferences WHERE key=?", (key,))
        return json.loads(rows[0][0]) if rows else default

    def set(self, key: str, value) -> None:
        self.db.execute("INSERT INTO preferences(key,value) VALUES(?,?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))


class ProfileRepository(Repository):
    """Named JSON documents (station, connection and calibration profiles)."""

    def __init__(self, db: Database, table: str):
        super().__init__(db)
        if table not in ("station_profiles", "connection_profiles", "calibration_profiles"):
            raise ValueError(table)
        self.table = table

    def save(self, name: str, data: dict) -> None:
        self.db.execute(f"INSERT INTO {self.table}(name,data) VALUES(?,?) "
                        "ON CONFLICT(name) DO UPDATE SET data=excluded.data", (name, json.dumps(data)))

    def get(self, name: str) -> dict | None:
        rows = self.db.query(f"SELECT data FROM {self.table} WHERE name=?", (name,))
        return json.loads(rows[0][0]) if rows else None

    def names(self) -> list[str]:
        return [r[0] for r in self.db.query(f"SELECT name FROM {self.table} ORDER BY name")]

    def delete(self, name: str) -> None:
        self.db.execute(f"DELETE FROM {self.table} WHERE name=?", (name,))


class CalibrationRepository(ProfileRepository):
    def __init__(self, db: Database):
        super().__init__(db, "calibration_profiles")

    def save_profile(self, profile: CalibrationProfile) -> None:
        self.save(profile.name, profile.to_dict())

    def load_profile(self, name: str) -> CalibrationProfile | None:
        data = self.get(name)
        return CalibrationProfile.from_dict(data) if data else None


class ChannelRepository(Repository):
    def seen(self, nslc: str, sample_rate: float, first: float, last: float) -> None:
        self.db.execute(
            "INSERT INTO channels(nslc,sample_rate,first_seen,last_seen) VALUES(?,?,?,?) "
            "ON CONFLICT(nslc) DO UPDATE SET sample_rate=excluded.sample_rate, "
            "last_seen=MAX(last_seen, excluded.last_seen)", (nslc, sample_rate, first, last))

    def all(self):
        return [dict(r) for r in self.db.query("SELECT * FROM channels ORDER BY nslc")]


class EventRepository(Repository):
    COLUMNS = ("nslc", "start", "end", "peak_amplitude", "peak_ratio", "channels", "clipped",
               "data_gap", "simulated", "recording_path", "recording_status", "review_status", "notes")

    def save(self, event: SeismicEvent) -> int:
        data = asdict(event)
        data["channels"] = json.dumps(event.channels)
        values = [data[c] for c in self.COLUMNS]
        if event.id is None:
            marks = ",".join("?" * len(values))
            cur = self.db.execute(f"INSERT INTO events({','.join(self.COLUMNS)}) VALUES({marks})", values)
            event.id = cur.lastrowid
        else:
            sets = ",".join(f"{c}=?" for c in self.COLUMNS)
            self.db.execute(f"UPDATE events SET {sets} WHERE id=?", values + [event.id])
        return event.id

    def update_fields(self, event_id: int, **changes) -> None:
        unknown = set(changes) - set(self.COLUMNS)
        if unknown:
            raise ValueError(f"unknown columns {unknown}")
        sets = ",".join(f"{c}=?" for c in changes)
        self.db.execute(f"UPDATE events SET {sets} WHERE id=?", [*changes.values(), event_id])

    def get(self, event_id: int) -> SeismicEvent | None:
        rows = self.db.query("SELECT * FROM events WHERE id=?", (event_id,))
        return event_from_row(rows[0]) if rows else None

    def search(self, start=None, end=None, channel: str = "", min_ratio: float | None = None,
               text: str = "", limit: int = 1000) -> list[SeismicEvent]:
        clauses, params = [], []
        if start is not None:
            clauses.append("start>=?"); params.append(start)
        if end is not None:
            clauses.append("start<=?"); params.append(end)
        if channel:
            clauses.append("nslc LIKE ?"); params.append(f"%{channel}%")
        if min_ratio is not None:
            clauses.append("peak_ratio>=?"); params.append(min_ratio)
        if text:
            clauses.append("(notes LIKE ? OR nslc LIKE ? OR review_status LIKE ? OR id IN "
                           "(SELECT a.event_id FROM associations a JOIN usgs_events u ON u.id=a.usgs_id "
                           "WHERE u.place LIKE ?))")
            params += [f"%{text}%"] * 4
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self.db.query(f"SELECT * FROM events {where} ORDER BY start DESC LIMIT ?", (*params, limit))
        return [event_from_row(r) for r in rows]

    def delete(self, event_id: int) -> None:
        self.db.execute("DELETE FROM events WHERE id=?", (event_id,))


class UsgsRepository(Repository):
    COLUMNS = ("id", "time", "latitude", "longitude", "depth_km", "magnitude", "magnitude_type", "place",
               "url", "detail_url", "updated", "status", "tsunami", "has_shakemap", "event_type")

    def upsert(self, events: list[UsgsEvent]) -> tuple[list[UsgsEvent], int]:
        """Insert or update by USGS id. Older revisions never overwrite newer ones.

        Returns (newly seen events, number of updated events).
        """
        new, updated = [], 0
        sets = ",".join(f"{c}=excluded.{c}" for c in self.COLUMNS[1:])
        sql = (f"INSERT INTO usgs_events({','.join(self.COLUMNS)}) VALUES({','.join('?' * len(self.COLUMNS))}) "
               f"ON CONFLICT(id) DO UPDATE SET {sets} WHERE excluded.updated >= usgs_events.updated")
        with self.db.transaction() as conn:
            for event in events:
                old = conn.execute("SELECT updated FROM usgs_events WHERE id=?", (event.id,)).fetchone()
                data = asdict(event)
                conn.execute(sql, [data[c] for c in self.COLUMNS])
                if old is None:
                    new.append(event)
                elif event.updated > old[0]:
                    updated += 1
        return new, updated

    def delete(self, ids: list[str]) -> None:
        with self.db.transaction() as conn:
            conn.executemany("DELETE FROM usgs_events WHERE id=?", [(i,) for i in ids])

    def get(self, event_id: str) -> UsgsEvent | None:
        rows = self.db.query("SELECT * FROM usgs_events WHERE id=?", (event_id,))
        return usgs_from_row(rows[0]) if rows else None

    def search(self, start=None, end=None, min_magnitude=None, max_magnitude=None, min_depth=None,
               max_depth=None, bbox=None, limit: int = 5000) -> list[UsgsEvent]:
        """bbox = (min_lat, max_lat, min_lon, max_lon); min_lon > max_lon crosses the antimeridian."""
        clauses, params = [], []
        for column, op, value in (("time", ">=", start), ("time", "<=", end),
                                  ("magnitude", ">=", min_magnitude), ("magnitude", "<=", max_magnitude),
                                  ("depth_km", ">=", min_depth), ("depth_km", "<=", max_depth)):
            if value is not None:
                clauses.append(f"{column}{op}?"); params.append(value)
        if bbox:
            min_lat, max_lat, min_lon, max_lon = bbox
            clauses.append("latitude BETWEEN ? AND ?"); params += [min_lat, max_lat]
            joiner = "AND" if min_lon <= max_lon else "OR"
            clauses.append(f"(longitude>=? {joiner} longitude<=?)"); params += [min_lon, max_lon]
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self.db.query(f"SELECT * FROM usgs_events {where} ORDER BY time DESC LIMIT ?", (*params, limit))
        return [usgs_from_row(r) for r in rows]


class AssociationRepository(Repository):
    def replace(self, event_id: int, matches) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM associations WHERE event_id=?", (event_id,))
            conn.executemany(
                "INSERT INTO associations VALUES(?,?,?,?,?,?,?)",
                [(event_id, m.usgs_id, m.category, m.score, m.distance_km, m.predicted_p, m.explanation)
                 for m in matches])

    def all(self) -> list[dict]:
        return [dict(r) for r in self.db.query("SELECT * FROM associations")]

    def remove(self, pairs) -> None:
        """Delete the given (event_id, usgs_id) associations."""
        with self.db.transaction() as conn:
            conn.executemany("DELETE FROM associations WHERE event_id=? AND usgs_id=?", list(pairs))

    def for_event(self, event_id: int) -> list[dict]:
        return [dict(r) for r in self.db.query(
            "SELECT * FROM associations WHERE event_id=? ORDER BY score DESC", (event_id,))]


class RecordingRepository(Repository):
    def save(self, rec: Recording) -> int:
        values = (rec.kind, rec.path, rec.start, rec.end, json.dumps(rec.channels), rec.status,
                  rec.event_id, int(rec.simulated))
        columns = "kind,path,start,end,channels,status,event_id,simulated"
        if rec.id is None:
            sets = ",".join(f"{c}=excluded.{c}" for c in columns.split(","))
            self.db.execute(f"INSERT INTO recordings({columns}) VALUES(?,?,?,?,?,?,?,?) "
                            f"ON CONFLICT(path) DO UPDATE SET {sets}", values)
            rec.id = self.db.query("SELECT id FROM recordings WHERE path=?", (rec.path,))[0][0]
        else:
            sets = ",".join(f"{c}=?" for c in columns.split(","))
            self.db.execute(f"UPDATE recordings SET {sets} WHERE id=?", (*values, rec.id))
        return rec.id

    def all(self, status: str | None = None, kind: str | None = None) -> list[Recording]:
        clauses, params = [], []
        if status:
            clauses.append("status=?"); params.append(status)
        if kind:
            clauses.append("kind=?"); params.append(kind)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self.db.query(f"SELECT * FROM recordings {where} ORDER BY start DESC", params)
        return [recording_from_row(r) for r in rows]

    def delete(self, recording_id: int) -> None:
        self.db.execute("DELETE FROM recordings WHERE id=?", (recording_id,))


class AlertRepository(Repository):
    def add(self, time_: float, kind: str, title: str, message: str, reference: str, delivered: str) -> int:
        return self.db.execute(
            "INSERT INTO alerts(time,kind,title,message,reference,delivered) VALUES(?,?,?,?,?,?)",
            (time_, kind, title, message, reference, delivered)).lastrowid

    def exists(self, kind: str, reference: str) -> bool:
        return bool(self.db.query("SELECT 1 FROM alerts WHERE kind=? AND reference=? LIMIT 1", (kind, reference)))

    def history(self, limit: int = 500) -> list[dict]:
        return [dict(r) for r in self.db.query("SELECT * FROM alerts ORDER BY time DESC LIMIT ?", (limit,))]

    def acknowledge_all(self, when: float) -> None:
        self.db.execute("UPDATE alerts SET acknowledged=? WHERE acknowledged IS NULL", (when,))


class Repositories:
    def __init__(self, db: Database):
        self.db = db
        self.preferences = PreferenceRepository(db)
        self.stations = ProfileRepository(db, "station_profiles")
        self.connections = ProfileRepository(db, "connection_profiles")
        self.calibrations = CalibrationRepository(db)
        self.channels = ChannelRepository(db)
        self.events = EventRepository(db)
        self.usgs = UsgsRepository(db)
        self.associations = AssociationRepository(db)
        self.recordings = RecordingRepository(db)
        self.alerts = AlertRepository(db)
