"""verify_medical_stats judges population rates per simulated resident, not per patient (Issue #5076)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import medical_stats_multiseed as ms  # noqa: E402

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify_medical_stats.py"


def _run(tmp_path: Path, residents: int | None, deaths: tuple[int, int] | None = None) -> str:
    """An adult with a myocardial infarction stay, depression and one visit, and a child with one visit."""
    fhir = tmp_path / "fhir_r4"
    fhir.mkdir()
    (fhir / "_generator_metadata.json").write_text(
        json.dumps({"cif_metadata": {"simulation_period_start": "2025-07-01", "simulation_period_end": "2026-06-30"}})
    )
    if residents:
        (tmp_path / "_cache_manifest.json").write_text(json.dumps({"population_size": residents}))
    if deaths:
        hospital, community = deaths
        (tmp_path / "simulator.log").write_text(
            json.dumps({"module": "engine", "event": "deaths_by_place", "hospital": hospital, "community": community})
        )
    patients = [("adult", "1960-01-01"), ("child", "2020-01-01")]
    (fhir / "Patient.ndjson").write_text(
        "\n".join(
            json.dumps({"resourceType": "Patient", "id": i, "gender": "male", "birthDate": b}) for i, b in patients
        )
    )
    (fhir / "Condition.ndjson").write_text(
        "\n".join(
            json.dumps(
                {
                    "resourceType": "Condition",
                    "id": f"c{n}",
                    "subject": {"reference": "Patient/adult"},
                    "code": {"coding": [{"code": code}]},
                }
            )
            for n, code in enumerate(("I21.9", "F32.9"))
        )
    )
    (fhir / "Encounter.ndjson").write_text(
        "\n".join(
            json.dumps(
                {
                    "resourceType": "Encounter",
                    "id": f"e{i}",
                    "class": {"code": "AMB"},
                    "subject": {"reference": f"Patient/{i}"},
                    "period": {"start": "2025-08-01T10:00:00Z"},
                }
            )
            for i, _ in patients
        )
    )
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path), "US"], capture_output=True, text=True, check=True
    ).stdout


def _value(out: str, row: str) -> float:
    line = next(ln for ln in out.splitlines() if re.search(rf"\]\s+{row}\s+=", ln))
    return float(re.search(r"=\s+([\d.]+)", line).group(1))


def test_population_rates_are_per_simulated_resident(tmp_path: Path) -> None:
    out = _run(tmp_path, 1000)
    resident_years = 1000 * 365 / 365.25
    assert _value(out, "mi_incidence") == pytest.approx(1000 / resident_years, abs=0.01)
    # one adult with depression among about 780 resident adults; the patients' share is printed beside it
    assert 0.1 < _value(out, "depression_prev") < 0.15
    assert _value(out, "depression_prev_among_patients") == 100.0
    # the child's visit is not counted
    assert _value(out, "namcs_amb_per_adult_patient_yr") == pytest.approx(1.0, abs=0.01)
    assert _value(out, "namcs_amb_per_adult_yr") < 0.01


def test_without_a_population_size_the_patients_are_the_denominator(tmp_path: Path) -> None:
    out = _run(tmp_path, None)
    assert "no simulated population size recorded" in out
    assert _value(out, "mi_incidence") == pytest.approx(500.0, rel=0.01)
    assert "depression_prev_among_patients" not in out


def test_mortality_judges_all_residents_deaths_from_the_run_log(tmp_path: Path) -> None:
    out = _run(tmp_path, 1000, deaths=(2, 5))
    assert _value(out, "mortality_all_cause") == pytest.approx(7 / (1000 * 365 / 365.25) * 1000, abs=0.01)
    assert _value(out, "mortality_recorded") == 0.0
    assert "7 of 7 residents who died never had an encounter" in out


def test_without_a_run_log_mortality_counts_recorded_deaths_and_says_so(tmp_path: Path) -> None:
    out = _run(tmp_path, 1000)
    assert "no simulator.log" in out
    assert "mortality_recorded" not in out


def test_the_outpatient_department_rate_is_printed_beside_office_visits(tmp_path: Path) -> None:
    out = _run(tmp_path, 1000)
    office = float(re.search(r"NAMCS at these ages ([\d.]+)", out).group(1))
    assert _value(out, "namcs_plus_opd_expected") == pytest.approx(office + 0.30, abs=0.01)


def test_a_band_without_a_publication_is_marked(tmp_path: Path) -> None:
    out = _run(tmp_path, 1000)
    lines = {ln.split()[1]: ln for ln in out.splitlines() if ln.startswith(("  [OK", "  [OUT"))}
    assert "[no recorded source]" in lines["mi_incidence"]
    assert "[no recorded source]" not in lines["sepsis_incidence"]
    assert set(ms.parse_report(out)) >= {"mi_incidence", "median_age", "mortality_all_cause"}


def test_multiseed_prints_the_mean_and_marks_a_band_narrower_than_the_noise() -> None:
    def rep(value: float) -> dict:
        return {"x": {"value": value, "low": 2.0, "high": 5.0, "hc": None}}

    (row,) = ms.aggregate([rep(0.0), rep(3.0), rep(9.0)])
    assert (row["mean"], row["median"], row["noisy"]) == (4.0, 3.0, True)
    text = ms.format_table([row], "US", ["a", "b", "c"])
    assert "NOISE" in text and "mean     4.00" in text
    (row,) = ms.aggregate([rep(2.5), rep(3.0)])
    assert row["noisy"] is False
