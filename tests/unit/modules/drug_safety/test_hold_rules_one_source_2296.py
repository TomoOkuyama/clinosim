"""Medication hold rules come from one source (Issue #2296)."""

from __future__ import annotations

import pytest

from clinosim.modules.drug_safety import admission_holds, vital_holds
from clinosim.simulator import discharge_rx
from clinosim.types.patient import BaselineVitals

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("drug", "vitals", "reason"),
    [
        ("Amlodipine 5mg", BaselineVitals(systolic_bp=85), "SBP < 90"),
        ("Candesartan 8mg", BaselineVitals(systolic_bp=88), "SBP < 90"),
        ("Carvedilol 2.5mg", BaselineVitals(heart_rate=45), "HR < 50"),
        ("Amlodipine 5mg", BaselineVitals(systolic_bp=120), None),
        ("Metformin 500mg", BaselineVitals(systolic_bp=85), None),
    ],
)
def test_mar_vital_sign_holds_come_from_chronic_medications(
    drug: str, vitals: BaselineVitals, reason: str | None
) -> None:
    assert vital_holds.mar_vital_hold_reason(drug, vitals) == reason


def test_admission_and_discharge_share_the_renal_drug_list() -> None:
    rules = admission_holds.renal_medication_rules()
    assert discharge_rx.renal_hold_drugs() == frozenset(rules)
    assert rules["celecoxib"] == "hold" and rules["ibuprofen"] == "hold"
    assert rules["enoxaparin"] == "reduce" and "enalapril" not in rules  # Issue #4431


def test_metformin_renal_limit_is_the_label_egfr() -> None:
    """Issue #4548: the metformin renal hold is the label's eGFR limit of the
    renal drug list, one source for admission, discharge and visit."""
    assert admission_holds.renal_hold_limit("metformin", "US") == ("egfr", 29)
