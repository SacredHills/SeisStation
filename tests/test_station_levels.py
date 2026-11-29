import json

from app.app_config import Settings


def test_profile_from_an_earlier_version_still_imports(tmp_path):
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"application": "SeisStation", "version": 1, "settings": {"spectrogram": {
        "station_db_min": -5.0, "station_sensitivity_db": 12.0, "sensitivity_db": 7.0}}}))
    settings = Settings()
    settings.import_profile(path)
    assert settings.get("spectrogram", "sensitivity_db") == 7.0
