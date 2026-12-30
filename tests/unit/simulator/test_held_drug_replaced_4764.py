"""A held home medication is not restarted beside a drug that must not be combined with it (Issue #4764).

An ARB held for acute kidney injury and an ACE inhibitor started by a later stay must not end up on the list
together: the visit ends the hold as ``replaced``, the discharge does not start the ACE inhibitor before the
kidneys have recovered, and a discharge that does start it ends the hold.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from clinosim.modules.document.narrative.renderers.section_builders.outpatient_soap import _is_replaced_by
from clinosim.modules.output.fhir_r4.medications.held_statement import _build_held_medication_statement
from clinosim.simulator.held_replacement import replacing_verdict, waiting_hold
from clinosim.simulator.helpers import _note_held_medications
from clinosim.simulator.outpatient import _renewal_prescription
from clinosim.types.encounter import Encounter, EncounterType, OrderResult, PrescriptionRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import RENAL_HOLD_REASON, HeldMedication, HomeMedication, PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

VISIT = datetime(2025, 2, 20, 10)
CANDESARTAN = HomeMedication(drug_name="Candesartan", dose="8mg", route="PO", frequency="daily")
ENALAPRIL = HomeMedication(drug_name="Enalapril", dose="5mg", route="PO", frequency="daily")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")


def _hold(reason: str = "acute_kidney_injury") -> HeldMedication:
    return HeldMedication(
        medication=CANDESARTAN,
        hold_date=date(2025, 1, 17),
        admission_date=date(2025, 1, 10),
        encounter_id="ENC-T-4764-1",
        reason=reason,
        baseline_creatinine=1.0,
    )


def _creatinine(value: float) -> OrderResult:
    return OrderResult(result_datetime=VISIT, lab_name="Creatinine", value=value)


@pytest.mark.parametrize("reason", ["acute_kidney_injury", RENAL_HOLD_REASON])
@pytest.mark.parametrize("current", [ENALAPRIL, AMLODIPINE])
def test_a_visit_does_not_restart_the_other_drug_of_an_exclusive_pair(patient_factory, reason, current) -> None:
    patient = patient_factory(patient_id="POP-4764", age=70, chronic_icds=["I10"])
    patient.current_medications = [current]
    patient.held_medications = [_hold(reason)]
    enc = Encounter(
        encounter_id="ENC-OPD-4764",
        patient_id=patient.patient_id,
        encounter_type=EncounterType.OUTPATIENT,
        attending_physician_id="DR",
    )
    rx = _renewal_prescription(
        patient, {"labs": ["Creatinine"]}, enc, VISIT,
        lab_results=[_creatinine(1.0)], country="US", post_discharge=True,
    )  # fmt: skip
    hold = patient.held_medications[0]
    names = [m.drug_name for m in patient.current_medications]
    if current is ENALAPRIL:
        assert names == ["Enalapril"] and rx is None
        assert (hold.hold_end_date, hold.outcome) == (VISIT.date(), "replaced")
        assert [(e.candidate_drug, e.verdict.rule_id) for e in patient.safety_skip_log] == [
            ("Candesartan", "acei-plus-arb")
        ]
        statement = _build_held_medication_statement(hold, patient.patient_id, "US")
        assert statement["status"] == "stopped"
        assert statement["effectivePeriod"] == {"start": "2025-01-17", "end": VISIT.date().isoformat()}
        # Records share the hold object, as for a resumed one: what is read as of a day before the decision
        # still states the hold as open.
        earlier = _build_held_medication_statement(hold, patient.patient_id, "US", snapshot_date="2025-02-01")
        assert earlier["status"] == "on-hold" and "end" not in earlier["effectivePeriod"]
        assert not _is_replaced_by(hold, datetime(2025, 2, 1))
    else:
        assert names == ["Amlodipine", "Candesartan"] and hold.outcome == "resumed"


def test_a_bounded_course_replaces_nothing() -> None:
    course = HomeMedication(drug_name="Enalapril", course_end="2025-03-01")
    assert replacing_verdict("Candesartan", [course]) is None
    assert replacing_verdict("Candesartan", [ENALAPRIL]) is not None


@pytest.mark.parametrize(("creatinine", "waits"), [(1.8, True), (None, True), (1.1, False)])
def test_the_other_drug_waits_for_the_same_renal_recovery(creatinine, waits) -> None:
    assert (waiting_hold("Enalapril", [_hold()], [AMLODIPINE], creatinine) is not None) is waits
    # A drug of no exclusive pair with the held one, and a drug already taken, do not wait.
    assert waiting_hold("Amlodipine", [_hold()], [], creatinine) is None
    assert waiting_hold("Enalapril", [_hold()], [ENALAPRIL], creatinine) is None
    # The held drug itself waits too, with no pair to log.
    held = waiting_hold("Candesartan", [_hold()], [], creatinine)
    assert (held is not None and held[1] is None) is waits


def test_a_discharge_that_starts_the_other_drug_ends_the_hold() -> None:
    discharge = datetime(2025, 2, 1, 11)
    person = PersonRecord(
        person_id="T-4764",
        household_id="HH-T-4764",
        age=70,
        sex="M",
        date_of_birth=date(1955, 1, 1),
        family_name="Test",
        given_name="Patient",
        current_medications=[ENALAPRIL],
    )
    person.held_medications = [_hold()]
    patient = PatientProfile(patient_id="T-4764", age=70, sex="M", current_medications=[ENALAPRIL])
    record = CIFPatientRecord(
        patient=patient,
        encounters=[
            Encounter(
                encounter_id="ENC-T-4764-2",
                patient_id="T-4764",
                encounter_type=EncounterType.INPATIENT,
                admission_datetime=datetime(2025, 1, 25, 9),
                discharge_datetime=discharge,
            )
        ],
        discharge_prescription=PrescriptionRecord(
            prescription_id="RX-T",
            patient_id="T-4764",
            prescriber_id="PR",
            issue_datetime=discharge,
            items=[{"drug_name": "Enalapril"}],
        ),
        home_medications_at_admission=[],
    )
    _note_held_medications(person, record, "bacterial_pneumonia")
    (hold,) = person.held_medications
    assert (hold.hold_end_date, hold.outcome) == (discharge.date(), "replaced")
    assert [e.candidate_drug for e in patient.safety_skip_log] == ["Candesartan"]
