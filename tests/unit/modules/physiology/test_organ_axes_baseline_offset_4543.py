"""Anemia and sodium as a chronic baseline plus an acute offset (Issue #4543).

``initialize_state`` records each axis' chronic value (the anemia of severe CKD,
the dilutional hyponatremia of heart failure and cirrhosis). A
recovery delta, the daily natural anemia recovery and the coupling's anemia
recovery stop at that value; a deterioration is applied in full.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.modules.clinical_course.engine import natural_recovery_directive
from clinosim.modules.physiology._coupling_coefficients import CKD_SEVERE_ANEMIA_BUMP
from clinosim.modules.physiology.engine import (
    apply_coupling_rules,
    apply_state_delta,
    initialize_state,
    update,
)
from clinosim.types.clinical import PhysiologicalState, StateChangeDirective
from clinosim.types.patient import ChronicCondition, PatientPhysiologicalProfile

pytestmark = pytest.mark.unit

_PROFILE = PatientPhysiologicalProfile(renal_reserve=0.9, cardiac_reserve=0.9)
_SEVERE_CKD = [ChronicCondition(code="N18.5", severity_score=0.8)]
_HF = [ChronicCondition(code="I50.9", severity_score=0.6)]


# --- anemia ---------------------------------------------------------------------------


def test_anemia_baseline_is_the_chronic_anemia() -> None:
    state = initialize_state(_PROFILE, _SEVERE_CKD)
    assert state.anemia_baseline == pytest.approx(CKD_SEVERE_ANEMIA_BUMP)
    assert state.anemia_level == pytest.approx(state.anemia_baseline)


def test_natural_anemia_recovery_stops_at_the_baseline() -> None:
    state = initialize_state(_PROFILE, _SEVERE_CKD)
    apply_state_delta(state, "anemia_level", 0.2)  # acute blood loss
    for day in range(30):
        directive = natural_recovery_directive(day, "gi_bleeding", "moderate", _PROFILE)
        update(state, StateChangeDirective(changes={"anemia_level": directive.changes["anemia_level"]}), timedelta(1))
    assert state.anemia_level == pytest.approx(state.anemia_baseline)


def test_coupling_anemia_recovery_stops_at_the_baseline() -> None:
    state = initialize_state(_PROFILE, _SEVERE_CKD)
    state.anemia_level = state.anemia_baseline + 0.01
    state.inflammation_level = 0.05  # inflammation resolved: the coupling lets anemia recover
    for _ in range(10):
        apply_coupling_rules(state)
    assert state.anemia_level == pytest.approx(state.anemia_baseline)


def test_anemia_deterioration_is_applied_in_full() -> None:
    state = initialize_state(_PROFILE, _SEVERE_CKD)
    apply_state_delta(state, "anemia_level", 0.1)
    assert state.anemia_level == pytest.approx(state.anemia_baseline + 0.1)


def test_without_chronic_anemia_recovery_reaches_zero() -> None:
    state = initialize_state(_PROFILE, [])
    apply_state_delta(state, "anemia_level", 0.1)
    apply_state_delta(state, "anemia_level", -0.3)
    assert state.anemia_baseline == 0.0
    assert state.anemia_level == 0.0


# --- sodium ---------------------------------------------------------------------------


def test_sodium_baseline_is_the_chronic_hyponatremia() -> None:
    state = initialize_state(_PROFILE, _HF)
    assert state.sodium_baseline == pytest.approx(state.sodium_status)
    assert state.sodium_baseline < 0.0


def test_sodium_recovery_stops_at_the_chronic_hyponatremia() -> None:
    state = initialize_state(_PROFILE, _HF)
    baseline = state.sodium_baseline
    apply_state_delta(state, "sodium_status", -0.3)  # acute hyponatremia of the exacerbation
    for _ in range(20):
        apply_state_delta(state, "sodium_status", 0.03)
    assert state.sodium_status == pytest.approx(baseline)


def test_chronic_hyponatremia_is_not_recovered_and_can_deepen() -> None:
    state = initialize_state(_PROFILE, _HF)
    baseline = state.sodium_baseline
    apply_state_delta(state, "sodium_status", 0.05)  # toward normal: the chronic part does not recover
    assert state.sodium_status == pytest.approx(baseline)
    apply_state_delta(state, "sodium_status", -0.1)  # deeper hyponatremia is applied in full
    assert state.sodium_status == pytest.approx(baseline - 0.1)


def test_hypernatremia_recovers_to_the_baseline_not_past_it() -> None:
    state = initialize_state(_PROFILE, [])
    apply_state_delta(state, "sodium_status", 0.2)  # away from 0: applied in full
    assert state.sodium_status == pytest.approx(0.2)
    apply_state_delta(state, "sodium_status", -0.3)
    assert state.sodium_status == pytest.approx(state.sodium_baseline) == 0.0


def test_dehydration_shift_comes_back_to_the_chronic_value() -> None:
    state = initialize_state(_PROFILE, _HF)
    baseline = state.sodium_baseline
    state.volume_status = -0.7
    apply_coupling_rules(state)
    assert state.sodium_status > baseline
    state.volume_status = 0.0
    apply_coupling_rules(state)
    assert state.sodium_status == pytest.approx(baseline)


def test_a_state_without_baselines_recovers_as_before() -> None:
    state = PhysiologicalState(anemia_level=0.3, sodium_status=-0.3)
    apply_state_delta(state, "anemia_level", -0.3)
    apply_state_delta(state, "sodium_status", 0.3)
    assert (state.anemia_level, state.sodium_status) == pytest.approx((0.0, 0.0))


def test_cardiac_function_keeps_no_baseline() -> None:
    # Left out of the chronic-baseline axes (physiology SPEC): its recovery is unbounded as before.
    state = initialize_state(_PROFILE, _HF)
    before = state.cardiac_function
    apply_state_delta(state, "cardiac_function", 0.05)
    assert state.cardiac_function == pytest.approx(before + 0.05)
