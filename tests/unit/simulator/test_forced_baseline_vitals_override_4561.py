"""Issue #4561: the test-only ``patient_overrides["baseline_vitals"]`` knob of a forced scenario sets the
patient's baseline vital signs right after activation (the baseline vitals have a stream of their own, so a
path that reads one is reached by setting it) and rejects a key that is not a baseline vital sign."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.simulator.engine import _apply_baseline_vitals_override
from clinosim.types.patient import BaselineVitals

pytestmark = pytest.mark.unit


def with_baseline_vitals() -> SimpleNamespace:
    return SimpleNamespace(baseline_vitals=BaselineVitals())


def test_the_override_sets_the_named_vitals_only() -> None:
    patient = with_baseline_vitals()
    _apply_baseline_vitals_override(patient, {"spo2": 95.5, "heart_rate": 110})
    assert patient.baseline_vitals.spo2 == 95.5
    assert patient.baseline_vitals.heart_rate == 110
    assert patient.baseline_vitals.systolic_bp == BaselineVitals().systolic_bp


def test_no_override_changes_nothing() -> None:
    patient = with_baseline_vitals()
    _apply_baseline_vitals_override(patient, None)
    _apply_baseline_vitals_override(patient, {})
    assert patient.baseline_vitals == BaselineVitals()


@pytest.mark.parametrize("key", ["oxygen", "reference_age_months"])
def test_a_key_that_is_not_a_baseline_vital_sign_raises(key: str) -> None:
    with pytest.raises(ValueError, match=key):
        _apply_baseline_vitals_override(with_baseline_vitals(), {key: 1})
