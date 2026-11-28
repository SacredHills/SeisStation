import pytest

from app.app_config import SCHEMA, Settings, defaults
from app.database.database import Database
from app.database.repositories import Repositories
from app.models.calibration_profile import CalibrationProfile
from app.models.seismic_event import SeismicEvent
from app.models.usgs_event import UsgsEvent
from app.processing.event_matcher import Match
from conftest import T0


def test_schema_is_versioned_and_reopen_is_idempotent(tmp_path):
    db = Database(tmp_path / "a.db")
    assert db.schema_version == 1
    db.close()
    assert Database(tmp_path / "a.db").schema_version == 1


def test_backup_and_recovery_from_corruption(tmp_path):
    path = tmp_path / "a.db"
    db = Database(path, backups_to_keep=2)
    Repositories(db).preferences.set("k", 42)
    for _ in range(4):
        db.backup()
    assert len(list(db.backup_dir.glob("*.db"))) == 2
    db.close()
    path.write_bytes(b"this is not sqlite" * 500)
    restored = Database(path)
    assert restored.recovered_from.endswith(".db")
    assert Repositories(restored).preferences.get("k") == 42
    assert list(tmp_path.glob("a.db.corrupt-*"))
    restored.close()


def test_events_search_and_associations(repos):
    event = SeismicEvent(None, "AM.R0000.00.EHZ", T0, T0 + 20, 500, 7.5, ["AM.R0000.00.EHZ"])
    repos.events.save(event)
    repos.usgs.upsert([UsgsEvent("us1", T0 - 30, 1, 2, None, 4.0, place="Offshore Somewhere")])
    repos.associations.replace(event.id, [Match("us1", "Possible match", 0.5, 100, T0, None, "x")])
    assert repos.events.get(event.id) == event
    assert repos.events.search(min_ratio=8) == []
    assert repos.events.search(text="Somewhere")[0].id == event.id
    assert repos.events.search(channel="EHN") == []
    repos.events.delete(event.id)
    assert repos.associations.for_event(event.id) == []
    with pytest.raises(ValueError):
        repos.events.update_fields(1, bogus=1)


def test_usgs_updates_keep_newest_revision(repos):
    base = dict(id="a", time=T0, latitude=0, longitude=179, depth_km=10, magnitude=5.0)
    new, updated = repos.usgs.upsert([UsgsEvent(**base, updated=100)])
    assert len(new) == 1 and updated == 0
    repos.usgs.upsert([UsgsEvent(**{**base, "magnitude": 4.0}, updated=50)])
    assert repos.usgs.get("a").magnitude == 5.0
    new, updated = repos.usgs.upsert([UsgsEvent(**{**base, "magnitude": 5.4}, updated=200)])
    assert not new and updated == 1 and repos.usgs.get("a").magnitude == 5.4
    assert repos.usgs.search(bbox=(-10, 10, 170, -170))           # across the antimeridian
    assert not repos.usgs.search(bbox=(-10, 10, -170, 170))
    assert not repos.usgs.search(min_depth=20)


def test_settings_persist_validate_and_profiles(repos, tmp_path):
    settings = Settings(repos.preferences)
    seen = []
    settings.subscribe(lambda s, k: seen.append((s, k)))
    settings.set("connection", udp_port=70000, udp_host="127.0.0.1")
    assert settings.get("connection", "udp_port") == 65535
    assert seen and Settings(repos.preferences).get("connection", "udp_host") == "127.0.0.1"
    with pytest.raises(ValueError):
        settings.set("connection", mode="carrier-pigeon")
    path = tmp_path / "profile.json"
    settings.export_profile(path)
    settings.restore_defaults("connection")
    assert settings.get("connection", "udp_port") == 8888
    settings.import_profile(path)
    assert settings.get("connection", "udp_port") == 65535
    path.write_text(path.read_text().replace('"udp"', '"bad"'))
    before = settings.section("connection")
    with pytest.raises(ValueError):
        settings.import_profile(path)
    assert settings.section("connection") == before


def test_every_default_is_valid():
    from app.app_config import coerce
    values = defaults()
    for section, (_, fields) in SCHEMA.items():
        for field in fields:
            assert coerce(field, values[section][field.key]) == values[section][field.key], field.key


def test_calibration_profiles_and_alert_history(repos):
    repos.calibrations.save_profile(CalibrationProfile(name="mine"))
    assert repos.calibrations.load_profile("mine").name == "mine" and "mine" in repos.calibrations.names()
    repos.calibrations.delete("mine")
    assert repos.calibrations.load_profile("mine") is None
    repos.alerts.add(T0, "usgs", "t", "m", "us1", "desktop")
    assert repos.alerts.exists("usgs", "us1")
    repos.alerts.acknowledge_all(T0 + 1)
    assert repos.alerts.history()[0]["acknowledged"] == T0 + 1
