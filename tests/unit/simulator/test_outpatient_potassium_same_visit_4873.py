"""Issue #4873: an outpatient renewal reads the latest non-hemolyzed potassium
resulted at or before the time it is written: the visit's own result first,
then the one on the visit ledger. A visit whose own potassium is at or above
the treatment threshold leaves out the held classes, and the prescription is
written when that result is in."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.drug_safety.hyperkalemia import note_potassium
from clinosim.simulator.outpatient import _renewal_prescription
from clinosim.types.encounter import Encounter, EncounterType, OrderResult
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

VISIT = datetime(2026, 3, 12, 10, 9)
RESULTED = VISIT + timedelta(hours=2)
CANDESARTAN = HomeMedication(drug_name="Candesartan", dose="8mg", route="PO", frequency="daily")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")


def _k(value: float, at: datetime, flag: str = "") -> OrderResult:
    return OrderResult(result_datetime=at, lab_name="K", value=value, unit="mmol/L", flag=flag)


def _renewing_patient(patient_factory):
    p = patient_factory(patient_id="POP-4873", age=76, chronic_icds=["N18.3", "I10"])
    p.current_medications = [CANDESARTAN, AMLODIPINE]
    return p


def _renew(patient, lab_results):
    encounter = Encounter(
        encounter_id="ENC-OPD-4873",
        patient_id="POP-4873",
        encounter_type=EncounterType.OUTPATIENT,
        attending_physician_id="DR",
    )
    patient.visit_ledger.prescription_supply.clear()
    return _renewal_prescription(
        patient,
        {"prescriptions_renewed": True},
        encounter,
        VISIT,
        lab_results=lab_results,
        country="JP",
        post_discharge=False,
    )


def _drugs(rx) -> list[str]:
    return [item["drug_name"] for item in rx.items]


def test_the_visits_own_high_potassium_holds_the_renewal(patient_factory) -> None:
    rx = _renew(_renewing_patient(patient_factory), [_k(6.2, RESULTED)])
    assert _drugs(rx) == ["Amlodipine"]
    assert rx.issue_datetime >= RESULTED


def test_the_visits_own_potassium_beats_an_older_high_one_on_the_ledger(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    note_potassium(patient, [_k(6.4, VISIT - timedelta(days=20))])
    assert _drugs(_renew(patient, [_k(5.1, RESULTED)])) == ["Candesartan", "Amlodipine"]


def test_a_hemolyzed_own_potassium_is_not_read(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    note_potassium(patient, [_k(4.6, VISIT - timedelta(days=20))])
    assert _drugs(_renew(patient, [_k(7.0, RESULTED, flag="H*")])) == ["Candesartan", "Amlodipine"]


def test_without_an_own_potassium_the_ledger_value_still_holds(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    note_potassium(patient, [_k(6.4, VISIT - timedelta(days=20))])
    assert _drugs(_renew(patient, [])) == ["Amlodipine"]


def test_a_normal_own_potassium_changes_nothing(patient_factory) -> None:
    assert _drugs(_renew(_renewing_patient(patient_factory), [_k(4.4, RESULTED)])) == ["Candesartan", "Amlodipine"]


def test_a_renewal_without_a_potassium_raising_drug_does_not_wait_for_the_potassium(patient_factory) -> None:
    patient = _renewing_patient(patient_factory)
    patient.current_medications = [AMLODIPINE]
    assert _renew(patient, [_k(6.2, RESULTED)]).issue_datetime == VISIT
