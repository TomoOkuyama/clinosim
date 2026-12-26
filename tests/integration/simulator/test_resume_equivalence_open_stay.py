"""Resume equivalence when the first end lies inside an open inpatient stay and a pregnancy (Issue #5145).

Each case runs the CLI in-process, once straight to the final end and once as a first run with ``--save-state``
followed by one or more ``--resume`` runs, applies each delta to a copy of the first run's output and compares the
result with the long run (FHIR by resource, CIF by file with the wall-clock fields masked, CSV by row). The helpers
are in ``tests/support/resume_runs.py``.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from tests.support.outputs import assert_same_dataset
from tests.support.resume_runs import first_run, resume, run


def _inpatient_stays_and_pregnancies(
    cif: Path,
) -> tuple[list[tuple[date, date]], list[tuple[date, date | None]]]:
    """The (admission, discharge) days of every inpatient stay and the (start, end) of every pregnancy period."""
    stays: list[tuple[date, date]] = []
    pregnancies: list[tuple[date, date | None]] = []
    for path in sorted((cif / "structural" / "patients").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        for enc in record["encounters"]:
            if enc["encounter_type"] == "inpatient" and enc.get("discharge_datetime"):
                stays.append(
                    (
                        datetime.fromisoformat(enc["admission_datetime"]).date(),
                        datetime.fromisoformat(enc["discharge_datetime"]).date(),
                    )
                )
        for period in record["patient"].get("state_periods") or []:
            if period["state_type"] == "pregnancy":
                end = period.get("end_date")
                pregnancies.append((date.fromisoformat(period["start_date"]), date.fromisoformat(end) if end else None))
    return stays, pregnancies


def _is_month_end(day: date) -> bool:
    """True when ``day`` is the last day of its month."""
    return (day + timedelta(days=1)).month != day.month


def _pick_open_stay_day(cif: Path) -> date:
    """The earliest day in 2025-03-01..2025-08-31 that meets all three conditions, or a test failure.

    The conditions: the day is not a month end, it lies strictly between the admission and discharge days of an
    inpatient stay (only stays with a discharge datetime are counted), and it lies inside a pregnancy state period
    of some patient (an open period counts until its end is known).
    """
    stays, pregnancies = _inpatient_stays_and_pregnancies(cif)

    def in_pregnancy(d: date) -> bool:
        return any(s <= d and (e is None or d <= e) for s, e in pregnancies)

    day = date(2025, 3, 1)
    in_stay_days = 0
    while day <= date(2025, 8, 31):
        if not _is_month_end(day) and any(adm < day < dis for adm, dis in stays):
            in_stay_days += 1
            if in_pregnancy(day):
                return day
        day += timedelta(days=1)
    unmet = "inside a pregnancy period" if in_stay_days else "strictly inside an inpatient stay"
    pytest.fail(
        f"no day in 2025-03-01..2025-08-31 is not a month end and {unmet} as well as the other conditions "
        f"({len(stays)} inpatient stays with a discharge datetime, {len(pregnancies)} pregnancy periods): "
        "raise the population in the test, not the window"
    )


# a population with a day that meets the conditions of _pick_open_stay_day
_OPEN_STAY_POPULATION = {"US": 600, "JP": 300}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_end_inside_open_stay(
    country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Saved on a day inside an open inpatient stay and a pregnancy (not a month end) and resumed equals one run."""
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    population = _OPEN_STAY_POPULATION[country]
    run(monkeypatch, country, population, "2025-01-01", "2025-09-30", long_dir)
    day = _pick_open_stay_day(long_dir / "cif")
    with capsys.disabled():
        print(
            f"\n[{country}] first end {day}: inside an open inpatient stay, not a month end, inside a pregnancy period"
        )
    first_run(monkeypatch, country, population, "2025-01-01", day.isoformat(), home, dataset)
    resume(monkeypatch, home, "2025-09-30", dataset)
    assert_same_dataset(long_dir, dataset)
