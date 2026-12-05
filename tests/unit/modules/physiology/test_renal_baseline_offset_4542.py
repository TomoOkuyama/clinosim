"""Renal function as a chronic baseline plus an acute offset (Issue #4542).

``initialize_state`` records the patient's chronic renal function in
``renal_baseline``. ``renal_function`` stays the value every reader sees; the
acute offset is its distance from the baseline. Recovery deltas shrink the offset
and stop at the baseline (less the pre-renal part, which the coupling restores
itself), so a recovered CKD patient ends at the home creatinine, not below it.
Deteriorations are applied in full, and the offset does not decay through any
other variable.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.modules.physiology.engine import (
    apply_coupling_rules,
    apply_disease_onset,
    apply_state_delta,
    baseline_creatinine,
    derive_lab_values,
    initialize_state,
    update,
)
from clinosim.types.clinical import PhysiologicalState, StateChangeDirective
from clinosim.types.patient import ChronicCondition, PatientPhysiologicalProfile, PatientProfile

pytestmark = pytest.mark.unit

_CKD = [ChronicCondition(code="N18.4", severity_score=0.6)]


def _ckd_state() -> PhysiologicalState:
    return initialize_state(PatientPhysiologicalProfile(renal_reserve=0.9), _CKD)


def test_baseline_is_the_chronic_renal_function() -> None:
    state = _ckd_state()
    assert state.renal_baseline == pytest.approx(state.renal_function)
    assert state.renal_baseline < 0.9  # the CKD coupling is part of the chronic value


def test_baseline_is_set_once() -> None:
    state = _ckd_state()
    baseline = state.renal_baseline
    apply_disease_onset(state, "moderate", {"moderate": {"renal_function": -0.3}})
    update(state, StateChangeDirective(changes={"renal_function": 0.1}), timedelta(days=1))
    assert state.renal_baseline == baseline


def test_recovery_stops_at_the_baseline() -> None:
    state = _ckd_state()
    baseline = state.renal_baseline
    apply_state_delta(state, "renal_function", -0.3)
    for _ in range(10):  # the authored recovery adds up to more than the injury
        apply_state_delta(state, "renal_function", 0.05)
    assert state.renal_function == pytest.approx(baseline)


def test_recovery_at_the_baseline_changes_nothing() -> None:
    state = _ckd_state()
    baseline = state.renal_baseline
    apply_state_delta(state, "renal_function", 0.05)
    assert state.renal_function == pytest.approx(baseline)


def test_a_deterioration_is_applied_in_full() -> None:
    state = _ckd_state()
    baseline = state.renal_baseline
    apply_state_delta(state, "renal_function", -0.1)
    apply_state_delta(state, "renal_function", 0.04)
    apply_state_delta(state, "renal_function", -0.05)
    assert state.renal_function == pytest.approx(baseline - 0.11)


def test_the_offset_does_not_decay_with_falling_inflammation() -> None:
    state = _ckd_state()
    apply_state_delta(state, "renal_function", -0.2)
    state.inflammation_level = 0.8
    before = state.renal_function
    update(state, StateChangeDirective(changes={"inflammation_level": -0.5}), timedelta(days=1))
    assert state.renal_function == pytest.approx(before)


def test_prerenal_part_is_restored_by_the_coupling_not_past_the_baseline() -> None:
    state = _ckd_state()
    baseline = state.renal_baseline
    state.perfusion_acute_offset = -0.5  # an acute perfusion deficit: pre-renal loss
    apply_coupling_rules(state)
    assert state.prerenal_loss > 0
    for _ in range(5):  # intrinsic recovery deltas while the pre-renal loss is held
        apply_state_delta(state, "renal_function", 0.05)
    assert state.renal_function == pytest.approx(baseline - state.prerenal_loss)
    state.perfusion_acute_offset = 0.0  # perfusion recovers
    for _ in range(30):
        apply_coupling_rules(state)
    assert state.renal_function == pytest.approx(baseline, abs=1e-6)


def test_a_state_without_a_baseline_recovers_as_before() -> None:
    state = PhysiologicalState(renal_function=0.5)
    apply_state_delta(state, "renal_function", 0.2)
    assert state.renal_function == pytest.approx(0.7)


def test_recovered_ckd_patient_ends_at_the_home_creatinine() -> None:
    patient = PatientProfile(
        patient_id="P1",
        age=70,
        sex="M",
        physiological_profile=PatientPhysiologicalProfile(renal_reserve=0.9),
        chronic_conditions=list(_CKD),
    )
    state = initialize_state(patient.physiological_profile, patient.chronic_conditions)
    apply_state_delta(state, "renal_function", -0.25)
    for _ in range(12):
        apply_state_delta(state, "renal_function", 0.04)
    labs = derive_lab_values(state, "M", 70, hour=6)
    assert labs["Creatinine"] == pytest.approx(baseline_creatinine(patient), rel=1e-9)
