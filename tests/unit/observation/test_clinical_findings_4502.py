"""The clinical finding table of the vital signs (Issue #4502):
``observation/reference_data/clinical_findings.yaml`` read through
``observation.findings``."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from clinosim.modules.observation.findings import (
    ClinicalFinding,
    child_low_bound,
    clinical_finding,
    exit_threshold,
    finding_threshold,
    has_finding,
)
from clinosim.modules.observation.pediatric_ranges import pediatric_vital_range

pytestmark = pytest.mark.unit

# name: (vital, side, threshold, inclusive, child_edge, exit_margin) — the
# values each reader used before the move.
_TABLE = {
    "fever": ("temperature_celsius", "high", 38.0, True, "none", 0.3),
    "fever_unresolved": ("temperature_celsius", "high", 37.5, True, "none", None),
    "hypothermia": ("temperature_celsius", "low", 35.0, False, "none", None),
    "tachycardia": ("heart_rate", "high", 100, False, "normal", 5),
    "bradycardia": ("heart_rate", "low", 60, False, "normal", 5),
    "tachypnea": ("respiratory_rate", "high", 20, False, "normal", 2),
    "bradypnea": ("respiratory_rate", "low", 12, False, "normal", 2),
    "hypotension": ("systolic_bp", "low", 90, False, "critical_low", 5),
    "low_spo2": ("spo2", "low", 94, False, "none", 1),
    "spo2_desaturation": ("spo2", "low", 92, False, "none", 2),
    "hypoxemia": ("spo2", "low", 95, False, "none", None),
    "severe_hypoxemia": ("spo2", "low", 90, False, "none", None),
    "notable_pain": ("pain_score", "high", 3, False, "none", None),
}


@pytest.mark.parametrize("name", sorted(_TABLE))
def test_table_values(name: str) -> None:
    f = clinical_finding(name)
    assert (f.vital, f.side, f.threshold, f.inclusive, f.child_edge, f.exit_margin) == _TABLE[name]


def test_unknown_finding_is_an_error() -> None:
    with pytest.raises(KeyError, match="no_such_finding"):
        clinical_finding("no_such_finding")


@pytest.mark.parametrize(
    "name, cases",
    [
        ("fever", {37.9: False, 38.0: True}),
        ("fever_unresolved", {37.4: False, 37.5: True}),
        ("hypothermia", {34.9: True, 35.0: False}),
        ("tachycardia", {100: False, 101: True}),
        ("bradycardia", {59: True, 60: False}),
        ("low_spo2", {93: True, 94: False}),
        ("spo2_desaturation", {91: True, 92: False}),
        ("hypoxemia", {94: True, 95: False}),
        ("severe_hypoxemia", {89: True, 90: False}),
        ("notable_pain", {3: False, 4: True}),
    ],
)
def test_adult_inclusive_and_strict(name: str, cases: dict[float, bool]) -> None:
    for value, expected in cases.items():
        assert has_finding(name, value) is expected, (name, value)
        assert has_finding(name, value, age_months=None) is expected


def test_child_uses_the_age_band() -> None:
    band = pediatric_vital_range("heart_rate", 60)
    assert band is not None
    assert finding_threshold("tachycardia", age_months=60) == band.high
    assert not has_finding("tachycardia", band.high, age_months=60)
    assert has_finding("tachycardia", band.high + 1, age_months=60)
    assert finding_threshold("bradycardia", age_months=60) == band.low
    newborn = pediatric_vital_range("systolic_bp", 0)
    assert newborn is not None and newborn.critical_low is not None
    # hypotension of a child: at or below the band's critical_low
    assert finding_threshold("hypotension", age_months=0) == newborn.critical_low + 1
    assert has_finding("hypotension", newborn.critical_low, age_months=0)
    assert not has_finding("hypotension", newborn.critical_low + 1, age_months=0)
    # an adult age, or a finding without a child rule, keeps the adult threshold
    assert finding_threshold("tachycardia", age_months=40 * 12) == 100
    assert finding_threshold("fever", age_months=12) == 38.0


def test_child_low_bound() -> None:
    band = pediatric_vital_range("systolic_bp", 0)
    assert band is not None and band.critical_low is not None
    assert child_low_bound(band, "critical_low") == band.critical_low + 1
    assert child_low_bound(band, "normal") == band.low


def test_exit_threshold() -> None:
    assert exit_threshold("spo2_desaturation") == 94
    assert exit_threshold("tachycardia") == 95
    assert exit_threshold("bradycardia") == 65
    with pytest.raises(ValueError, match="no exit margin"):
        exit_threshold("hypoxemia")


def test_model_rejects_a_child_rule_that_cannot_apply() -> None:
    base = {"vital": "heart_rate", "side": "high", "threshold": 100}
    with pytest.raises(ValidationError, match="critical_low"):
        ClinicalFinding.model_validate({**base, "child_edge": "critical_low"})
    with pytest.raises(ValidationError, match="age band"):
        ClinicalFinding.model_validate({**base, "vital": "spo2", "side": "low", "child_edge": "normal"})
    with pytest.raises(ValidationError):
        ClinicalFinding.model_validate({**base, "unknown": 1})
