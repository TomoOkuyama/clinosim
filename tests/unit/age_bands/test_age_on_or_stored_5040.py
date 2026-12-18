"""Tests that an age printed at an event date comes from the date of birth and the event date (Issue #5040)."""

import csv
import json
import os
from datetime import date, datetime

import pytest

from clinosim.age_bands import age_on_or_stored
from clinosim.modules.document.narrative.fact_extractor import extract_all_facts, extract_patient_facts
from clinosim.modules.output.csv_adapter import convert_cif_to_csv

pytestmark = pytest.mark.unit


def test_age_follows_the_event_date():
    assert age_on_or_stored("1980-06-15", "2025-06-14", 40) == 44
    assert age_on_or_stored(date(1980, 6, 15), datetime(2025, 6, 15, 9, 0), 40) == 45
    assert age_on_or_stored("1980-06-15", "2027-01-01", 40) == 46


def test_stored_age_is_the_fallback():
    assert age_on_or_stored(None, "2025-01-01", 40) == 40
    assert age_on_or_stored("1980-06-15", None, 40) == 40
    assert age_on_or_stored("1980-06-15", "1970-01-01", 40) == 40
    assert age_on_or_stored(None, None, None) is None


def test_age_zero_is_a_real_age():
    assert age_on_or_stored("2025-03-01", "2025-06-01", 5) == 0


def test_patient_fact_uses_the_event_date():
    rec = {"patient": {"age": 40, "date_of_birth": "1980-06-15", "sex": "M"}}
    facts = {f.key: f.value for f in extract_patient_facts(rec, "2026-09-01T10:00:00")}
    assert facts["patient.age"] == "46"
    assert {f.key: f.value for f in extract_patient_facts(rec)}["patient.age"] == "40"
    enc = {"admission_datetime": "2026-09-01T10:00:00"}
    assert {f.key: f.value for f in extract_all_facts(rec, enc, None)}["patient.age"] == "46"


def test_csv_age_is_the_age_at_the_record_start(tmp_path):
    cif, out = str(tmp_path / "cif"), str(tmp_path / "out")
    pdir = os.path.join(cif, "structural", "patients")
    os.makedirs(pdir)
    rec = {
        "patient": {"patient_id": "P1", "age": 40, "date_of_birth": "1980-06-15"},
        "encounters": [
            {"encounter_id": "E1", "encounter_type": "outpatient", "admission_datetime": "2026-09-01T10:00:00"}
        ],
    }
    with open(os.path.join(pdir, "P1.json"), "w") as f:
        json.dump(rec, f)
    convert_cif_to_csv(cif, out, "US")
    with open(os.path.join(out, "patients.csv")) as f:
        assert [r["age"] for r in csv.DictReader(f)] == ["46"]
