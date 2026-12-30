"""A home medication held at discharge for acute kidney injury restarts at
the creatinine recheck that shows recovery (Issue #4350).

The write-back of the stay records the AKI protocol's holds (metformin, ACE
inhibitors, ARBs, NSAIDs) and the AKI course's discharge holds of a home
medication with the baseline the AKI definition reads: the patient's usual
creatinine (Issue #4433). The post-discharge visit, the recheck the discharge instruction
announces, and every visit that renews prescriptions re-evaluate them: a drug
whose rule is ``renal_recovered`` restarts with its home regimen when the
visit's creatinine is below 1.5 times that baseline and the discharge's renal
hold rule does not withhold it at the visit's renal function; the visit then
renews the prescription. A visit without a creatinine keeps the hold; an NSAID
stays stopped.
"""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pytest

from clinosim.locale.loader import hold_reason_display
from clinosim.modules._shared import DISCHARGE_AKI_HOLD_RULE
from clinosim.modules.physiology.engine import baseline_creatinine
from clinosim.modules.renal.aki_response import load_aki_response_rules
from clinosim.simulator.discharge_rx import _log_discharge_hold
from clinosim.simulator.helpers import _deactivate_to_layer1
from clinosim.types.encounter import Encounter, EncounterType, OrderResult, PrescriptionRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import AKI_HOLD_REASON, HeldMedication, HomeMedication, PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

ADMIT = datetime(2025, 1, 10, 9, 0)
DISCHARGE = datetime(2025, 1, 17, 11, 0)
STAY = "ENC-T-4350-1"
METFORMIN = HomeMedication(drug_name="Metformin", dose="500mg", route="PO", frequency="bid")
CANDESARTAN = HomeMedication(drug_name="Candesartan", dose="8mg", route="PO", frequency="daily")
IBUPROFEN = HomeMedication(drug_name="Ibuprofen", dose="200mg", route="PO", frequency="tid")
HCTZ = HomeMedication(drug_name="Hydrochlorothiazide", dose="12.5mg", route="PO", frequency="daily")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")
AMLODIPINE_ITEM = {"drug_name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily", "duration_days": 28}


def _person(home: list[HomeMedication]) -> PersonRecord:
    return PersonRecord(
        person_id="T-4350",
        household_id="HH-T-4350",
        age=70,
        sex="M",
        date_of_birth=date(1955, 1, 1),
        family_name="Test",
        given_name="Patient",
        chronic_conditions=["E11.9", "I10"],
        current_medications=list(home),
    )


def _creatinine(day: int, value: float) -> OrderResult:
    return OrderResult(result_datetime=datetime(2025, 1, day, 6), lab_name="Creatinine", value=value)


def _write_back(
    person: PersonRecord,
    disease_id: str,
    home: list[HomeMedication],
    log_aki: list,
    patient: PatientProfile | None = None,
) -> PatientProfile:
    """The stay's write-back to ``person`` (creatinine 3.1, 1.9, 1.4 mg/dL);
    ``patient`` is the stay's profile (default: one of the person's age and
    sex with the default physiological profile)."""
    if patient is None:
        patient = PatientProfile(
            patient_id=person.person_id, age=person.age, sex=person.sex, current_medications=list(home)
        )
    reason = load_aki_response_rules().reason
    for med in log_aki:
        _log_discharge_hold(
            patient,
            encounter_id=STAY,
            held_drug_name=med.drug_name,
            held_drug_name_ja=med.drug_name,
            hold_reason=hold_reason_display(reason, "en"),
            hold_reason_ja=hold_reason_display(reason, "ja"),
            timestamp=DISCHARGE,
            rule_id=DISCHARGE_AKI_HOLD_RULE,
        )
    record = CIFPatientRecord(
        patient=patient,
        encounters=[
            Encounter(
                encounter_id=STAY,
                patient_id=patient.patient_id,
                encounter_type=EncounterType.INPATIENT,
                admission_datetime=ADMIT,
                discharge_datetime=DISCHARGE,
            )
        ],
        lab_results=[_creatinine(10, 3.1), _creatinine(13, 1.9), _creatinine(16, 1.4)],
        discharge_prescription=PrescriptionRecord(
            prescription_id="RX-T",
            patient_id=patient.patient_id,
            prescriber_id="PR",
            issue_datetime=ADMIT,
            items=[AMLODIPINE_ITEM],
        ),
        home_medications_at_admission=list(home),
    )
    _deactivate_to_layer1(person, record, disease_id, patient_cache={(person.person_id, 2025): patient})
    return patient


