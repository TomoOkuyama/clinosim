"""A shock complication holds the hypoperfusion that shows as hypotension (Issue #5085)."""

from __future__ import annotations

import pytest

from clinosim.modules.clinical_course.sustained_complication import advance_holds, start_holds
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.physiology.engine import derive_vital_signs
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import BaselineVitals

SHOCKS = [
    ("acute_mi", "cardiogenic_shock"),
    ("heart_failure_exacerbation", "cardiogenic_shock"),
    ("gi_bleeding", "hemorrhagic_shock"),
    ("fall_from_height", "hemorrhagic_shock"),
]


def _entry(disease: str, name: str) -> dict:
    return next(c for c in load_disease_protocol(disease).complications if c["name"] == name)


def _sbp(state: PhysiologicalState) -> int:
    from datetime import datetime

    baseline = BaselineVitals(systolic_bp=145, diastolic_bp=85)
    return int(derive_vital_signs(state, baseline, datetime(2026, 3, 9, 12))["systolic_bp"])


@pytest.mark.parametrize(("disease", "name"), SHOCKS)
def test_shock_complication_holds_lowered_perfusion(disease: str, name: str) -> None:
    entry = _entry(disease, name)
    spec = entry["sustained_state"]["perfusion_status"]
    assert spec["direction"] == "lower"
    state = PhysiologicalState(perfusion_status=0.9)
    holds = {(name, v): h for v, h in start_holds(entry, state).items()}
    advance_holds(state, holds)
    assert state.perfusion_status < 0.45
    for _ in range(spec["full_days"] - 1):
        advance_holds(state, holds)
    assert state.perfusion_status < 0.45


def test_cardiogenic_shock_gives_hypotension_in_a_hypertensive_patient() -> None:
    entry = _entry("acute_mi", "cardiogenic_shock")
    state = PhysiologicalState(perfusion_status=0.95)
    assert _sbp(state) > 120
    holds = {("cs", v): h for v, h in start_holds(entry, state).items()}
    advance_holds(state, holds)
    assert _sbp(state) < 90


def test_hold_is_given_back_after_the_course() -> None:
    entry = _entry("acute_mi", "cardiogenic_shock")
    state = PhysiologicalState(perfusion_status=0.9)
    holds = {("cs", v): h for v, h in start_holds(entry, state).items()}
    for _ in range(12):
        advance_holds(state, holds)
    assert holds == {}
    assert state.perfusion_status == pytest.approx(0.9, abs=1e-6)


def test_protocols_with_cardiogenic_shock_name_a_vasopressor() -> None:
    for disease in ("acute_mi", "heart_failure_exacerbation"):
        escalation = load_disease_protocol(disease).drugs["escalation"]
        assert {e["drug_id"] for e in escalation["us"]} == {"dobutamine", "norepinephrine"}
