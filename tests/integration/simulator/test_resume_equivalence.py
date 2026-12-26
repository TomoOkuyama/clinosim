"""The first run with the deltas of its resumes applied in order equals one run over the whole period (Issue #5145).

Each case runs the CLI in-process, once straight to the final end and once as a first run with ``--save-state``
followed by one or more ``--resume`` runs, applies each delta to a copy of the first run's output and compares the
result with the long run (FHIR by resource, CIF by file with the wall-clock fields masked, CSV by row).
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from clinosim.simulator import cli
from clinosim.types.config import SimulatorConfig
from tests.support.outputs import apply_delta, assert_same_dataset


def _main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *args])
    cli.main()


def _run(
    monkeypatch: pytest.MonkeyPatch, country: str, population: int, start: str, end: str, out: Path, *extra: str
) -> None:
    """One first-style run of ``country`` from ``start`` to ``end`` with seed 42, FHIR R4 and CSV into ``out``."""
    args = ["--country", country, "-p", str(population), "-s", "42", "--start", start, "--end", end]
    _main(monkeypatch, *args, "--format", "fhir-r4", "csv", "-o", str(out), *extra)


def _first_run(
    monkeypatch: pytest.MonkeyPatch, country: str, population: int, start: str, end: str, home: Path, dataset: Path
) -> None:
    """Run the first run into ``home`` and copy its output (``home/deltas/<end>``) to ``dataset``."""
    args = ["--country", country, "-p", str(population), "-s", "42", "--start", start, "--end", end]
    _main(monkeypatch, *args, "--format", "fhir-r4", "csv", "--save-state", str(home))
    shutil.copytree(home / "deltas" / end, dataset)


def _resume(monkeypatch: pytest.MonkeyPatch, home: Path, end: str, dataset: Path) -> None:
    """Resume ``home`` to ``end`` and apply the delta of that run to ``dataset``."""
    _main(monkeypatch, "--resume", str(home), "--end", end)
    apply_delta(dataset, home / "deltas" / end)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_reference_case(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Saved at 2024-12-31 (a month end, then a new year on resume) and resumed to 2025-12-31 equals one run."""
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    _run(monkeypatch, country, 100, "2024-01-01", "2025-12-31", long_dir)
    _first_run(monkeypatch, country, 100, "2024-01-01", "2024-12-31", home, dataset)
    _resume(monkeypatch, home, "2025-12-31", dataset)
    assert_same_dataset(long_dir, dataset)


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
    _run(monkeypatch, country, population, "2025-01-01", "2025-09-30", long_dir)
    day = _pick_open_stay_day(long_dir / "cif")
    with capsys.disabled():
        print(
            f"\n[{country}] first end {day}: inside an open inpatient stay, not a month end, inside a pregnancy period"
        )
    _first_run(monkeypatch, country, population, "2025-01-01", day.isoformat(), home, dataset)
    _resume(monkeypatch, home, "2025-09-30", dataset)
    assert_same_dataset(long_dir, dataset)


def _births(cif: Path) -> dict[str, date]:
    """The date of birth of every patient born during the run (``mother_patient_id``), by patient id."""
    born: dict[str, date] = {}
    for path in (cif / "structural" / "patients").glob("*.json"):
        patient = json.loads(path.read_text(encoding="utf-8"))["patient"]
        if patient.get("mother_patient_id"):
            born[patient["patient_id"]] = date.fromisoformat(patient["date_of_birth"])
    assert all(len(pid) == len("POP-000000") for pid in born), born
    return born


