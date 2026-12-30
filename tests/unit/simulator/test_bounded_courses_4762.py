"""Issue #4762: a discharge course with a stated end is not carried as a chronic home medication.

``course: acute`` on a ``discharge_oral`` entry states that the prescription is a bounded course
whatever its length; the 1 to 14 day rule is only the fallback for an entry that says nothing.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from clinosim.locale.loader import load_demographics
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.prescription_supersede import prescription_closures
from clinosim.modules.patient.activator import activate_patient
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.simulator.helpers import is_finite_course
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _items(disease_id: str, country: str, seed: int = 0) -> dict[str, dict]:
    person = PersonRecord(
        person_id=f"P-4762-{disease_id}",
        household_id="H",
        sex="F",
        age=64,
        date_of_birth=date(1961, 1, 1),
        chronic_conditions=[],
    )
    patient = activate_patient(
        person, np.random.default_rng(seed), load_demographics("JP" if country == "japan" else "US"), as_of_year=2025
    )
    rx = build_discharge_rx(
        patient=patient,
        disease_id=disease_id,
        protocol=load_disease_protocol(disease_id),
        prescriber_id="md",
        admission_datetime=datetime(2025, 11, 1, 9, 0),
        country_key=country,
        encounter_id="enc-4762",
        rng=np.random.default_rng(seed),
    )
    return {it["drug_name"]: it for it in rx.items}


def test_a_course_states_its_end_whatever_its_length() -> None:
    assert is_finite_course({"drug_name": "Aspirin", "duration_days": 35, "course": "acute"})
    assert not is_finite_course({"drug_name": "Aspirin", "duration_days": 35})
    # A course with no stated duration has no end to state: it stays indefinite.
    assert not is_finite_course({"drug_name": "Aspirin", "course": "acute"})
    # The fallback for an entry that says nothing is unchanged.
    assert is_finite_course({"drug_name": "Cefalexin", "duration_days": 7})


def test_knee_arthroplasty_aspirin_prophylaxis_is_a_35_day_bounded_course() -> None:
    items = _items("elective_knee_arthroplasty", "us")
    aspirin = items["Aspirin"]
    # The first prescription is one normal supply (30 days); the course is 35.
    assert (aspirin["duration_days"], aspirin["course_days"]) == (30, 35)
    assert is_finite_course(aspirin)
    # The post-operative acetaminophen is a 28-day bounded course too.
    assert is_finite_course(items["Acetaminophen"])


@pytest.mark.parametrize(
    ("disease_id", "country", "drug_ids"),
    [
        ("gi_bleeding", "us", ["pantoprazole", "ferrous_sulfate"]),
        ("gi_bleeding", "japan", ["omeprazole", "ferrous_fumarate"]),
        ("hip_fracture", "us", ["enoxaparin"]),
        ("deep_vein_thrombosis", "us", ["rivaroxaban"]),
        ("deep_vein_thrombosis", "japan", ["edoxaban"]),
    ],
)
def test_bounded_courses_longer_than_14_days_are_not_carried(
    disease_id: str, country: str, drug_ids: list[str]
) -> None:
    protocol = load_disease_protocol(disease_id)
    entries = {e["drug_id"]: e for e in protocol.drugs["discharge_oral"][country]}
    for drug_id in drug_ids:
        assert entries[drug_id]["course"] == "acute", drug_id
        assert entries[drug_id]["duration_days"] > 14
        assert is_finite_course(entries[drug_id]), drug_id


def test_a_long_term_secondary_prevention_set_is_still_carried() -> None:
    items = _items("acute_mi", "us")
    long_term = [it for it in items.values() if it["duration_days"] == 365 and "DAPT" not in it.get("note", "")]
    assert {it["drug_name"] for it in long_term} >= {"Aspirin", "Atorvastatin"}
    assert not any(is_finite_course(it) or it.get("course") for it in long_term if it["drug_name"] != "Ticagrelor")
    # The 12-month DAPT of the entry's own note ends with its 365 days.
    assert is_finite_course(items["Ticagrelor"])


def test_pulmonary_embolism_anticoagulant_is_the_3_month_treatment_phase() -> None:
    protocol = load_disease_protocol("pulmonary_embolism")
    for country in ("japan", "us"):
        for entry in protocol.drugs["discharge_oral"][country]:
            assert entry["duration_days"] == 90
            assert entry["course"] == "acute"
            assert is_finite_course(entry)


def test_the_loading_dose_text_is_only_on_the_first_prescription() -> None:
    entries = {e["drug_id"]: e for e in load_disease_protocol("pulmonary_embolism").drugs["discharge_oral"]["us"]}
    apixaban = entries["apixaban"]
    assert "after 7 days" not in apixaban["dose"]
    assert "10mg" in apixaban["instruction"]["en"]
    assert "10mg" in apixaban["instruction"]["ja"]
    # The discharge item carries the instruction; a home medication (what a renewal copies) has no such field.
    item = _items("pulmonary_embolism", "us", seed=3)
    for it in item.values():
        assert "after 7 days" not in it["dose"]


def test_a_bounded_course_is_completed_at_the_end_of_its_supply_and_never_renewed() -> None:
    def record(enc: str, issued: str, items: list[dict]) -> dict:
        return {
            "patient": {"patient_id": "P1"},
            "encounters": [{"encounter_id": enc, "encounter_type": "inpatient", "discharge_datetime": issued}],
            "discharge_prescription": {"issue_datetime": issued, "items": items},
        }

    aspirin = {"drug_name": "Aspirin", "duration_days": 35, "course": "acute"}
    closures = prescription_closures([record("E1", "2025-11-03", [aspirin])], date(2026, 6, 30))
    assert closures[("E1", 1)] == {"status": "completed", "end_date": "2025-12-08"}


# --- the drug is visible while the course runs (Issue #4762) ---------------------------------------


def _carried_after_stay(discharge: date, item: dict):
    """The home medications the person carries after a stay that ended on ``discharge`` with ``item``."""
    from types import SimpleNamespace

    from clinosim.simulator.helpers import _deactivate_to_layer1
    from clinosim.types.encounter import PrescriptionRecord

    person = PersonRecord(
        person_id="P-4762-vis",
        household_id="H",
        sex="F",
        age=64,
        date_of_birth=date(1961, 1, 1),
        chronic_conditions=[],
    )
    enc = SimpleNamespace(
        encounter_id="E1",
        admission_datetime=datetime.combine(discharge, datetime.min.time()) - timedelta(days=3),
        discharge_datetime=datetime.combine(discharge, datetime.min.time()),
    )
    record = SimpleNamespace(
        encounters=[enc],
        discharge_prescription=PrescriptionRecord(
            prescription_id="RX", prescriber_id="md", issue_datetime=enc.discharge_datetime, items=[item]
        ),
        clinical_diagnosis=SimpleNamespace(discharge_diagnosis_code=""),
        physiological_states=[],
        deceased=False,
        is_readmission=False,
        icu_transferred=False,
        home_medications_at_admission=[],
        encounter_type="inpatient",
    )
    try:
        _deactivate_to_layer1(person, record, "pulmonary_embolism", patient_cache={})
    except Exception:  # noqa: BLE001 - the carry runs before the later summary steps
        pass
    return person


def test_a_bounded_course_is_a_home_medication_inside_its_window_and_not_after() -> None:
    from clinosim.modules.patient.medication_timeline import expire_ended_courses

    item = {
        "drug_name": "Apixaban",
        "dose": "5mg PO BID",
        "route": "PO",
        "frequency": "bid",
        "duration_days": 90,
        "course": "acute",
    }
    person = _carried_after_stay(date(2025, 10, 1), item)
    assert [m.drug_name for m in person.current_medications] == ["Apixaban"]
    assert person.current_medications[0].course_end == "2025-12-30"

    day30 = SimpleNamespace_patient(person.current_medications)
    expire_ended_courses(day30, datetime(2025, 10, 31, 9))
    assert [m.drug_name for m in day30.current_medications] == ["Apixaban"]
    day100 = SimpleNamespace_patient(person.current_medications)
    expire_ended_courses(day100, datetime(2026, 1, 9, 9))
    assert day100.current_medications == []


def SimpleNamespace_patient(meds):  # noqa: N802 - a small stand-in for the profile
    from types import SimpleNamespace

    return SimpleNamespace(current_medications=list(meds), visit_ledger=None)


def test_medications_at_encounter_reads_the_window() -> None:
    from clinosim.modules.patient.medication_timeline import medications_at_encounter
    from clinosim.types.patient import HomeMedication

    med = HomeMedication(drug_name="Apixaban", course_end="2025-12-30")
    assert [
        m.drug_name for m in medications_at_encounter(SimpleNamespace_patient([med]), datetime(2025, 10, 31, 9))
    ] == ["Apixaban"]
    assert medications_at_encounter(SimpleNamespace_patient([med]), datetime(2026, 1, 9, 9)) == []


def _renew_at(visit: datetime, course_end: str, patient_factory) -> list[dict]:
    from clinosim.simulator.outpatient import _renewal_prescription
    from clinosim.types.encounter import Encounter, EncounterType
    from clinosim.types.patient import HomeMedication

    p = patient_factory(patient_id="POP-4762", age=60, chronic_icds=["I10"])
    dapt = HomeMedication(drug_name="Clopidogrel", dose="75mg", route="PO", frequency="daily", course_end=course_end)
    p.current_medications = [dapt, HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")]
    enc = Encounter(
        encounter_id="ENC-OPD-4762",
        patient_id="POP-4762",
        encounter_type=EncounterType.OUTPATIENT,
        attending_physician_id="DR",
    )
    rx = _renewal_prescription(
        p, {"prescriptions_renewed": True}, enc, visit, lab_results=[], country="JP", post_discharge=False
    )
    return [it for it in rx.items if it["drug_name"] == "Clopidogrel"]


def test_a_visit_inside_a_12_month_course_renews_it_with_a_supply_that_ends_by_the_course_end(patient_factory) -> None:
    # Discharged 2025-07-01 for 365 days: the course ends 2026-07-01. A visit in month 4 renews one
    # normal supply (30 days); a visit 10 days before the end renews only the 10 days left.
    month4 = _renew_at(datetime(2025, 11, 1, 9), "2026-07-01", patient_factory)
    assert [(it["duration_days"], it["course"], it["course_end"]) for it in month4] == [(30, "acute", "2026-07-01")]
    last = _renew_at(datetime(2026, 6, 21, 9), "2026-07-01", patient_factory)
    assert [it["duration_days"] for it in last] == [10]


def test_a_visit_after_the_course_end_does_not_renew_it(patient_factory) -> None:
    from clinosim.modules.patient.medication_timeline import expire_ended_courses  # noqa: F401

    assert _renew_at(datetime(2026, 8, 1, 9), "2026-07-01", patient_factory) == []


def test_a_bounded_course_longer_than_a_supply_is_dispensed_one_supply_at_a_time() -> None:
    items = _items("acute_mi", "us")
    assert (items["Ticagrelor"]["duration_days"], items["Ticagrelor"]["course_days"]) == (30, 365)
    carried = _carried_after_stay(date(2025, 7, 1), items["Ticagrelor"])
    assert carried.current_medications[0].course_end == "2026-07-01"


def test_a_continued_bounded_course_keeps_its_original_end() -> None:
    item = {"drug_name": "Apixaban", "duration_days": 60, "course": "acute", "course_end": "2025-12-30"}
    person = _carried_after_stay(date(2025, 11, 5), item)
    assert person.current_medications[0].course_end == "2025-12-30"
