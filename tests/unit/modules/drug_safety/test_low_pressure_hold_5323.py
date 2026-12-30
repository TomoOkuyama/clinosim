"""Pressure-lowering doses are held at a low systolic pressure (Issue #5323).

The class-wide limit of ``low_pressure_hold.yaml`` covers every catalog drug of
the held classes, and the doses given before the first ward reading are judged
on the arrival vital signs of the emergency department.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from clinosim.codes.drugs import all_drug_ids, drug_classes
from clinosim.modules.drug_safety.vasoactive_hold import load_vasoactive_hold_rules
from clinosim.modules.drug_safety.vital_holds import (
    LowPressureHoldRules,
    apply_arrival_vital_holds,
    apply_vital_holds,
    doses_to_judge,
    load_low_pressure_hold_rules,
    mar_vital_hold_reason,
)
from clinosim.types.encounter import MedicationAdministration, VitalSignRecord
from clinosim.types.patient import BaselineVitals

pytestmark = pytest.mark.unit

RULES = load_low_pressure_hold_rules()
HELD = sorted(d for d in all_drug_ids() if set(RULES.held_classes) & set(drug_classes(d)))
ARRIVAL = datetime(2026, 3, 1, 14, 0)


def _vs(at: datetime, sbp: int | None) -> VitalSignRecord:
    return VitalSignRecord(recorded_datetime=at, systolic_bp=sbp, heart_rate=80)


def _dose(drug: str, at: datetime) -> MedicationAdministration:
    return MedicationAdministration(
        order_id=f"ORD-{drug}", drug_name=drug, scheduled_datetime=at, actual_datetime=at, status="given"
    )


def test_the_held_classes_are_those_held_on_a_vasopressor() -> None:
    assert set(RULES.held_classes) == set(load_vasoactive_hold_rules().held_classes)
    assert {"carvedilol", "nitroglycerin", "spironolactone", "hydrochlorothiazide"} <= set(HELD)


@pytest.mark.parametrize("drug_id", HELD)
def test_every_drug_of_the_classes_is_held_below_the_limit_only(drug_id: str) -> None:
    low = SimpleNamespace(systolic_bp=RULES.systolic_below - 1, heart_rate=80)
    at_limit = SimpleNamespace(systolic_bp=RULES.systolic_below, heart_rate=80)
    assert mar_vital_hold_reason(drug_id, low) == f"SBP < {RULES.systolic_below}"
    assert mar_vital_hold_reason(drug_id, at_limit) is None


@pytest.mark.parametrize("drug", ["Atorvastatin 40mg PO daily", "Norepinephrine 0.05ug/kg/min IV DRIP", "Aspirin"])
def test_other_drugs_are_given_at_a_low_pressure(drug: str) -> None:
    assert mar_vital_hold_reason(drug, SimpleNamespace(systolic_bp=60, heart_rate=80)) is None


def test_an_unknown_class_is_rejected() -> None:
    with pytest.raises(ValidationError):
        LowPressureHoldRules(held_classes=("no_such_class",), systolic_below=90)


def test_the_first_doses_are_judged_on_the_arrival_pressure() -> None:
    arrival = _vs(ARRIVAL, 60)
    before = _dose("Amlodipine 5mg", ARRIVAL - timedelta(minutes=5))
    first = _dose("Amlodipine 5mg", ARRIVAL + timedelta(hours=1))
    statin = _dose("Atorvastatin 40mg", ARRIVAL + timedelta(hours=1))
    after_ward = _dose("Amlodipine 5mg", ARRIVAL + timedelta(hours=5))
    vitals = [_vs(ARRIVAL + timedelta(hours=4), 118), arrival]
    apply_arrival_vital_holds([before, first, statin, after_ward], vitals, arrival, BaselineVitals(systolic_bp=130))
    assert [m.status for m in (before, first, statin, after_ward)] == ["given", "held", "given", "given"]
    assert (first.hold_reason, first.actual_datetime) == ("SBP < 90", None)


def test_a_normal_arrival_pressure_holds_nothing() -> None:
    arrival = _vs(ARRIVAL, 132)
    dose = _dose("Nitroglycerin 5mcg/min IV DRIP", ARRIVAL + timedelta(hours=1))
    apply_arrival_vital_holds([dose], [arrival], arrival, BaselineVitals(systolic_bp=130))
    assert dose.status == "given"


def test_a_dose_after_midnight_is_judged_again_on_the_midnight_round() -> None:
    admission = datetime(2026, 3, 1, 22, 45)
    first = _dose("Amlodipine 5mg", datetime(2026, 3, 2, 0, 35))
    baseline = BaselineVitals(systolic_bp=130)
    apply_vital_holds(doses_to_judge([first], admission, 0), [], baseline)
    assert first.status == "given"
    midnight_round = _vs(datetime(2026, 3, 1, 23, 57), 60)
    apply_vital_holds(doses_to_judge([first], admission, 1), [midnight_round], baseline)
    assert (first.status, first.hold_reason) == ("held", "SBP < 90")


def test_doses_two_days_back_are_not_judged_again() -> None:
    old, yesterday = _dose("A", datetime(2026, 3, 1, 20)), _dose("B", datetime(2026, 3, 2, 8))
    assert doses_to_judge([old, yesterday], datetime(2026, 3, 1, 9), 2) == [yesterday]


def test_the_triage_enricher_judges_the_first_doses(monkeypatch: pytest.MonkeyPatch) -> None:
    from clinosim.modules.triage import arrival_vitals, engine

    monkeypatch.setattr(arrival_vitals, "ed_arrival_vitals", lambda *a, **k: _vs(ARRIVAL, 60))
    monkeypatch.setattr(engine, "_presenting_ventricular_rate", lambda record, enc: None)
    dose = _dose("Furosemide 40mg IV", ARRIVAL + timedelta(hours=1))
    record = SimpleNamespace(
        physiological_states=[object()],
        patient=SimpleNamespace(baseline_vitals=BaselineVitals(systolic_bp=130)),
        vital_signs=[],
        medication_administrations=[dose],
        orders=[],
    )
    engine._record_ed_arrival_vitals(SimpleNamespace(), record, SimpleNamespace(), ARRIVAL, None)
    assert (dose.status, dose.hold_reason) == ("held", "SBP < 90")
