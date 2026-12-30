"""Issue #4557: the Cockcroft-Gault clearance of the renal doses and the age
gate of the C. difficile recurrence risk read the age in completed years
(``clinosim.age_bands.age_in_years``), the age every other part of the record
states, so a gate opens on the birthday and not a fraction of a year before."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.clinical_course.complication_actions import has_recurrence_risk, load_complication_action_rules
from clinosim.modules.renal.renal_antibiotic_dose import _clearance, _load_rules

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda patient, *args, **kwargs: 70.0,
    )


def _born(on: date, years: int, days_before_birthday: int) -> SimpleNamespace:
    """A patient whose ``years``-th birthday is ``days_before_birthday`` days after ``on``."""
    birthday = on + timedelta(days=days_before_birthday)
    return SimpleNamespace(date_of_birth=birthday.replace(year=birthday.year - years), sex="M", age=0)


def test_the_minor_gate_opens_on_the_eighteenth_birthday() -> None:
    gate = _load_rules().cockcroft_gault.min_age_years
    on = date(2026, 3, 28)
    admitted = datetime(2026, 3, 28, 12, 0)
    day_before = _born(on, gate, 1)  # turns 18 tomorrow: 17 completed years (17.997 fractional)
    on_day = _born(on, gate, 0)
    assert _clearance(day_before, "E1", admitted, 1.0, "US") is None
    assert _clearance(on_day, "E1", admitted, 1.0, "US") is not None


def test_the_formula_receives_the_completed_years() -> None:
    admitted = datetime(2026, 3, 28, 12, 0)
    cg = _load_rules().cockcroft_gault
    # 70 years and 364 days old: 70 completed years (the fractional age is 70.997).
    patient = _born(date(2026, 3, 28), 71, 1)
    crcl = _clearance(patient, "E1", admitted, 1.0, "US")
    assert crcl == pytest.approx((cg.age_base - 70) * 70.0 / (cg.denominator * 1.0))


def test_without_a_birth_date_the_age_field_is_used() -> None:
    cg = _load_rules().cockcroft_gault
    patient = SimpleNamespace(date_of_birth=None, sex="M", age=60)
    crcl = _clearance(patient, "E1", datetime(2026, 3, 28), 1.0, "US")
    assert crcl == pytest.approx((cg.age_base - 60) * 70.0 / (cg.denominator * 1.0))


def _risk_action() -> tuple[str, int]:
    for action, spec in load_complication_action_rules().treatment_actions.items():
        if spec.recurrence_risk is not None:
            return action, spec.recurrence_risk.age_at_least
    raise AssertionError("no action with a recurrence_risk rule")


def test_the_recurrence_risk_age_gate_opens_on_the_birthday(monkeypatch: pytest.MonkeyPatch) -> None:
    action, limit = _risk_action()
    monkeypatch.setattr("clinosim.codes.valuesets.has_condition", lambda patient, group: False)
    on = date(2026, 3, 28)
    admitted = datetime(2026, 3, 28, 12, 0)
    # One day before the birthday the completed age is one below the limit.
    before = _born(on, limit, 1)
    after = _born(on, limit, 0)
    for patient in (before, after):
        patient.current_medications, patient.chronic_conditions, patient.baseline_chronic_medications = [], [], []
    assert not has_recurrence_risk(action, before, admitted)
    assert has_recurrence_risk(action, after, admitted)
