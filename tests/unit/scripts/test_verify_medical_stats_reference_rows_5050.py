"""verify_medical_stats prints the survey rows next to the metrics that a general-population band cannot
judge: the Japanese hospitalised-pneumonia rate by age (Morimoto et al., PLoS One 2015; MHLW Patient Survey 2023)
at the cohort's own ages, and the emergency-department share of the US trauma stays (NHAMCS injury visits)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify_medical_stats.py"


def _run(
    tmp_path: Path,
    country: str,
    patients: list[tuple[str, str]],
    conditions,
    encounters,
    discharge_dx: dict[str, int] | None = None,
) -> str:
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
    discharge_dx = discharge_dx or {}
    (fhir / "Encounter.ndjson").write_text(
        "\n".join(
            json.dumps(
                {"resourceType": "Encounter", "id": e, "class": {"code": c}}
                | (
                    {
                        "diagnosis": [
                            {
                                "condition": {"reference": f"Condition/c{discharge_dx[e]}"},
                                "use": {"coding": [{"code": "DD"}]},
                            }
                        ]
                    }
                    if e in discharge_dx
                    else {}
                )
            )
            for e, c in encounters
        )
    )
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path), country], capture_output=True, text=True, check=True
    ).stdout


def test_jp_pneumonia_expectation_uses_the_age_specific_rate(tmp_path: Path) -> None:
    # One 80-year-old observed for the whole window: expected 43.4 per 1000 person-years, one stay observed.
    out = _run(tmp_path, "JP", [("p1", "1945-01-01")], [("p1", "J189", "e1")], [("e1", "IMP")], discharge_dx={"e1": 0})
    line = next(ln for ln in out.splitlines() if "pneumonia_expected_morimoto_2015" in ln)
    assert float(re.search(r"=\s+([\d.]+)/1000/yr", line).group(1)) == pytest.approx(43.4, abs=0.01)
    assert "observed / expected = " in line


def _pneumonia_rows(out: str) -> dict[str, str]:
    return {
        name: next(ln for ln in out.splitlines() if name in ln)
        for name in (
            "pneumonia_incidence",
            "pneumonia_expected_mhlw_ps2023",
            "pneumonia_any_condition_stays",
        )
    }


def test_jp_pneumonia_expectation_from_the_patient_survey(tmp_path: Path) -> None:
    # One 80-year-old for the whole window: 21.5 thousand inpatients with pneumonia aged 75 and over among
    # 672.9 thousand inpatients at 3,351 per 100,000 (about 20.08 million people), x 365.25 / 26.0 days.
    out = _run(tmp_path, "JP", [("p1", "1945-01-01")], [("p1", "J189", "e1")], [("e1", "IMP")], discharge_dx={"e1": 0})
    rows = _pneumonia_rows(out)
    assert float(re.search(r"=\s+([\d.]+)/1000/yr", rows["pneumonia_expected_mhlw_ps2023"]).group(1)) == pytest.approx(
        15.04, abs=0.05
    )
    assert "cases n=1" in rows["pneumonia_incidence"]


def test_jp_pneumonia_counts_only_inpatient_stays_with_pneumonia_as_the_principal_diagnosis(tmp_path: Path) -> None:
    # e1: pneumonia is the principal diagnosis. e2: pneumonia complicates a stay admitted for a fracture. e3: influenza
    # (J10.1) is the principal diagnosis. e4: an emergency-department visit with pneumonia as the principal diagnosis.
    out = _run(
        tmp_path,
        "JP",
        [("p1", "1945-01-01")],
        [
            ("p1", "J189", "e1"),
            ("p1", "S7200", "e2"),
            ("p1", "J189", "e2"),
            ("p1", "J101", "e3"),
            ("p1", "J189", "e4"),
        ],
        [("e1", "IMP"), ("e2", "IMP"), ("e3", "IMP"), ("e4", "EMER")],
        discharge_dx={"e1": 0, "e2": 1, "e3": 3, "e4": 4},
    )
    rows = _pneumonia_rows(out)
    assert "cases n=1" in rows["pneumonia_incidence"]
    assert "n=4" in rows["pneumonia_any_condition_stays"]


def test_us_trauma_band_counts_only_emergency_encounters_and_any_class_row_counts_all(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        "US",
        [("p1", "1990-01-01")],
        [("p1", "S93.401A", "e1"), ("p1", "S61.001A", "e2")],
        [("e1", "EMER"), ("e2", "AMB")],
    )
    banded = next(ln for ln in out.splitlines() if "trauma_incidence" in ln)
    assert "cases n=1" in banded
    line = next(ln for ln in out.splitlines() if "trauma_any_class_stays" in ln)
    assert "n=2" in line
