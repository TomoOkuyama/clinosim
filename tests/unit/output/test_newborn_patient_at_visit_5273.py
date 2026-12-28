"""A patient born during the run is written with the age and body of each visit (Issues #1759, #5273)."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from clinosim.modules.output.cif_writer import write_cif
from clinosim.modules.population.encounter_anthropometry import encounter_anthropometrics
from clinosim.types.output import CIFDataset, CIFMetadata, CIFPatientRecord, Encounter, PatientProfile

pytestmark = pytest.mark.unit

BORN = date(2023, 8, 4)
NEWBORN = {"age": 0, "height_cm": 50.0, "weight_kg": 3.2, "bmi": 12.8}


def _written(
    tmp_path: Path, at: datetime, *, end: str = "2025-12-31", mother: str = "POP-000054", country: str = "US"
) -> dict[str, Any]:
    """The patient of a one-visit record as ``write_cif`` writes it for a run to ``end``."""
    patient = PatientProfile(patient_id="POP-000301", mother_patient_id=mother, sex="M", date_of_birth=BORN, **NEWBORN)
    visit = Encounter(encounter_id="ENC-1", encounter_type="outpatient", admission_datetime=at)
    dataset = CIFDataset(
        metadata=CIFMetadata(random_seed=42, country=country, snapshot_date=end),
        patients=[CIFPatientRecord(patient=patient, encounters=[visit])],
    )
    write_cif(dataset, str(tmp_path / end))
    assert {k: getattr(patient, k) for k in NEWBORN} == NEWBORN  # the profile itself is not changed
    written = json.loads((tmp_path / end / "structural" / "patients" / "ENC-1.json").read_text(encoding="utf-8"))
    return dict(written["patient"])


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize(("at", "age"), [(datetime(2023, 10, 4, 10), 0), (datetime(2025, 10, 1, 10), 2)])
def test_a_visit_carries_the_values_charted_there(tmp_path: Path, country: str, at: datetime, age: int) -> None:
    patient = _written(tmp_path, at, country=country)
    charted = encounter_anthropometrics(patient, "ENC-1", at, country)
    assert patient["age"] == age
    assert {k: patient[k] for k in ("height_cm", "weight_kg", "bmi")} == {
        k: charted[k] for k in ("height_cm", "weight_kg", "bmi")
    }


def test_the_end_date_of_the_run_does_not_change_a_past_visit(tmp_path: Path) -> None:
    at = datetime(2024, 10, 1, 10)
    assert _written(tmp_path, at, end="2024-12-31") == _written(tmp_path, at, end="2030-12-31")


@pytest.mark.parametrize("at", [datetime(2023, 8, 4, 10), datetime(2023, 8, 5, 2, 30)])
def test_the_delivery_record_keeps_the_newborn_values(tmp_path: Path, at: datetime) -> None:
    patient = _written(tmp_path, at, end="2028-12-31")
    assert {k: patient[k] for k in NEWBORN} == NEWBORN


def test_an_adult_born_during_the_run_gets_the_age_only(tmp_path: Path) -> None:
    patient = _written(tmp_path, datetime(2045, 10, 1, 10), end="2045-12-31")
    assert {k: patient[k] for k in NEWBORN} == {**NEWBORN, "age": 22}


def test_a_patient_of_the_starting_population_is_left_alone(tmp_path: Path) -> None:
    patient = _written(tmp_path, datetime(2025, 10, 1, 10), mother="")
    assert {k: patient[k] for k in NEWBORN} == NEWBORN
