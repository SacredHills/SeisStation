import numpy as np
import pytest

from app.app_config import defaults
from app.models.calibration_profile import CalibrationProfile
from app.processing.calibration import MODELS, sensitivity_for, to_physical


def test_counts_to_velocity():
    assert to_physical(np.array([3.9965e8]), 3.9965e8)[0] == pytest.approx(1.0)
    assert to_physical(np.array([1100]), 100, factor=2, offset=100)[0] == 20.0
    with pytest.raises(ValueError):
        to_physical(np.array([1]), 0)


def test_model_sensitivities_by_channel_quantity():
    station = defaults()["station"]
    station["model"] = "RS4D V6+"
    assert sensitivity_for("EHZ", station) == pytest.approx(3.9965e8)
    assert sensitivity_for("ENN", station) == pytest.approx(3.845e5)
    assert sensitivity_for("HDF", station) is None and sensitivity_for("XXX", station) is None
    station.update(model="Custom", velocity_sensitivity=123.0)
    assert sensitivity_for("EHZ", station) == 123.0
    assert all(len(v) == 3 for v in MODELS.values())


def test_profile_roundtrip_ignores_unknown_keys():
    profile = CalibrationProfile(name="x", stylus_gain=3)
    assert CalibrationProfile.from_dict({**profile.to_dict(), "junk": 1}) == profile
