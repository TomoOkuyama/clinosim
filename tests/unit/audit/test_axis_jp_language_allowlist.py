"""Accepted notation of the jp_language axis (Issue #4765): listed per slot, not a violation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clinosim.audit.axes import jp_language
from clinosim.audit.axes.jp_language import _is_accepted_notation, count_jp_violations
from clinosim.audit.types import Cohort


@pytest.mark.unit
@pytest.mark.parametrize(
    ("slot", "text"),
    [
        ("Observation|code.text", "BMI"),
        ("ServiceRequest|code.coding[].display", "HbA1c(NGSP)"),
        ("MedicationRequest|dosageInstruction.text", "500mg"),
        ("MedicationRequest|dosageInstruction.text", "2281mg (1250mg/m2)"),
        ("MedicationAdministration|dosage.text", "1% 2mL"),
        ("Condition|stage.summary.text", "HbA1c 6.0%"),
        ("Specimen|note.text", ">100,000 CFU/mL"),
    ],
)
def test_accepted_notation(slot: str, text: str) -> None:
    assert _is_accepted_notation(slot, text)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("slot", "text"),
    [
        ("Observation|code.text", "Fungus identified in Blood by Culture"),
        ("MedicationRequest|dosageInstruction.text", "50 mcg"),
        ("MedicationAdministration|dosage.text", "10.0mL"),
        ("MedicationRequest|dosageInstruction.text", "500mg PO daily"),
        # A term is accepted only in its own slots
        ("Condition|code.text", "BMI"),
    ],
)
def test_not_accepted_notation(slot: str, text: str) -> None:
    assert not _is_accepted_notation(slot, text)


@pytest.mark.unit
def test_allowlisted_values_are_counted_apart(tmp_path: Path) -> None:
    out = tmp_path / "jp" / "fhir_r4"
    out.mkdir(parents=True)
    rows = [
        {"resourceType": "Observation", "id": f"o{i}", "code": {"text": t}} for i, t in enumerate(("BMI", "Survey"))
    ]
    (out / "Observation.ndjson").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    cohort = Cohort.open(tmp_path)
    assert count_jp_violations(cohort) == {"Observation": {"code.text": 1}}
    result = jp_language.run(None, cohort)
    assert result.info["jp_violation_total"] == 1
    assert result.info["jp_allowlisted_total"] == 1
