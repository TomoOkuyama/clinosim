"""Aspirin that the yearly profile derives is not put back beside a DOAC the person takes (Issue #4765)."""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.determinism import default_rng
from clinosim.locale.loader import load_demographics
from clinosim.modules import drug_safety
from clinosim.modules.patient.activator import activate_patient
from clinosim.types.patient import HomeMedication
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def test_the_pair_and_its_exception() -> None:
    assert drug_safety.aspirin_beside_doac("Aspirin", ["Edoxaban"]).rule_id == "doac-plus-aspirin"
    assert drug_safety.aspirin_beside_doac("Aspirin", ["Edoxaban", "Clopidogrel"]) is None
    assert drug_safety.aspirin_beside_doac("Aspirin", ["Warfarin"]) is None
    assert drug_safety.aspirin_beside_doac("Atorvastatin", ["Edoxaban"]) is None


def _home_names(person_id: str, taken: list[str]) -> set[str]:
    person = PersonRecord(
        person_id=person_id,
        household_id="HH-1",
        age=72,
        sex="M",
        date_of_birth=date(1954, 1, 1),
        chronic_conditions=["I25"],
        current_medications=[HomeMedication(drug_name=n) for n in taken],
    )
    patient = activate_patient(person, default_rng(0), load_demographics("JP"), master_seed=1)
    return {m.drug_name for m in patient.current_medications}


def test_derived_aspirin_is_left_off_beside_a_doac_and_a_taken_one_stays() -> None:
    person_id = next(f"PT-{i}" for i in range(50) if "Aspirin" in _home_names(f"PT-{i}", []))
    assert "Aspirin" not in _home_names(person_id, ["Edoxaban"])
    assert {"Aspirin", "Edoxaban"} <= _home_names(person_id, ["Edoxaban", "Aspirin"])
