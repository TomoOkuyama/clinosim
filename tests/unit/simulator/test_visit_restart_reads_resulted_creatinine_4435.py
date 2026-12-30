"""A visit's restart of a held home medication reads only a creatinine resulted
by the time the decision is made (Issue #4435).

The visit's labs are reported after the arrival (``_lab_result_offset``, two
hours), while the renewal prescription used to be issued at the arrival and the
restart read the creatinine of the visit through the in-stay helper whose
fallback is the stay's first result: a restart decided before its result
existed. The decision is now made when the creatinine is reported, a
prescription that carries a restarted drug is issued then, and the visit path
returns no creatinine, not the next one, when none is resulted by the decision
time. The renal hold (Issue #4331) and the acute kidney injury hold (Issue
#4350) share the rule.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from clinosim.modules.renal.renal_antibiotic_dose import creatinine_resulted_by
from clinosim.simulator.outpatient import (
    _renal_rule_at_visit,
    _renewal_prescription,
    _restart_renal_holds,
    _resume_held_medications,
    _visit_creatinine,
    _visit_creatinine_result_time,
)
from clinosim.types.encounter import Encounter, EncounterType, OrderResult
from clinosim.types.patient import AKI_HOLD_REASON, RENAL_HOLD_REASON, HeldMedication, HomeMedication, PatientProfile

pytestmark = pytest.mark.unit

VISIT = datetime(2026, 2, 18, 10)
RESULTED = VISIT + timedelta(hours=2)
METFORMIN = HomeMedication(drug_name="Metformin", dose="500mg", route="PO", frequency="bid")
CANDESARTAN = HomeMedication(drug_name="Candesartan", dose="8mg", route="PO", frequency="daily")
WARFARIN = HomeMedication(drug_name="Warfarin", dose="3mg", route="PO", frequency="daily")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")


def _results(value: float = 0.9) -> list[OrderResult]:
    return [OrderResult(result_datetime=RESULTED, lab_name="Creatinine", value=value)]


def _encounter() -> Encounter:
    return Encounter(
        encounter_id="ENC-OPD-4435",
        patient_id="POP-4435",
        encounter_type=EncounterType.OUTPATIENT,
        attending_physician_id="DR",
    )


def _held_patient(patient_factory, holds: list[HeldMedication]) -> PatientProfile:
    p = patient_factory(patient_id="POP-4435", age=70, date_of_birth=date(1955, 1, 1), chronic_icds=["E11.9", "I10"])
    p.current_medications = [AMLODIPINE]
    p.held_medications = holds
    return p


def _hold(med: HomeMedication, reason: str, baseline: float | None = None) -> HeldMedication:
    return HeldMedication(
        medication=med,
        hold_date=date(2026, 2, 4),
        admission_date=date(2026, 1, 28),
        encounter_id="ENC-STAY-4435",
        reason=reason,
        baseline_creatinine=baseline,
    )


def test_a_creatinine_reported_after_the_decision_is_not_read() -> None:
    results = _results(0.9)
    assert _visit_creatinine(results, VISIT) is None
    assert _visit_creatinine(results, RESULTED - timedelta(seconds=1)) is None
    assert _visit_creatinine(results, RESULTED) == 0.9
    assert creatinine_resulted_by(results, VISIT) is None
    assert creatinine_resulted_by(results, RESULTED) == 0.9


def test_the_visit_helper_has_no_first_result_fallback() -> None:
    """``creatinine_clearance`` falls back to the stay's first result when none
    is resulted by ``at``; the visit helper returns the latest one by then."""
    results = [
        OrderResult(result_datetime=RESULTED, lab_name="Creatinine", value=1.0),
        OrderResult(result_datetime=RESULTED + timedelta(hours=5), lab_name="Creatinine", value=2.0),
    ]
    assert creatinine_resulted_by(results, RESULTED + timedelta(hours=1)) == 1.0
    assert creatinine_resulted_by(results, RESULTED + timedelta(hours=6)) == 2.0
    assert creatinine_resulted_by(results, RESULTED - timedelta(hours=1)) is None


def test_the_decision_time_is_when_the_visits_creatinine_is_reported() -> None:
    assert _visit_creatinine_result_time(VISIT, _results()) == RESULTED
    assert _visit_creatinine_result_time(VISIT, []) == VISIT


def test_the_renal_rule_is_not_evaluated_before_the_result_exists(patient_factory) -> None:
    patient = _held_patient(patient_factory, [])
    args = (WARFARIN, patient, _encounter(), VISIT, _results(0.9), "JP")
    assert _renal_rule_at_visit(*args, decided_at=VISIT) is None
    verdict = _renal_rule_at_visit(*args, decided_at=RESULTED)
    assert verdict is not None and verdict[0] is False
    assert _renal_rule_at_visit(*args) == verdict  # the default is the reporting time


def test_a_decision_before_the_result_restarts_neither_hold(patient_factory) -> None:
    """The renal hold and the acute kidney injury hold apply the same rule: a
    decision made at the arrival finds no creatinine and keeps both."""
    patient = _held_patient(
        patient_factory,
        [_hold(WARFARIN, RENAL_HOLD_REASON), _hold(METFORMIN, AKI_HOLD_REASON, baseline=0.9)],
    )
    enc = _encounter()
    assert _restart_renal_holds(patient, enc, VISIT, _results(), "JP", VISIT) == []
    assert _resume_held_medications(patient, enc, VISIT, _results(), "JP", VISIT) == []
    assert all(h.hold_end_date is None for h in patient.held_medications)
    restarted_renal = _restart_renal_holds(patient, enc, VISIT, _results(), "JP", RESULTED)
    restarted_aki = _resume_held_medications(patient, enc, VISIT, _results(), "JP", RESULTED)
    assert [m.drug_name for m in restarted_renal] == ["Warfarin"]
    assert [m.drug_name for m in restarted_aki] == ["Metformin"]


@pytest.mark.parametrize(
    ("hold", "post_discharge"),
    [
        (lambda: _hold(WARFARIN, RENAL_HOLD_REASON), False),
        (lambda: _hold(CANDESARTAN, AKI_HOLD_REASON, baseline=0.9), True),
    ],
)
def test_the_prescription_that_carries_a_restart_is_issued_after_its_creatinine(
    patient_factory, hold, post_discharge: bool
) -> None:
    patient = _held_patient(patient_factory, [hold()])
    rx = _renewal_prescription(
        patient,
        {"prescriptions_renewed": True},
        _encounter(),
        VISIT,
        lab_results=_results(0.9),
        country="JP",
        post_discharge=post_discharge,
    )
    assert rx is not None and len(rx.items) == 2
    assert patient.held_medications[0].hold_end_date == VISIT.date()
    assert rx.issue_datetime == RESULTED
    assert rx.issue_datetime >= max(r.result_datetime for r in _results(0.9))


def test_a_renewal_that_restarts_nothing_keeps_the_arrival_time(patient_factory) -> None:
    patient = _held_patient(patient_factory, [])
    rx = _renewal_prescription(
        patient,
        {"prescriptions_renewed": True},
        _encounter(),
        VISIT,
        lab_results=_results(0.9),
        country="JP",
        post_discharge=False,
    )
    assert rx is not None and rx.issue_datetime == VISIT


def test_a_restart_kept_by_a_withholding_creatinine_keeps_the_arrival_time(patient_factory) -> None:
    patient = _held_patient(patient_factory, [_hold(WARFARIN, RENAL_HOLD_REASON)])
    rx = _renewal_prescription(
        patient,
        {"prescriptions_renewed": True},
        _encounter(),
        VISIT,
        lab_results=_results(6.0),
        country="JP",
        post_discharge=False,
    )
    assert rx is not None and rx.issue_datetime == VISIT
    assert patient.held_medications[0].hold_end_date is None
