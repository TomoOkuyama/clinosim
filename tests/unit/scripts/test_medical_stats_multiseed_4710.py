"""Multi-seed aggregation of the medical-statistics bands (Issue #4710)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import medical_stats_multiseed as ms  # noqa: E402

pytestmark = pytest.mark.unit

REPORT = """\
--- Acute ---
  [OK ] sepsis_incidence                             =     2.46/1000/yr  benchmark 1.0-4.0/1000/yr
  [OUT] pneumonia_incidence                          =    29.48  benchmark 5.0-12.0 hospital-cohort 8.0-30.0
  [OK-HC] median_age                                 =    61.00  benchmark 30-50 hospital-cohort 55-70
  patients: 1000, adults: 900
"""


def test_parse_report_reads_value_band_and_hospital_range() -> None:
    b = ms.parse_report(REPORT)
    assert set(b) == {"sepsis_incidence", "pneumonia_incidence", "median_age"}
    assert b["sepsis_incidence"] == {"value": 2.46, "low": 1.0, "high": 4.0, "hc": None}
    assert b["pneumonia_incidence"]["hc"] == (8.0, 30.0)


def test_median_verdict_states() -> None:
    assert ms.median_verdict(2, 1, 4, None) == "OK"
    assert ms.median_verdict(20, 5, 12, (8, 30)) == "OK-HC"
    assert ms.median_verdict(40, 5, 12, (8, 30)) == "OUT"
    assert ms.median_verdict(40, 5, 12, None) == "OUT"


def _rep(v: float) -> dict:
    return {"x": {"value": v, "low": 1.0, "high": 4.0, "hc": None}}


def test_aggregate_min_median_max_and_verdict_of_median() -> None:
    # one seed outside (4.29), the median inside: the band is OK
    (row,) = ms.aggregate([_rep(2.46), _rep(4.29), _rep(3.0)])
    assert (row["min"], row["median"], row["max"], row["n"]) == (2.46, 3.0, 4.29, 3)
    assert row["verdict"] == "OK"
    # two of three outside: the median is outside
    (row,) = ms.aggregate([_rep(4.5), _rep(4.29), _rep(3.0)])
    assert row["median"] == 4.29
    assert row["verdict"] == "OUT"


def test_aggregate_band_missing_from_a_report() -> None:
    rows = ms.aggregate([_rep(1.0), {}, _rep(3.0)])
    assert rows[0]["n"] == 2
    assert rows[0]["median"] == 2.0


def test_format_table_lists_each_band() -> None:
    text = ms.format_table(ms.aggregate([_rep(2.0), _rep(3.0)]), "US", ["a", "b"])
    assert "median     2.50" in text
    assert "median OUT: 0 of 1 bands" in text
