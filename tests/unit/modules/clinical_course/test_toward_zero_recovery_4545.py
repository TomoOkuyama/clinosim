"""Toward-zero axes recover toward zero (Issue #4545).

``volume_status``, ``ph_status`` and ``glucose_status`` are healthy at 0 and
abnormal on either side. Natural volume recovery moves the volume toward 0 from
either side and stops there; the check that dampens recovery under an
ineffective treatment judges each variable by its own current value; the
dehydration coupling holds sodium at a level that follows the current volume
deficit instead of adding to it at every call.
"""

from __future__ import annotations

import pytest

from clinosim.modules.clinical_course._clinical_course_thresholds import (
    NATURAL_RECOVERY_SEVERITY_MODERATE,
    VOLUME_RECOVERY_RATE_PER_UNIT_SEVERITY,
)
from clinosim.modules.clinical_course.engine import apply_diagnosis_modifier, natural_recovery_directive
from clinosim.modules.physiology.dehydration_thresholds import HYPERNATREMIA_THRESHOLD
from clinosim.modules.physiology.engine import apply_coupling_rules
from clinosim.types.clinical import PhysiologicalState, StateChangeDirective
from clinosim.types.patient import PatientPhysiologicalProfile

pytestmark = pytest.mark.unit

_RATE = VOLUME_RECOVERY_RATE_PER_UNIT_SEVERITY * NATURAL_RECOVERY_SEVERITY_MODERATE


def _volume_term(volume: float) -> float:
    directive = natural_recovery_directive(
        3, "bacterial_pneumonia", "moderate", PatientPhysiologicalProfile(), current_volume=volume
    )
    return directive.changes["volume_status"]


# --- natural volume recovery -----------------------------------------------------------


def test_natural_recovery_raises_a_negative_volume() -> None:
    assert _volume_term(-0.4) == pytest.approx(_RATE)


def test_natural_recovery_lowers_a_positive_volume() -> None:
    assert _volume_term(0.4) == pytest.approx(-_RATE)


@pytest.mark.parametrize("volume", [-0.001, 0.001, 0.0])
def test_natural_recovery_stops_at_zero(volume: float) -> None:
    assert volume + _volume_term(volume) == pytest.approx(0.0)


def test_natural_volume_recovery_follows_the_course_speed() -> None:
    fast = natural_recovery_directive(
        3, "bacterial_pneumonia", "moderate", PatientPhysiologicalProfile(), time_scale=2.0, current_volume=-0.4
    )
    assert fast.changes["volume_status"] == pytest.approx(2 * _RATE)


# --- improvement check under an ineffective treatment ---------------------------------


def test_glucose_lowering_in_dka_is_an_improvement_whatever_the_ph() -> None:
    directive = StateChangeDirective(changes={"glucose_status": -0.1})
    # DKA: glucose above 0, pH below 0. The glucose delta is judged by the glucose.
    result = apply_diagnosis_modifier(directive, 0.5, current_volume=0.0, current_ph=-0.5, current_glucose=0.6)
    assert result.changes["glucose_status"] == pytest.approx(-0.05)


def test_glucose_rising_in_dka_is_not_dampened() -> None:
    directive = StateChangeDirective(changes={"glucose_status": 0.1})
    result = apply_diagnosis_modifier(directive, 0.5, current_volume=0.0, current_ph=-0.5, current_glucose=0.6)
    assert result.changes["glucose_status"] == pytest.approx(0.1)


def test_ph_and_volume_are_judged_by_their_own_values() -> None:
    directive = StateChangeDirective(changes={"ph_status": 0.1, "volume_status": 0.1})
    result = apply_diagnosis_modifier(directive, 0.5, current_volume=-0.3, current_ph=-0.5, current_glucose=0.6)
    assert result.changes["ph_status"] == pytest.approx(0.05)
    assert result.changes["volume_status"] == pytest.approx(0.05)


# --- dehydration -> sodium coupling ---------------------------------------------------


def _dehydrated(volume: float, sodium: float = 0.0) -> PhysiologicalState:
    return PhysiologicalState(volume_status=volume, sodium_status=sodium)


def test_constant_deficit_sodium_same_after_one_and_five_calls() -> None:
    once, five = _dehydrated(-0.6), _dehydrated(-0.6)
    apply_coupling_rules(once)
    for _ in range(5):
        apply_coupling_rules(five)
    assert once.sodium_status > 0.0
    assert five.sodium_status == pytest.approx(once.sodium_status)


def test_sodium_follows_the_current_deficit() -> None:
    state = _dehydrated(-0.7)
    apply_coupling_rules(state)
    deep = state.sodium_status
    state.volume_status = -0.5
    apply_coupling_rules(state)
    assert 0.0 < state.sodium_status < deep
    state.volume_status = HYPERNATREMIA_THRESHOLD + 0.05  # rehydrated past the threshold
    apply_coupling_rules(state)
    assert state.sodium_status == pytest.approx(0.0)


def test_dehydration_adds_to_an_onset_hyponatremia_without_overwriting_it() -> None:
    plain, hypo = _dehydrated(-0.6), _dehydrated(-0.6, sodium=-0.25)
    apply_coupling_rules(plain)
    apply_coupling_rules(hypo)
    assert hypo.sodium_status == pytest.approx(plain.sodium_status - 0.25)
