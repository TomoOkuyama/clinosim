"""A home metformin the discharge held for a high lactate is a held medication
(Issue #4434).

``discharge_rx._aki_hold`` logs the hold under its own rule id
(``DISCHARGE_LACTATE_HOLD_RULE``; the acute kidney injury hold under
``DISCHARGE_AKI_HOLD_RULE``), and the write-back of the stay reads those rule
ids, not the display text of the reason, to keep the drug on the person as a
held medication of reason ``lactate``. The restart rule of that hold is
``lactate_hold.resume_when`` of ``aki_response.yaml``, read by the follow-up
visit like the one of an acute kidney injury hold.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from clinosim.locale.loader import hold_reason_display
from clinosim.modules._shared import DISCHARGE_AKI_HOLD_RULE, DISCHARGE_LACTATE_HOLD_RULE
from clinosim.modules.disease.discharge_holds import resume_rule
from clinosim.modules.renal.aki_response import load_aki_response_rules
from clinosim.simulator.discharge_rx import _log_discharge_hold
from clinosim.simulator.helpers import _deactivate_to_layer1
from clinosim.types.encounter import Encounter, EncounterType, OrderResult, PrescriptionRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import (
    AKI_HOLD_REASON,
    LACTATE_HOLD_REASON,
    RESUME_WHEN_RENAL_RECOVERED,
    HeldMedication,
    HomeMedication,
    PatientProfile,
)
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

ADMIT = datetime(2025, 3, 3, 9, 0)
DISCHARGE = datetime(2025, 3, 9, 11, 0)
STAY = "ENC-T-4434-1"
METFORMIN = HomeMedication(drug_name="Metformin", dose="500mg", route="PO", frequency="bid")
HCTZ = HomeMedication(drug_name="Hydrochlorothiazide", dose="12.5mg", route="PO", frequency="daily")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")
AMLODIPINE_ITEM = {"drug_name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily", "duration_days": 28}


def _write_back(logged: list[tuple[HomeMedication, str, str]]) -> tuple[PersonRecord, PatientProfile]:
    """The write-back of a stay whose discharge logged ``logged`` (a home drug,
    the reason of ``aki_response.yaml`` and the rule id)."""
    home = [METFORMIN, HCTZ, AMLODIPINE]
    person = PersonRecord(
        person_id="T-4434",
        household_id="HH-T-4434",
        age=68,
        sex="F",
        date_of_birth=date(1957, 1, 1),
        chronic_conditions=["E11.9", "I10"],
        current_medications=list(home),
    )
    patient = PatientProfile(patient_id=person.person_id, age=68, sex="F", current_medications=list(home))
    for med, reason, rule_id in logged:
        _log_discharge_hold(
            patient,
            encounter_id=STAY,
            held_drug_name=med.drug_name,
            held_drug_name_ja=med.drug_name,
            hold_reason=hold_reason_display(reason, "en"),
            hold_reason_ja=hold_reason_display(reason, "ja"),
            timestamp=DISCHARGE,
            rule_id=rule_id,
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
        lab_results=[OrderResult(result_datetime=datetime(2025, 3, 5, 6), lab_name="Creatinine", value=1.0)],
        discharge_prescription=PrescriptionRecord(
            prescription_id="RX-T",
            patient_id=patient.patient_id,
            prescriber_id="PR",
            issue_datetime=ADMIT,
            items=[AMLODIPINE_ITEM],
        ),
        home_medications_at_admission=list(home),
    )
    _deactivate_to_layer1(person, record, "bacterial_pneumonia", patient_cache={(person.person_id, 2025): patient})
    return person, patient


def test_a_lactate_hold_at_discharge_is_written_back_as_a_held_medication() -> None:
    lactate = load_aki_response_rules().lactate_hold.reason
    person, _ = _write_back([(METFORMIN, lactate, DISCHARGE_LACTATE_HOLD_RULE)])
    held = {h.medication.drug_name: h for h in person.held_medications}
    assert sorted(held) == ["Metformin"]
    metformin = held["Metformin"]
    assert (metformin.reason, metformin.hold_date, metformin.encounter_id, metformin.hold_end_date) == (
        LACTATE_HOLD_REASON,
        DISCHARGE.date(),
        STAY,
        None,
    )
    assert metformin.reason_text == hold_reason_display(lactate, "en")
    assert metformin.reason_text_ja == hold_reason_display(lactate, "ja")
    # The restart rule reads the creatinine, so the hold carries its baseline.
    assert metformin.baseline_creatinine is not None


def test_the_selection_reads_the_rule_id_not_the_display_text() -> None:
    """The lactate text logged under the acute kidney injury rule id is an AKI
    hold, and the AKI text logged under the lactate rule id is a lactate hold."""
    rules = load_aki_response_rules()
    person, _ = _write_back(
        [
            (METFORMIN, rules.reason, DISCHARGE_LACTATE_HOLD_RULE),
            (HCTZ, rules.lactate_hold.reason, DISCHARGE_AKI_HOLD_RULE),
        ]
    )
    reasons = {h.medication.drug_name: h.reason for h in person.held_medications}
    assert reasons == {"Metformin": LACTATE_HOLD_REASON, "Hydrochlorothiazide": AKI_HOLD_REASON}


def test_a_hold_logged_under_neither_rule_is_not_written_back() -> None:
    lactate = load_aki_response_rules().lactate_hold.reason
    person, _ = _write_back([(METFORMIN, lactate, "discharge-medication-hold")])
    assert person.held_medications == []


def test_the_lactate_hold_follows_its_restart_rule() -> None:
    hold = HeldMedication(
        medication=METFORMIN,
        hold_date=DISCHARGE.date(),
        encounter_id=STAY,
        reason=LACTATE_HOLD_REASON,
    )
    rule = resume_rule(hold)
    assert rule is not None and rule.when == load_aki_response_rules().lactate_hold.resume_when
    assert rule.when == RESUME_WHEN_RENAL_RECOVERED


def test_a_recovered_creatinine_at_the_visit_restarts_the_metformin(patient_factory) -> None:
    from clinosim.simulator.outpatient import _renewal_prescription

    visit = datetime(2025, 3, 23, 10)
    patient = patient_factory(
        patient_id="POP-4434", age=68, date_of_birth=date(1957, 1, 1), chronic_icds=["E11.9", "I10"]
    )
    patient.current_medications = [AMLODIPINE]
    patient.held_medications = [
        HeldMedication(
            medication=METFORMIN,
            hold_date=DISCHARGE.date(),
            admission_date=ADMIT.date(),
            encounter_id=STAY,
            reason=LACTATE_HOLD_REASON,
            baseline_creatinine=0.9,
        )
    ]
    enc = Encounter(encounter_id="E", patient_id=patient.patient_id, encounter_type=EncounterType.OUTPATIENT)
    rx = _renewal_prescription(
        patient,
        {"labs": ["Creatinine"]},
        enc,
        visit,
        lab_results=[OrderResult(result_datetime=visit, lab_name="Creatinine", value=0.9)],
        country="US",
        post_discharge=True,
    )
    assert rx is not None and [it["drug_name"] for it in rx.items] == ["Amlodipine", "Metformin"]
    hold = patient.held_medications[0]
    assert (hold.hold_end_date, hold.outcome) == (visit.date(), "resumed")
