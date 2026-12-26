"""The take-home drug of a smoking-cessation visit (Issue #4692)."""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.codes.hl7_encounter import DischargeDisposition
from clinosim.locale.free_text import localize_drug_name
from clinosim.modules import drug_safety
from clinosim.simulator.outpatient import _protocol_visit_prescription
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit


def _items(i: int, country: str, day: datetime = datetime(2024, 3, 4, 10, 0), **spec) -> list[dict]:
    patient = PatientProfile(patient_id=f"PT-{i}", age=45, sex="M")
    enc = Encounter(encounter_id=f"ENC-4692-{i}", patient_id=patient.patient_id)
    enc.encounter_type = EncounterType.OUTPATIENT
    enc.admission_datetime = day
    enc.discharge_datetime = day
    enc.discharge_disposition = DischargeDisposition.HOME
    rx = _protocol_visit_prescription(patient, spec, enc, "smoking_cessation", country)
    return rx.items if rx else []


def test_one_of_the_patch_and_varenicline_is_written_at_the_weights() -> None:
    n = 4000
    drugs = [[item["drug_name"] for item in _items(i, "US")] for i in range(n)]
    assert all(len(d) == 1 for d in drugs)
    patch = sum(d == ["Nicotine patch"] for d in drugs)
    assert sum(d == ["Varenicline"] for d in drugs) == n - patch
    assert abs(patch / n - 0.68) < 0.02


def test_the_dose_route_and_course_of_each_country() -> None:
    for country, patch_dose in (("US", "21 mg"), ("JP", "52.5 mg")):
        by_drug = {}
        for i in range(60):
            for item in _items(i, country, datetime(2026, 3, 2, 10, 0)):
                by_drug[item["drug_name"]] = (item["dose"], item["route"], item["frequency"], item["duration_days"])
        assert by_drug == {
            "Nicotine patch": (patch_dose, "transdermal", "daily", 28),
            "Varenicline": ("1 mg", "PO", "BID", 84),
        }


def test_japan_writes_no_varenicline_while_it_could_not_be_supplied() -> None:
    for day in (datetime(2021, 6, 1, 10, 0), datetime(2024, 3, 4, 10, 0), datetime(2025, 10, 29, 10, 0)):
        assert {_items(i, "JP", day)[0]["drug_name"] for i in range(100)} == {"Nicotine patch"}
        assert any(_items(i, "US", day)[0]["drug_name"] == "Varenicline" for i in range(100))
    for day in (datetime(2021, 5, 31, 10, 0), datetime(2025, 10, 30, 10, 0)):
        assert any(_items(i, "JP", day)[0]["drug_name"] == "Varenicline" for i in range(100))


def test_a_return_visit_writes_no_prescription() -> None:
    assert not any(_items(i, "US", return_visit=True) for i in range(20))


@pytest.mark.parametrize(
    ("written", "ingredient", "japanese"),
    [
        ("Nicotine patch", "nicotine", "ニコチン"),
        ("ニコチネルTTS", "nicotine", "ニコチン"),
        ("Varenicline", "varenicline", "バレニクリン"),
        ("Chantix", "varenicline", "バレニクリン"),
        ("チャンピックス", "varenicline", "バレニクリン"),
    ],
)
def test_the_spellings_resolve_to_the_catalog(written: str, ingredient: str, japanese: str) -> None:
    assert str(drug_safety.canonical_name(written)).lower() == ingredient
    assert japanese in localize_drug_name(written, "ja")
