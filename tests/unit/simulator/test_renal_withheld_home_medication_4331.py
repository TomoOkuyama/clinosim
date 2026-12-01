"""A home medication the discharge prescription withheld for renal function
stays held until a prescription carries it again (Issue #4331).

The discharge left a JP home warfarin off at a creatinine clearance of
8 mL/min (the insert's renal contraindication, ``discharge-renal-withhold``)
and a home candesartan for renal function impairment (the renal hold list),
but the next visit renewed both: the withheld drug left the record without a
trace and the next year's profile derived it again from the chronic
conditions. The write-back of the stay now records such a drug as a held
medication with the reason ``renal`` and the logged reason text, the same
record as a protocol hold (Issue #4243), so the yearly profile leaves it out
(Issue #4288) and no visit renews it. The hold ends when a prescription
carries the drug because the renal rule no longer withholds it: a later
discharge prescription (outcome ``prescribed``), or an outpatient renewal
that re-evaluates the rule with the visit's own creatinine (outcome
``resumed``); a visit without a creatinine keeps the hold.
"""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pytest

from clinosim.locale.i18n import t
from clinosim.locale.loader import load_demographics
from clinosim.modules._shared import DISCHARGE_RENAL_WITHHOLD_RULE
from clinosim.simulator._setup import _activate_cached_person
from clinosim.simulator.discharge_rx import _log_discharge_hold
from clinosim.simulator.helpers import _deactivate_to_layer1
from clinosim.types.encounter import Encounter, EncounterType, OrderResult, PrescriptionRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import RENAL_HOLD_REASON, HeldMedication, HomeMedication, PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

ADMIT = datetime(2025, 12, 31, 9, 0)
DISCHARGE = datetime(2026, 1, 23, 11, 0)
STAY = "ENC-T-4331-1"
WARFARIN = HomeMedication(drug_name="Warfarin", dose="3mg", route="PO", frequency="daily")
CANDESARTAN = HomeMedication(drug_name="Candesartan", dose="8mg", route="PO", frequency="daily")
HCTZ = HomeMedication(drug_name="Hydrochlorothiazide", dose="12.5mg", route="PO", frequency="daily")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")
METFORMIN = HomeMedication(drug_name="Metformin", dose="500mg", route="PO", frequency="bid")
HOME = [WARFARIN, CANDESARTAN, HCTZ, AMLODIPINE]
AMLODIPINE_ITEM = {"drug_name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily", "duration_days": 28}


def _person() -> PersonRecord:
    return PersonRecord(
        person_id="T-4331",
        household_id="HH-T-4331",
        age=80,
        sex="M",
        date_of_birth=date(1945, 6, 1),
        family_name="Test",
        given_name="Patient",
        chronic_conditions=["I48.91", "N18.5", "I10"],
        current_medications=list(HOME),
    )


def _log(patient: PatientProfile, drug: HomeMedication, reason: str, reason_ja: str, rule_id: str) -> None:
    _log_discharge_hold(
        patient,
        encounter_id=STAY,
        held_drug_name=drug.drug_name,
        held_drug_name_ja=drug.drug_name,
        hold_reason=reason,
        hold_reason_ja=reason_ja,
        timestamp=DISCHARGE,
        rule_id=rule_id,
    )


def _discharge_with_renal_holds(person: PersonRecord, *, planned_withheld: str = "") -> PatientProfile:
    """Write back a stay whose discharge withheld the home warfarin at a
    clearance of 8 mL/min, held the home candesartan for renal function and
    the hydrochlorothiazide for acute kidney injury, and prescribed amlodipine."""
    patient = PatientProfile(patient_id=person.person_id, current_medications=list(HOME))
    crcl = (
        t("order_intent.renal_contraindicated_crcl", "en", crcl="8"),
        t("order_intent.renal_contraindicated_crcl", "ja", crcl="8"),
    )
    _log(patient, WARFARIN, *crcl, DISCHARGE_RENAL_WITHHOLD_RULE)
    if planned_withheld:
        _log(patient, HomeMedication(drug_name=planned_withheld), *crcl, DISCHARGE_RENAL_WITHHOLD_RULE)
    renal = (t("order_intent.renal_impairment", "en"), t("order_intent.renal_impairment", "ja"))
    _log(patient, CANDESARTAN, *renal, "discharge-medication-hold")
    _log(patient, HCTZ, "acute kidney injury", "急性腎障害", "discharge-medication-hold")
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
        discharge_prescription=PrescriptionRecord(
            prescription_id="RX-T",
            patient_id=patient.patient_id,
            prescriber_id="PR",
            issue_date=ADMIT,
            items=[AMLODIPINE_ITEM],
        ),
        home_medications_at_admission=list(HOME),
    )
    cache = {(person.person_id, 2025): patient}
    _deactivate_to_layer1(person, record, "copd_exacerbation", patient_cache=cache)
    return patient


