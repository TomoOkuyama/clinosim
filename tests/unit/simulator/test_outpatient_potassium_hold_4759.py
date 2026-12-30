"""Issue #4759: an outpatient renewal after a potassium at or above the
treatment threshold leaves out the ACE inhibitors, ARBs and potassium-sparing
diuretics (the classes the inpatient response holds), orders a potassium
recheck at the visit, and renews the drugs again once the potassium has
fallen below the threshold. The threshold and the classes are the inpatient
rule's (``hyperkalemia_response.yaml``)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.drug_safety.hyperkalemia import (
    holds_outpatient_renewal,
    is_potassium_recheck_due,
    load_hyperkalemia_rules,
    note_potassium,
)
from clinosim.simulator.outpatient import _renewal_prescription
from clinosim.types.encounter import Encounter, EncounterType, OrderResult
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

VISIT = datetime(2026, 2, 17, 10)
SPIRONOLACTONE = HomeMedication(drug_name="Spironolactone", dose="25mg", route="PO", frequency="daily")
CANDESARTAN = HomeMedication(drug_name="Candesartan", dose="8mg", route="PO", frequency="daily")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")


def _k(value: float, at: datetime, flag: str = "") -> OrderResult:
    return OrderResult(result_datetime=at, lab_name="K", value=value, unit="mmol/L", flag=flag)


def _encounter() -> Encounter:
    return Encounter(
        encounter_id="ENC-OPD-4759",
        patient_id="POP-4759",
        encounter_type=EncounterType.OUTPATIENT,
        attending_physician_id="DR",
    )


def _renewing_patient(patient_factory):
    p = patient_factory(patient_id="POP-4759", age=76, chronic_icds=["N18.3", "I10"])
    p.current_medications = [SPIRONOLACTONE, CANDESARTAN, AMLODIPINE]
    return p


def _renew(patient) -> list[str]:
    patient.visit_ledger.prescription_supply.clear()  # each call is a visit with no supply left (Issue #4785)
    rx = _renewal_prescription(
        patient,
        {"prescriptions_renewed": True},
        _encounter(),
        VISIT,
        lab_results=[],
        country="JP",
        post_discharge=False,
    )
    assert rx is not None
    return [item["drug_name"] for item in rx.items]


def test_the_rule_is_the_inpatient_threshold_and_classes() -> None:
    threshold = load_hyperkalemia_rules().treat_threshold_mmol_l
    assert holds_outpatient_renewal("Spironolactone", threshold)
    assert holds_outpatient_renewal("Candesartan", threshold)
    assert not holds_outpatient_renewal("Candesartan", threshold - 0.1)
    assert not holds_outpatient_renewal("Candesartan", None)
    assert not holds_outpatient_renewal("Amlodipine", threshold + 1)


def test_a_renewal_after_a_high_potassium_leaves_out_the_held_classes(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    note_potassium(patient, [_k(6.1, VISIT - timedelta(days=20))])
    assert _renew(patient) == ["Amlodipine"]
    # The medications stay the patient's own: only this renewal leaves them out.
    assert [m.drug_name for m in patient.current_medications] == ["Spironolactone", "Candesartan", "Amlodipine"]


def test_a_renewal_after_a_normal_potassium_is_unchanged(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    note_potassium(patient, [_k(4.8, VISIT - timedelta(days=20))])
    assert _renew(patient) == ["Spironolactone", "Candesartan", "Amlodipine"]
    assert _renew(_renewing_patient(patient_factory)) == ["Spironolactone", "Candesartan", "Amlodipine"]


def test_the_renewal_resumes_once_the_recheck_is_below_the_threshold(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    note_potassium(patient, [_k(6.1, VISIT - timedelta(days=40))])
    note_potassium(patient, [_k(5.2, VISIT - timedelta(days=20))])
    assert _renew(patient) == ["Spironolactone", "Candesartan", "Amlodipine"]


def test_the_latest_potassium_wins_and_a_hemolyzed_one_is_not_read(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    note_potassium(patient, [_k(4.5, VISIT - timedelta(days=40))])
    note_potassium(patient, [_k(6.8, VISIT - timedelta(days=20), flag="H*")])
    assert _renew(patient) == ["Spironolactone", "Candesartan", "Amlodipine"]
    note_potassium(patient, [_k(6.3, VISIT - timedelta(days=10))])
    assert _renew(patient) == ["Amlodipine"]


def test_a_recheck_is_due_only_while_a_class_is_held(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    assert not is_potassium_recheck_due(patient)
    note_potassium(patient, [_k(6.1, VISIT - timedelta(days=20))])
    assert is_potassium_recheck_due(patient)
    patient.current_medications = [AMLODIPINE]
    assert not is_potassium_recheck_due(patient)