def test_the_aki_protocol_holds_carry_the_baseline_creatinine() -> None:
    home = [METFORMIN, CANDESARTAN, IBUPROFEN, AMLODIPINE]
    person = _person(home)
    patient = _write_back(person, "acute_kidney_injury", home, [])
    held = {h.medication.drug_name: h for h in person.held_medications}
    assert sorted(held) == ["Candesartan", "Ibuprofen", "Metformin"]
    assert {h.reason for h in held.values()} == {"acute_kidney_injury"}
    # The patient's usual creatinine (Issue #4433), not the stay's lowest
    # (1.4); the NSAID is never restarted and needs none.
    usual = baseline_creatinine(patient)
    assert usual is not None and usual != 1.4
    assert (held["Metformin"].baseline_creatinine, held["Candesartan"].baseline_creatinine) == (usual, usual)
    assert held["Ibuprofen"].baseline_creatinine is None


def test_an_aki_course_discharge_hold_is_recorded_as_a_held_medication() -> None:
    home = [HCTZ, IBUPROFEN, AMLODIPINE]
    person = _person(home)
    patient = _write_back(person, "bacterial_pneumonia", home, [HCTZ, IBUPROFEN])
    held = {h.medication.drug_name: h for h in person.held_medications}
    assert sorted(held) == ["Hydrochlorothiazide", "Ibuprofen"]
    hctz = held["Hydrochlorothiazide"]
    assert (hctz.reason, hctz.hold_date, hctz.admission_date, hctz.encounter_id) == (
        AKI_HOLD_REASON,
        DISCHARGE.date(),
        ADMIT.date(),
        STAY,
    )
    assert hctz.reason_text == "acute kidney injury (nephrotoxic or renally cleared drug held, KDIGO 2012)"
    assert hctz.reason_text_ja == "急性腎障害 (腎毒性または腎排泄性の薬剤、KDIGO 2012)"
    assert hctz.baseline_creatinine == baseline_creatinine(patient)
    assert held["Ibuprofen"].baseline_creatinine is None


# --- the recheck visit ---------------------------------------------------------

VISIT = datetime(2025, 1, 31, 10)


def _held_patient(patient_factory) -> PatientProfile:
    p = patient_factory(patient_id="POP-4350", age=70, date_of_birth=date(1955, 1, 1), chronic_icds=["E11.9", "I10"])
    p.current_medications = [AMLODIPINE]
    p.held_medications = [
        HeldMedication(
            medication=med,
            hold_date=DISCHARGE.date(),
            admission_date=ADMIT.date(),
            encounter_id=STAY,
            reason="acute_kidney_injury",
            baseline_creatinine=None if med is IBUPROFEN else 1.4,
        )
        for med in (METFORMIN, CANDESARTAN, IBUPROFEN)
    ]
    return p


def _visit(patient: PatientProfile, creatinine: float | None, *, post_discharge: bool, spec=None):
    from clinosim.simulator.outpatient import _renewal_prescription

    enc = Encounter(
        encounter_id="ENC-OPD-4350",
        patient_id=patient.patient_id,
        encounter_type=EncounterType.OUTPATIENT,
        attending_physician_id="DR",
    )
    results = (
        [] if creatinine is None else [OrderResult(result_datetime=VISIT, lab_name="Creatinine", value=creatinine)]
    )
    rx = _renewal_prescription(
        patient,
        spec if spec is not None else {"labs": ["Creatinine"]},
        enc,
        VISIT,
        lab_results=results,
        country="US",
        post_discharge=post_discharge,
    )
    return [it["drug_name"] for it in rx.items] if rx else None