def test_a_renal_withhold_is_recorded_as_a_held_medication() -> None:
    person = _person()
    patient = _discharge_with_renal_holds(person, planned_withheld="Edoxaban")
    held = {h.medication.drug_name: h for h in person.held_medications}
    # The hold logged as "acute kidney injury" is not the AKI course's reason
    # (Issue #4350 records that one); a planned drug the patient never took is
    # not a home medication and is not recorded.
    assert sorted(held) == ["Candesartan", "Warfarin"]
    warfarin = held["Warfarin"]
    assert warfarin.medication == WARFARIN
    assert (warfarin.held_on, warfarin.admitted_on, warfarin.encounter_id) == (DISCHARGE.date(), ADMIT.date(), STAY)
    assert (warfarin.reason, warfarin.ended_on, warfarin.outcome) == (RENAL_HOLD_REASON, None, "")
    assert warfarin.reason_text == "renal function impairment (CrCl 8 mL/min, outside the label's use)"
    assert warfarin.reason_text_ja == "腎機能低下 (CCr 8 mL/分、添付文書上の投与対象外)"
    assert (held["Candesartan"].reason, held["Candesartan"].reason_text) == (
        RENAL_HOLD_REASON,
        "renal function impairment",
    )
    # The cached profile shares the record; neither drug is a current medication.
    assert patient.held_medications == person.held_medications
    assert [m.drug_name for m in person.current_medications] == ["Amlodipine"]


def test_the_next_years_profile_does_not_derive_a_renal_withheld_drug() -> None:
    person = _person()
    person.current_medications = []
    demo = load_demographics("JP")
    derived = None
    for i in range(1, 60):
        person.person_id = f"T-4331-{i:03d}"
        profile = _activate_cached_person(person, as_of_year=2026, patient_cache={}, master_seed=42, demo=demo)
        names = [m.drug_name for m in profile.current_medications]
        if "Warfarin" in names:
            derived = profile.current_medications[names.index("Warfarin")]
            break
    assert derived is not None, "no person id derives warfarin"
    person.held_medications = [
        HeldMedication(medication=derived, held_on=DISCHARGE.date(), encounter_id=STAY, reason=RENAL_HOLD_REASON)
    ]
    profile = _activate_cached_person(person, as_of_year=2026, patient_cache={}, master_seed=42, demo=demo)
    assert "Warfarin" not in [m.drug_name for m in profile.current_medications]
    assert person.held_medications[0].ended_on is None


def test_a_later_discharge_prescription_that_carries_the_drug_ends_the_hold() -> None:
    person = _person()
    _discharge_with_renal_holds(person)
    later = PatientProfile(patient_id=person.person_id, current_medications=[AMLODIPINE])
    record = CIFPatientRecord(
        patient=later,
        encounters=[
            Encounter(
                encounter_id="ENC-T-4331-2",
                patient_id=later.patient_id,
                encounter_type=EncounterType.INPATIENT,
                admission_datetime=datetime(2026, 5, 1, 9),
                discharge_datetime=datetime(2026, 5, 6, 11),
            )
        ],
        discharge_prescription=PrescriptionRecord(
            prescription_id="RX-T2",
            patient_id=later.patient_id,
            prescriber_id="PR",
            issue_date=datetime(2026, 5, 1, 9),
            items=[
                AMLODIPINE_ITEM,
                {"drug_name": "Warfarin", "dose": "3mg", "route": "PO", "frequency": "daily", "duration_days": 28},
            ],
        ),
        home_medications_at_admission=[AMLODIPINE],
    )
    _deactivate_to_layer1(person, record, "copd_exacerbation", patient_cache={(person.person_id, 2026): later})
    held = {h.medication.drug_name: h for h in person.held_medications}
    assert (held["Warfarin"].ended_on, held["Warfarin"].outcome) == (date(2026, 5, 6), "prescribed")
    assert held["Candesartan"].ended_on is None


