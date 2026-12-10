"""Issue #4762: a discharge course with a stated end is not carried as a chronic home medication.

``course: acute`` on a ``discharge_oral`` entry states that the prescription is a bounded course
whatever its length; the 1 to 14 day rule is only the fallback for an entry that says nothing.
"""

from __future__ import annotations

from datetime import date, datetime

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
        admission_time=datetime(2025, 11, 1, 9, 0),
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
    assert aspirin["duration_days"] == 35
    assert is_finite_course(aspirin)
    # The 28-day acetaminophen is a maintenance-style renewal supply and is still carried.
    assert not is_finite_course(items["Acetaminophen"])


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
    long_term = [it for it in items.values() if it["duration_days"] == 365]
    assert long_term
    assert not any(is_finite_course(it) or it.get("course") for it in long_term)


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
            "discharge_prescription": {"issue_date": issued, "items": items},
        }

    aspirin = {"drug_name": "Aspirin", "duration_days": 35, "course": "acute"}
    closures = prescription_closures([record("E1", "2025-11-03", [aspirin])], date(2026, 6, 30))
    assert closures[("E1", 1)] == {"status": "completed", "end_date": "2025-12-08"}
