"""In-process CLI runs shared by the resume equivalence tests (Issue #5145).

A first run with ``--save-state``, ``--resume`` runs whose deltas are applied to a copy of the first run's output,
and the long run over the whole period that the copy is compared with. The test files are
``tests/integration/simulator/test_resume_equivalence*.py``, cut by topic so that no one CI worker holds them all.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

from clinosim.simulator import cli
from tests.support.outputs import apply_delta, assert_same_dataset


def main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *args])
    cli.main()


def run(
    monkeypatch: pytest.MonkeyPatch, country: str, population: int, start: str, end: str, out: Path, *extra: str
) -> None:
    """One first-style run of ``country`` from ``start`` to ``end`` with seed 42, FHIR R4 and CSV into ``out``."""
    args = ["--country", country, "-p", str(population), "-s", "42", "--start", start, "--end", end]
    main(monkeypatch, *args, "--format", "fhir-r4", "csv", "-o", str(out), *extra)


def first_run(
    monkeypatch: pytest.MonkeyPatch, country: str, population: int, start: str, end: str, home: Path, dataset: Path
) -> None:
    """Run the first run into ``home`` and copy its output (``home/deltas/<end>``) to ``dataset``."""
    args = ["--country", country, "-p", str(population), "-s", "42", "--start", start, "--end", end]
    main(monkeypatch, *args, "--format", "fhir-r4", "csv", "--save-state", str(home))
    shutil.copytree(home / "deltas" / end, dataset)


def resume(monkeypatch: pytest.MonkeyPatch, home: Path, end: str, dataset: Path) -> None:
    """Resume ``home`` to ``end`` and apply the delta of that run to ``dataset``."""
    main(monkeypatch, "--resume", str(home), "--end", end)
    apply_delta(dataset, home / "deltas" / end)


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


def check_births_on_both_sides(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that a default resume with births before and after the first end equals one run (Issue #4764).

    Both ``test_births_on_both_sides`` files call this, one per country so that each has its own CI worker. A child
    born in a resumed run is numbered after every person of the saved population and a child born before keeps its
    id: the ids are those of one run, and the delta deletes no Patient.
    """
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    population, day = _BIRTHS_POPULATION[country], date(2025, 6, 30)
    run(monkeypatch, country, population, "2024-01-01", "2025-12-31", long_dir)
    born = _births(long_dir / "cif")
    assert any(d <= day for d in born.values()) and any(d > day for d in born.values()), (
        f"no birth on each side of {day}: {born}; raise the population in the test"
    )
    first_run(monkeypatch, country, population, "2024-01-01", day.isoformat(), home, dataset)
    before = _births(dataset / "cif")
    assert before == {pid: d for pid, d in born.items() if d <= day}
    resume(monkeypatch, home, "2025-12-31", dataset)
    assert_same_dataset(long_dir, dataset)
    assert _births(dataset / "cif") == born
    deleted = home / "deltas" / "2025-12-31" / "fhir_r4" / "_deleted.ndjson"
    assert not deleted.is_file() or '"Patient"' not in deleted.read_text(encoding="utf-8")