# a population with a birth on each side of the first end of test_births_on_both_sides
_BIRTHS_POPULATION = {"US": 600, "JP": 900}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_births_on_both_sides(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A default resume with births before and after the first end equals one run (Issue #4764).

    A child born in a resumed run is numbered after every person of the saved population and a child born before
    keeps its id: the ids are those of one run, and the delta deletes no Patient.
    """
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    population, day = _BIRTHS_POPULATION[country], date(2025, 6, 30)
    _run(monkeypatch, country, population, "2024-01-01", "2025-12-31", long_dir)
    born = _births(long_dir / "cif")
    assert any(d <= day for d in born.values()) and any(d > day for d in born.values()), (
        f"no birth on each side of {day}: {born}; raise the population in the test"
    )
    _first_run(monkeypatch, country, population, "2024-01-01", day.isoformat(), home, dataset)
    before = _births(dataset / "cif")
    assert before == {pid: d for pid, d in born.items() if d <= day}
    _resume(monkeypatch, home, "2025-12-31", dataset)
    assert_same_dataset(long_dir, dataset)
    assert _births(dataset / "cif") == born
    deleted = home / "deltas" / "2025-12-31" / "fhir_r4" / "_deleted.ndjson"
    assert not deleted.is_file() or '"Patient"' not in deleted.read_text(encoding="utf-8")


def test_health_checkup_module_across_a_new_year(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, select_all) -> None:
    """JP with the health-checkup module on, saved in September 2024 and resumed into August 2025, equals one run.

    The CLI has no option for opt-in modules, so the module is switched on at the configuration.
    """
    monkeypatch.setattr(SimulatorConfig, "module_enabled", lambda self, name, default=False: name == "health_checkup")
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    _run(monkeypatch, "JP", 100, "2024-01-01", "2025-08-31", long_dir)
    fiscal_years = sorted(
        path.name.rsplit("-", 1)[1].removesuffix(".json")
        for path in (long_dir / "cif" / "structural" / "patients").glob("CHK-*.json")
    )
    assert set(fiscal_years) == {"2024", "2025"}, "raise the population: a fiscal year holds no checkup"
    _first_run(monkeypatch, "JP", 100, "2024-01-01", "2024-09-15", home, dataset)
    _resume(monkeypatch, home, "2025-08-31", dataset)
    assert_same_dataset(long_dir, dataset)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_chain_of_three(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Saved at 2024-12-31 and resumed three times in a row (the second end is not a month end) to 2025-12-31,
    the deltas applied in order equal one run to 2025-12-31 (Issue #5132)."""
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    _run(monkeypatch, country, 100, "2024-01-01", "2025-12-31", long_dir)
    _first_run(monkeypatch, country, 100, "2024-01-01", "2024-12-31", home, dataset)
    for end in ("2025-03-31", "2025-07-17", "2025-12-31"):
        _resume(monkeypatch, home, end, dataset)
    assert_same_dataset(long_dir, dataset)


def test_csv_only_resume_delta_equals_long_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With --format csv the delta holds cif/ and csv/ but no fhir_r4/, and applying it equals a long csv run."""
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    base = ["--country", "US", "-p", "100", "-s", "42", "--start", "2025-01-01"]
    _main(monkeypatch, *base, "--end", "2025-03-31", "--format", "csv", "-o", str(long_dir))
    _main(monkeypatch, *base, "--end", "2025-02-28", "--format", "csv", "--save-state", str(home))
    shutil.copytree(home / "deltas" / "2025-02-28", dataset)
    _main(monkeypatch, "--resume", str(home), "--end", "2025-03-31")
    delta = home / "deltas" / "2025-03-31"
    assert (delta / "cif").is_dir() and (delta / "csv").is_dir()
    assert not (delta / "fhir_r4").exists()
    apply_delta(dataset, delta)
    assert_same_dataset(long_dir, dataset)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_resume_keeps_the_vaccination_history(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The doses dated up to the first end date are the same after a resume to a later one (Issue #5163)."""
    home, dataset = tmp_path / "H", tmp_path / "dataset"
    _first_run(monkeypatch, country, 200, "2024-01-01", "2024-12-31", home, dataset)
    before = _doses_up_to(dataset / "cif", "2024-12-31")
    assert any(before.values())
    _resume(monkeypatch, home, "2025-06-30", dataset)
    after = _doses_up_to(dataset / "cif", "2024-12-31")
    assert {pid: after.get(pid) for pid in before} == before


def _doses_up_to(cif: Path, day: str) -> dict[str, list[tuple[str, ...]]]:
    """Each patient's doses dated on or before ``day``: the union of what the CIF records hold, since a
    record carries the doses known by its own date (Issue #5177)."""
    fields = (
        "occurrence_date",
        "vaccine_cvx",
        "lot_number",
        "status",
        "dose_number",
        "encounter_id",
        "administered_by",
    )
    out: dict[str, set[tuple[str, ...]]] = {}
    for path in (cif / "structural" / "patients").glob("*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        out.setdefault(record["patient"]["patient_id"], set()).update(
            tuple(str(dose.get(key)) for key in fields)
            for dose in record["immunizations"]
            if dose["occurrence_date"] <= day
        )
    return {pid: sorted(doses) for pid, doses in out.items()}
