"""The Japanese myocardial infarction row is judged against the Shiga registry's rates (Issue #5076)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify_medical_stats.py"


def _mi_coded(n: int, start: str, cls: str) -> tuple[dict, dict]:
    condition = {
        "resourceType": "Condition",
        "id": f"c{n}",
        "subject": {"reference": "Patient/p"},
        "encounter": {"reference": f"Encounter/e{n}"},
        "code": {"coding": [{"code": "I219"}]},
    }
    encounter = {
        "resourceType": "Encounter",
        "id": f"e{n}",
        "class": {"code": cls},
        "subject": {"reference": "Patient/p"},
        "period": {"start": f"{start}T10:00:00+09:00"},
    }
    return condition, encounter


def _run(tmp_path: Path) -> str:
    """One patient: a stay, a readmission 20 days later, a later stay and an outpatient visit, all coded I21."""
    fhir = tmp_path / "fhir_r4"
    fhir.mkdir()
    (fhir / "_generator_metadata.json").write_text(
        json.dumps({"cif_metadata": {"simulation_period_start": "2025-07-01", "simulation_period_end": "2026-06-30"}})
    )
    (tmp_path / "_cache_manifest.json").write_text(json.dumps({"population_size": 1000}))
    (fhir / "Patient.ndjson").write_text(
        json.dumps({"resourceType": "Patient", "id": "p", "gender": "male", "birthDate": "1950-01-01"})
    )
    coded = [
        _mi_coded(1, "2025-08-01", "IMP"),
        _mi_coded(2, "2025-08-21", "IMP"),
        _mi_coded(3, "2025-12-01", "EMER"),
        _mi_coded(4, "2026-03-01", "AMB"),
    ]
    (fhir / "Condition.ndjson").write_text("\n".join(json.dumps(c) for c, _ in coded))
    (fhir / "Encounter.ndjson").write_text("\n".join(json.dumps(e) for _, e in coded))
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path), "JP"], capture_output=True, text=True, check=True
    ).stdout


def test_events_are_admissions_and_a_readmission_within_28_days_is_the_same_one(tmp_path: Path) -> None:
    out = _run(tmp_path)
    line = next(ln for ln in out.splitlines() if re.search(r"\]\s+mi_incidence\s", ln))
    assert "cases n=2, patients 1" in line
    assert "[no recorded source]" not in line
    expected = next(ln for ln in out.splitlines() if "mi_expected_shiga_registry" in ln)
    assert "4 encounters with an I21/I22 code, 2 events" in expected
    # about half an infarction in 1000 residents of Japan's age mix in a year
    assert 0.4 < float(re.search(r"=\s+([\d.]+)", expected).group(1)) < 0.8
    low, high = (float(v) for v in re.search(r"benchmark ([\d.]+)-([\d.]+)", line).groups())
    assert low == 0.0 and 1.0 < high < 3.5