# --- the outpatient renewal -------------------------------------------------

VISIT = datetime(2026, 2, 18, 10)


def _held_patient(patient_factory) -> PatientProfile:
    p = patient_factory(patient_id="POP-4331", age=80, date_of_birth=date(1945, 6, 1), chronic_icds=["I48.91", "I10"])
    p.current_medications = [AMLODIPINE]
    p.held_medications = [
        HeldMedication(
            medication=WARFARIN,
            held_on=DISCHARGE.date(),
            admitted_on=ADMIT.date(),
            encounter_id=STAY,
            reason=RENAL_HOLD_REASON,
        ),
        # Issue #4394: metformin, a renal-list drug with the insert's clearance
        # limit (eGFR below 30); the candesartan inserts give no renal withhold.
        HeldMedication(
            medication=METFORMIN,
            held_on=DISCHARGE.date(),
            admitted_on=ADMIT.date(),
            encounter_id=STAY,
            reason=RENAL_HOLD_REASON,
        ),
    ]
    return p


def _renew(patient: PatientProfile, creatinine: float | None, renal_function: float | None):
    from clinosim.simulator.outpatient import _renewal_prescription
    from clinosim.types.encounter import Encounter

    enc = Encounter(
        encounter_id="ENC-OPD-4331",
        patient_id=patient.patient_id,
        encounter_type=EncounterType.OUTPATIENT,
        attending_physician_id="DR",
    )
    results = (
        [] if creatinine is None else [OrderResult(result_datetime=VISIT, lab_name="Creatinine", value=creatinine)]
    )
    rx = _renewal_prescription(
        patient,
        {"prescriptions_renewed": True},
        enc,
        VISIT,
        lab_results=results,
        renal_function=renal_function,
        country="JP",
        post_discharge=False,
    )
    return [it["drug_name"] for it in rx.items] if rx else []


def test_a_visit_without_a_creatinine_keeps_the_renal_hold(patient_factory) -> None:
    patient = _held_patient(patient_factory)
    assert _renew(patient, None, 0.9) == ["Amlodipine"]
    assert [(h.ended_on, h.outcome) for h in patient.held_medications] == [(None, ""), (None, "")]


def test_a_visit_whose_creatinine_still_withholds_keeps_the_hold(patient_factory) -> None:
    patient = _held_patient(patient_factory)
    # Creatinine 6.0 mg/dL at 80 years: a clearance far below the insert's limit;
    # renal function 0.1 is below the discharge renal hold threshold.
    assert _renew(patient, 6.0, 0.1) == ["Amlodipine"]
    assert all(h.ended_on is None for h in patient.held_medications)
    assert [m.drug_name for m in patient.current_medications] == ["Amlodipine"]


def test_a_visit_whose_renal_function_no_longer_withholds_restarts_the_home_regimen(patient_factory) -> None:
    patient = _held_patient(patient_factory)
    assert _renew(patient, 0.9, 0.8) == ["Amlodipine", "Warfarin", "Metformin"]
    assert [(h.ended_on, h.outcome) for h in patient.held_medications] == [
        (VISIT.date(), "resumed"),
        (VISIT.date(), "resumed"),
    ]
    assert patient.current_medications[1] == WARFARIN


def test_each_renal_rule_is_evaluated_for_its_own_drug(patient_factory, monkeypatch) -> None:
    """A clearance above the warfarin insert's limit (below 15 mL/min) and at
    or below the metformin insert's (below 30, Issue #4394) restarts warfarin
    only, whatever the renal function."""
    monkeypatch.setattr("clinosim.modules.population.encounter_anthropometry.encounter_weight_kg", lambda *a, **k: 60.0)
    patient = _held_patient(patient_factory)
    # (140 - 80) x 60 / (72 x 2.5) = 20 mL/min.
    assert _renew(patient, 2.5, 0.8) == ["Amlodipine", "Warfarin"]
    assert patient.held_medications[1].ended_on is None


def test_the_renal_re_evaluation_draws_nothing(patient_factory) -> None:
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
            visit_type="chronic_followup",
            visit_date=VISIT,
            roster=StaffRoster(),
            rng=rng,
            chronic_code="I10",
            followup_spec=load_chronic_followup().get("I10"),
            country="JP",
        )
        return rng.bit_generator.state

    assert end_state(True) == end_state(False)
