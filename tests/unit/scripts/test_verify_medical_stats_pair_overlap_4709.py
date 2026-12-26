"""verify_medical_stats counts a contraindicated pair only between medication requests whose
periods overlap (Issue #4709)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify_medical_stats.py"


def _mr(rid: str, drug: str, authored: str, **extra: object) -> dict:
    """A minimal MedicationRequest of patient ``p1``."""
    return {
        "resourceType": "MedicationRequest",
        "id": rid,
        "subject": {"reference": "Patient/p1"},
        "authoredOn": authored,
        "medicationCodeableConcept": {"text": drug, "coding": [{"display": drug}]},
        **extra,
    }


def _pair_count(tmp_path: Path, requests: list[dict]) -> int:
    fhir = tmp_path / "fhir_r4"
    fhir.mkdir()
    (fhir / "_generator_metadata.json").write_text(
        json.dumps({"cif_metadata": {"simulation_period_start": "2025-07-01", "simulation_period_end": "2026-06-30"}})
    )
    (fhir / "Patient.ndjson").write_text(
        json.dumps({"resourceType": "Patient", "id": "p1", "gender": "male", "birthDate": "1960-01-01"})
    )
    (fhir / "MedicationRequest.ndjson").write_text("\n".join(json.dumps(r) for r in requests))
    out = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path), "US"], capture_output=True, text=True, check=True
    ).stdout
    return int(re.search(r"contraindicated_pair_count \(major \+ contraindicated\): (\d+)", out).group(1))


_SINGLE_DOSE = {
    "dosageInstruction": [{"timing": {"repeat": {"count": 1, "duration": 30, "durationUnit": "min"}}}],
    "dispenseRequest": {"expectedSupplyDuration": {"value": 30, "unit": "d"}},
}


def test_recurring_single_doses_are_not_pairs(tmp_path: Path) -> None:
    """One heparin dose per dialysis visit, days apart, is not concurrent heparin."""
    reqs = [_mr(f"h{i}", "Heparin", f"2025-07-{i + 1:02d}T10:00:00Z", **_SINGLE_DOSE) for i in range(5)]
    assert _pair_count(tmp_path, reqs) == 0


_TEN_DAYS = {"dispenseRequest": {"validityPeriod": {"start": "2025-07-01T00:00:00Z", "end": "2025-07-10T00:00:00Z"}}}


def test_overlapping_orders_are_pairs(tmp_path: Path) -> None:
    """Heparin and enoxaparin orders in force on the same days are one pair."""
    reqs = [
        _mr("a", "Heparin", "2025-07-01T00:00:00Z", **_TEN_DAYS),
        _mr("b", "Enoxaparin", "2025-07-05T00:00:00Z", **_TEN_DAYS),
    ]
    assert _pair_count(tmp_path, reqs) == 1


def test_the_same_drug_twice_is_not_a_pair(tmp_path: Path) -> None:
    """A second order of a drug the patient already takes is one drug (Issue #4764)."""
    reqs = [
        _mr("a", "Heparin", "2025-07-01T00:00:00Z", **_TEN_DAYS),
        _mr("b", "Heparin", "2025-07-05T00:00:00Z", **_TEN_DAYS),
    ]
    assert _pair_count(tmp_path, reqs) == 0
