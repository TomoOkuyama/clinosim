"""Resume equivalence with births before and after the first end (Issue #4764).

Each case runs the CLI in-process, once straight to the final end and once as a first run with ``--save-state``
followed by one or more ``--resume`` runs, applies each delta to a copy of the first run's output and compares the
result with the long run (FHIR by resource, CIF by file with the wall-clock fields masked, CSV by row). The helpers
are in ``tests/support/resume_runs.py``.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tests.support.outputs import assert_same_dataset
from tests.support.resume_runs import first_run, resume, run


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
