"""The pH coupling follows the perfusion deficit the lactate reads (Issue #4540).

The lactic-acid term of ``ph_status`` reads the drop below the patient's own
baseline (``lactate_perfusion_deficit``), so a chronic patient whose baseline is low
keeps a normal pH with a normal lactate; and the lactic load is a level, a floor that
tracks the deficit instead of being added again at every coupling call. Renal acid
retention stays a rate law and accumulates.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.modules.physiology.engine import (
    apply_coupling_rules,
    derive_lab_values,
    initialize_state,
    update,
)
from clinosim.types.clinical import PhysiologicalState, StateChangeDirective
from clinosim.types.patient import ChronicCondition, PatientPhysiologicalProfile

pytestmark = pytest.mark.unit


def test_chronic_low_baseline_keeps_a_normal_ph_and_lactate_over_ten_days() -> None:
    profile = PatientPhysiologicalProfile(cardiac_reserve=0.25, cardiac_reserve_expected=0.8)
    state = initialize_state(profile, [ChronicCondition(code="I50.9", severity_score=0.8)])
    apply_coupling_rules(state)
    assert state.perfusion_baseline < 0.4
    for _ in range(10):
        update(state, StateChangeDirective(), timedelta(days=1))
    labs = derive_lab_values(state, sex="M", age=70)
    assert state.ph_status == pytest.approx(0.0)
    assert labs["Lactate"] < 2.0
    assert labs["pH"] >= 7.35


def _shocked() -> PhysiologicalState:
    state = PhysiologicalState(perfusion_status=0.15, perfusion_baseline=0.85, renal_function=1.0, cardiac_function=0.0)
    state.perfusion_acute_offset = -0.05  # cardiac 0 -> 0.2 + offset = 0.15
    return state


def test_constant_acute_deficit_gives_the_same_ph_after_one_and_five_calls() -> None:
    one, five = _shocked(), _shocked()
    apply_coupling_rules(one)
    for _ in range(5):
        apply_coupling_rules(five)
    assert one.ph_status < 0.0
    assert five.ph_status == pytest.approx(one.ph_status)


def test_lactic_load_follows_the_lactate_deficit_not_the_level() -> None:
    # Same level 0.3; the first is 0.55 below a 0.85 baseline (lactate high),
    # the second is at its own baseline 0.3 (lactate normal).
    acute = PhysiologicalState(perfusion_status=0.3, perfusion_baseline=0.85, cardiac_function=0.125)
    chronic = PhysiologicalState(perfusion_status=0.3, perfusion_baseline=0.3, cardiac_function=0.125)
    for s in (acute, chronic):
        apply_coupling_rules(s)
    assert acute.ph_status < 0.0
    assert chronic.ph_status == 0.0


def test_floor_does_not_raise_a_lower_ph() -> None:
    state = _shocked()
    state.ph_status = -0.5
    apply_coupling_rules(state)
    assert state.ph_status == -0.5


def test_renal_acid_retention_still_accumulates() -> None:
    one, five = PhysiologicalState(renal_function=0.1), PhysiologicalState(renal_function=0.1)
    apply_coupling_rules(one)
    for _ in range(5):
        apply_coupling_rules(five)
    assert five.ph_status == pytest.approx(5 * one.ph_status)
