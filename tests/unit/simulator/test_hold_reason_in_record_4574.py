"""Issue #4574: a stay is kept past its sampled length only for a reason the day's record shows.

Hypoperfusion keeps a patient (and sends one to a skilled nursing facility at the end of the stay) only while
the record of the last 24 hours shows it: a systolic blood pressure below 90 mmHg or a lactate above 2 mmol/L
(the SHARC cardiogenic shock definition). Acute kidney injury keeps a patient only while the creatinine is still
rising to a new peak, not while it has not yet fallen by a fixed fraction from its peak.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.codes.hl7_encounter import DischargeDisposition
from clinosim.modules.renal.aki_response import (
    aki_course,
    discharge_extension_days,
    has_unresolved_discharge_findings,
)
from clinosim.simulator.discharge_gate import (
    discharge_disposition_for,
    extend_stay_for_symptoms,
    is_hypoperfusion_recorded,
    is_unsafe_for_home,
)
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import OrderResult, VitalSignRecord

pytestmark = pytest.mark.unit

_T0 = datetime(2026, 3, 1, 8, 0)


def _bp(hours: float, systolic: int, diastolic: int = 70) -> VitalSignRecord:
    return VitalSignRecord(recorded_datetime=_T0 + timedelta(hours=hours), systolic_bp=systolic, diastolic_bp=diastolic)


def _lab(hours: float, name: str, value: float) -> OrderResult:
    return OrderResult(result_datetime=_T0 + timedelta(hours=hours), lab_name=name, value=value)


def _cr(day: int, value: float) -> OrderResult:
    return _lab(24 * day, "Creatinine", value)


def test_hypotension_in_the_last_day_is_recorded_hypoperfusion() -> None:
    assert is_hypoperfusion_recorded([_bp(0, 118), _bp(8, 86), _bp(16, 112)])
    assert not is_hypoperfusion_recorded([_bp(0, 118), _bp(8, 96), _bp(16, 112)])


def test_hypotension_older_than_a_day_is_not_counted() -> None:
    assert not is_hypoperfusion_recorded([_bp(0, 84), _bp(30, 104), _bp(40, 110)])


def test_a_raised_lactate_in_the_last_day_is_recorded_hypoperfusion() -> None:
    vitals = [_bp(0, 118), _bp(16, 112)]
    assert is_hypoperfusion_recorded(vitals, [_lab(10, "Lactate", 2.6)])
    assert not is_hypoperfusion_recorded(vitals, [_lab(10, "Lactate", 1.4)])
    assert not is_hypoperfusion_recorded(vitals, [_lab(-20, "Lactate", 3.0)])


def test_no_blood_pressure_recorded_is_no_evidence() -> None:
    assert not is_hypoperfusion_recorded([])


def test_low_perfusion_without_recorded_hypoperfusion_does_not_extend_the_stay() -> None:
    state = PhysiologicalState(perfusion_status=0.3)
    assert extend_stay_for_symptoms(state, los_ceiling=4, max_los=8, hypoperfusion_in_record=True)
    assert not extend_stay_for_symptoms(state, los_ceiling=4, max_los=8, hypoperfusion_in_record=False)
    assert not is_unsafe_for_home(state, {}, hypoperfusion_in_record=False)


def test_other_unsafe_states_do_not_need_the_blood_pressure() -> None:
    state = PhysiologicalState(perfusion_status=0.3, oxygenation_impairment=0.3)
    assert extend_stay_for_symptoms(state, los_ceiling=4, max_los=8, hypoperfusion_in_record=False)


def test_low_perfusion_without_recorded_hypoperfusion_goes_home() -> None:
    state = PhysiologicalState(perfusion_status=0.3)
    assert discharge_disposition_for(state, {}, died=False, hypoperfusion_in_record=False) == DischargeDisposition.HOME
    assert discharge_disposition_for(state, {}, died=False, hypoperfusion_in_record=True) == DischargeDisposition.SNF


def test_a_rising_creatinine_is_still_worsening() -> None:
    course = aki_course([_cr(0, 0.8), _cr(1, 1.5), _cr(2, 2.0)])
    assert course.is_worsening
    assert has_unresolved_discharge_findings(course, [])


def test_a_creatinine_that_has_begun_to_fall_no_longer_holds_the_stay() -> None:
    # Still within 10% of the peak and still meeting the definition: the injury is active and the drugs stay
    # held, but it is no longer worsening, so it does not keep the patient in hospital.
    course = aki_course([_cr(0, 1.35), _cr(5, 2.9), _cr(9, 3.55), _cr(10, 3.4)])
    assert course.is_active
    assert not course.is_worsening
    assert not has_unresolved_discharge_findings(course, [])
    assert discharge_extension_days(course, []) == 0


def test_resolved_injury_is_not_worsening() -> None:
    assert not aki_course([_cr(0, 0.8), _cr(1, 0.9)]).is_worsening


def test_a_rebound_below_the_peak_is_not_worsening() -> None:
    # Between hemodialysis sessions the creatinine rebounds from its post-session value, but stays below the
    # peak the injury reached: the injury is not worsening (recent dialysis has its own discharge hold).
    course = aki_course([_cr(0, 1.0), _cr(1, 3.8), _cr(2, 1.5), _cr(3, 2.4)])
    assert course.is_active
    assert not course.is_worsening
    # A rise to a new peak is.
    assert aki_course([_cr(0, 1.0), _cr(1, 3.8), _cr(2, 1.5), _cr(3, 4.1)]).is_worsening