def _states(patient: PatientProfile) -> dict[str, tuple]:
    return {
        h.medication.drug_name: (h.hold_end_date, h.outcome, h.resumed_creatinine) for h in patient.held_medications
    }


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_post_discharge_recheck_restarts_on_recovery_and_renews(patient_factory, country: str) -> None:
    from clinosim.simulator.outpatient import _renewal_prescription

    patient = _held_patient(patient_factory)
    enc = Encounter(encounter_id="E", patient_id=patient.patient_id, encounter_type=EncounterType.OUTPATIENT)
    rx = _renewal_prescription(
        patient,
        {"labs": ["Creatinine"]},
        enc,
        VISIT,
        lab_results=[OrderResult(result_datetime=VISIT, lab_name="Creatinine", value=1.1)],
        country=country,
        post_discharge=True,
    )
    assert rx is not None
    assert [it["drug_name"] for it in rx.items] == ["Amlodipine", "Metformin", "Candesartan"]
    assert _states(patient) == {
        "Metformin": (VISIT.date(), "resumed", 1.1),
        "Candesartan": (VISIT.date(), "resumed", 1.1),
        "Ibuprofen": (None, "", None),
    }
    assert patient.current_medications[1:] == [METFORMIN, CANDESARTAN]


def test_a_creatinine_still_meeting_the_aki_definition_keeps_the_hold(patient_factory) -> None:
    patient = _held_patient(patient_factory)
    # 2.1 mg/dL is 1.5 times the stay's lowest (1.4): still AKI; nothing restarts, so no prescription.
    assert _visit(patient, 2.1, post_discharge=True) is None
    assert all(h.hold_end_date is None for h in patient.held_medications)


def test_a_visit_without_a_creatinine_keeps_the_hold(patient_factory) -> None:
    patient = _held_patient(patient_factory)
    assert _visit(patient, None, post_discharge=True) is None
    assert _visit(patient, None, post_discharge=False, spec={"prescriptions_renewed": True}) == ["Amlodipine"]
    assert all(h.hold_end_date is None for h in patient.held_medications)


def test_the_discharge_renal_hold_rule_still_applies(patient_factory) -> None:
    """Recovered from the AKI against a high baseline (3.0 mg/dL; 3.0 is below
    1.5 times it), but at 70 years a creatinine of 3.0 mg/dL gives an eGFR
    below the metformin label's limit of 30 mL/min/1.73 m2: the discharge's
    renal hold rule (``drug_safety.renal_list_hold``, Issues #4394, #4548)
    still withholds metformin, so its hold stays; the ARB, which the
    label does not withhold at that clearance, restarts."""
    patient = _held_patient(patient_factory)
    for hold in patient.held_medications:
        if hold.baseline_creatinine is not None:
            hold.baseline_creatinine = 3.0
    assert _visit(patient, 3.0, post_discharge=True) == ["Amlodipine", "Candesartan"]
    states = _states(patient)
    assert states["Metformin"] == (None, "", None)
    assert states["Candesartan"] == (VISIT.date(), "resumed", 3.0)


def test_a_chronic_follow_up_that_renews_restarts_too(patient_factory) -> None:
    patient = _held_patient(patient_factory)
    names = _visit(patient, 1.0, post_discharge=False, spec={"prescriptions_renewed": True})
    assert names == ["Amlodipine", "Metformin", "Candesartan"]


def test_a_visit_that_neither_renews_nor_follows_a_discharge_does_not_restart(patient_factory) -> None:
    patient = _held_patient(patient_factory)
    assert _visit(patient, 1.0, post_discharge=False) is None
    assert all(h.hold_end_date is None for h in patient.held_medications)


def test_the_recheck_draws_nothing(patient_factory) -> None:
    from clinosim.locale.loader import load_chronic_followup
    from clinosim.modules.staff.engine import StaffRoster
    from clinosim.simulator.outpatient import _simulate_outpatient_visit

    def end_state(held: bool) -> object:
        rng = np.random.default_rng(7)
        patient = _held_patient(patient_factory)
        if not held:
            patient.held_medications = []
        _simulate_outpatient_visit(
            patient=patient,
            visit_type="post_discharge",
            visit_date=VISIT,
            roster=StaffRoster(),
            rng=rng,
            followup_spec={**load_chronic_followup()["_post_discharge"], "labs": ["Creatinine"]},
            post_discharge_disease="acute_kidney_injury",
            country="US",
        )
        return rng.bit_generator.state

    assert end_state(True) == end_state(False)
