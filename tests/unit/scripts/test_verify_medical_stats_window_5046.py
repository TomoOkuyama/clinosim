"""verify_medical_stats takes the window from the cohort and normalizes rates
by observed person-years (Issue #5046)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify_medical_stats.py"


def _run(tmp_path: Path, patients: list[dict], start: str, end: str) -> str:
    fhir = tmp_path / "fhir_r4"
    fhir.mkdir()
    (fhir / "_generator_metadata.json").write_text(
        json.dumps({"cif_metadata": {"simulation_period_start": start, "simulation_period_end": end}})
    )
    (fhir / "Patient.ndjson").write_text("\n".join(json.dumps({"resourceType": "Patient", **p}) for p in patients))
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path), "US"], capture_output=True, text=True, check=True
    ).stdout


def test_age_is_the_age_on_the_window_start(tmp_path: Path) -> None:
    """A patient who turns 18 the day after the window start is not an adult."""
    out = _run(
        tmp_path,
        [
            {"id": "a", "gender": "male", "birthDate": "2007-07-01"},
            {"id": "b", "gender": "male", "birthDate": "2007-07-02"},
        ],
        "2025-07-01",
        "2026-06-30",
    )
    assert "adults(≥18 on window start): 1" in out


def test_mortality_uses_person_years(tmp_path: Path) -> None:
    """One death among two people observed for one year each is 500 per 1000 person-years."""
    out = _run(
        tmp_path,
        [
            {"id": "a", "gender": "male", "birthDate": "1960-01-01", "deceasedDateTime": "2026-01-01T00:00:00Z"},
            {"id": "b", "gender": "male", "birthDate": "1960-01-01"},
        ],
        "2025-07-01",
        "2026-06-30",
    )
    line = next(ln for ln in out.splitlines() if "mortality_all_cause" in ln)
    value = float(re.search(r"=\s+([\d.]+)/1000/yr", line).group(1))
    # 184 days of the first patient plus 365 days of the second.
    assert value == pytest.approx(1000 / ((184 + 365) / 365.25), rel=0.01)


def test_us_mortality_band_follows_the_life_table_at_the_cohort_ages(tmp_path: Path) -> None:
    """Issue #5148: the US band is 0.7 to 1.3 times the life-table rate at the cohort's own ages."""
    out = _run(
        tmp_path,
        [
            {"id": "a", "gender": "male", "birthDate": "1930-01-01"},
            {"id": "b", "gender": "male", "birthDate": "1931-01-01"},
        ],
        "2025-07-01",
        "2026-06-30",
    )
    expected = float(re.search(r"mortality_life_table_expected\s+=\s+([\d.]+)/1000/yr", out).group(1))
    line = next(ln for ln in out.splitlines() if "mortality_all_cause" in ln)
    lo, hi = (float(x) for x in re.search(r"benchmark ([\d.]+)-([\d.]+)/1000/yr", line).groups())
    assert expected > 50  # very old men: far above the general-population 7-11
    assert lo == pytest.approx(0.7 * expected, abs=0.02)
    assert hi == pytest.approx(1.3 * expected, abs=0.02)
    assert "[OUT]" in line  # nobody died: 0 per 1000, below the band
