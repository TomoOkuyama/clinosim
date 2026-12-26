"""verify_medical_stats keeps the US NAMCS band for the US run only, prints the dialysis-excluded rate as an
informational row, and judges Japan against the MHLW Patient Survey 2023 one-day outpatient rate instead of a band."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify_medical_stats.py"


def _run(tmp_path: Path, country: str, encounters: list[dict]) -> str:
    fhir = tmp_path / "fhir_r4"
    fhir.mkdir()
    (fhir / "_generator_metadata.json").write_text(
        json.dumps({"cif_metadata": {"simulation_period_start": "2025-07-01", "simulation_period_end": "2026-06-30"}})
    )
    # One 80-year-old observed for the whole window.
    (fhir / "Patient.ndjson").write_text(
        json.dumps({"resourceType": "Patient", "id": "p1", "gender": "male", "birthDate": "1945-01-01"})
    )
    (fhir / "Condition.ndjson").write_text("")
    (fhir / "Encounter.ndjson").write_text("\n".join(json.dumps(e) for e in encounters))
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path), country], capture_output=True, text=True, check=True
    ).stdout


def _amb(enc_id: str, day: str, reason: str) -> dict:
    return {
        "resourceType": "Encounter",
        "id": enc_id,
        "class": {"code": "AMB"},
        "subject": {"reference": "Patient/p1"},
        "period": {"start": f"{day}T10:00:00Z"},
        "reasonCode": [{"coding": [{"code": reason}]}],
    }


def test_us_dialysis_stays_in_the_judged_count_and_is_excluded_in_an_informational_row(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        "US",
        [_amb("e1", "2025-08-01", "I10"), _amb("e2", "2025-08-02", "Z99.2"), _amb("e3", "2025-08-03", "Z99.2")],
    )
    judged = next(ln for ln in out.splitlines() if "namcs_amb_per_adult_yr" in ln)
    # Issue #5076: no simulated population size here, so the band is the NAMCS rate at the one patient's age
    # (80: 7.764) times 3.0 / 3.65 and 4.5 / 3.65.
    assert "benchmark 6.38-9.57" in judged
    info = next(ln for ln in out.splitlines() if "namcs_amb_excl_dialysis_per_adult_yr" in ln)
    assert "excludes 2 maintenance-dialysis sessions" in info
    assert "no band" in info
    judged_rate = float(re.search(r"=\s+([\d.]+)/yr", judged).group(1))
    info_rate = float(re.search(r"=\s+([\d.]+)/yr", info).group(1))
    assert judged_rate == pytest.approx(3 * info_rate, abs=0.02)


def test_jp_has_no_us_band_and_prints_the_mhlw_one_day_rate(tmp_path: Path) -> None:
    out = _run(tmp_path, "JP", [_amb("e1", "2025-08-01", "I10"), _amb("e2", "2025-08-01", "I10")])
    assert not any("namcs_amb_per_adult_yr" in ln and "benchmark" in ln for ln in out.splitlines())
    assert "namcs_expected_at_cohort_ages" not in out
    line = next(ln for ln in out.splitlines() if "mhlw_ps2023_outpatient_one_day_rate" in ln)
    # An 80-year-old falls in the 80-84 group: 12010 per 100,000.
    assert re.search(r"=\s+12010 per 100,000", line)
    # Two encounters on the same day are one patient-day: 1 / 365 person-days of the window, per 100,000.
    assert re.search(r"cohort one-day equivalent = 274 per 100,000", line)
    assert "no band" in line
