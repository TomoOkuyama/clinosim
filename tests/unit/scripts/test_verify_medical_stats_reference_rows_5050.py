"""verify_medical_stats prints the survey rows next to the metrics that a general-population band cannot
judge: the Japanese hospitalised-pneumonia rate by age (Morimoto et al., PLoS One 2015) at the cohort's own
ages, and the emergency-department share of the US trauma stays (NHAMCS injury visits)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify_medical_stats.py"


def _run(tmp_path: Path, country: str, patients: list[tuple[str, str]], conditions, encounters) -> str:
    fhir = tmp_path / "fhir_r4"
    fhir.mkdir()
    (fhir / "_generator_metadata.json").write_text(
        json.dumps({"cif_metadata": {"simulation_period_start": "2025-07-01", "simulation_period_end": "2026-06-30"}})
    )
    (fhir / "Patient.ndjson").write_text(
        "\n".join(
            json.dumps({"resourceType": "Patient", "id": p, "gender": "male", "birthDate": b}) for p, b in patients
        )
    )
    rows = [
        {
            "resourceType": "Condition",
            "id": f"c{i}",
            "subject": {"reference": f"Patient/{pid}"},
            "code": {"coding": [{"code": code}]},
            "encounter": {"reference": f"Encounter/{enc}"},
        }
        for i, (pid, code, enc) in enumerate(conditions)
    ]
    (fhir / "Condition.ndjson").write_text("\n".join(json.dumps(r) for r in rows))
    (fhir / "Encounter.ndjson").write_text(
        "\n".join(json.dumps({"resourceType": "Encounter", "id": e, "class": {"code": c}}) for e, c in encounters)
    )
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path), country], capture_output=True, text=True, check=True
    ).stdout


def test_jp_pneumonia_expectation_uses_the_age_specific_rate(tmp_path: Path) -> None:
    # One 80-year-old observed for the whole window: expected 43.4 per 1000 person-years, one stay observed.
    out = _run(tmp_path, "JP", [("p1", "1945-01-01")], [("p1", "J189", "e1")], [("e1", "IMP")])
    line = next(ln for ln in out.splitlines() if "pneumonia_expected_morimoto_2015" in ln)
    assert float(re.search(r"=\s+([\d.]+)/1000/yr", line).group(1)) == pytest.approx(43.4, abs=0.01)
    assert "observed / expected = " in line


def test_us_trauma_ed_stays_counts_only_emergency_encounters(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        "US",
        [("p1", "1990-01-01")],
        [("p1", "S93.401A", "e1"), ("p1", "S61.001A", "e2")],
        [("e1", "EMER"), ("e2", "AMB")],
    )
    line = next(ln for ln in out.splitlines() if "trauma_ed_stays" in ln)
    assert "n=1" in line
