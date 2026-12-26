"""Resume equivalence over several resumes, and the vaccination history a resume keeps (Issues #5132, #5163).

Each case runs the CLI in-process, once straight to the final end and once as a first run with ``--save-state``
followed by one or more ``--resume`` runs, applies each delta to a copy of the first run's output and compares the
result with the long run (FHIR by resource, CIF by file with the wall-clock fields masked, CSV by row). The helpers
are in ``tests/support/resume_runs.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.support.outputs import assert_same_dataset
from tests.support.resume_runs import first_run, resume, run


@pytest.mark.parametrize("country", ["US", "JP"])
def test_chain_of_three(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Saved at 2024-12-31 and resumed three times in a row (the second end is not a month end) to 2025-12-31,
    the deltas applied in order equal one run to 2025-12-31 (Issue #5132)."""
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    run(monkeypatch, country, 100, "2024-01-01", "2025-12-31", long_dir)
    first_run(monkeypatch, country, 100, "2024-01-01", "2024-12-31", home, dataset)
    for end in ("2025-03-31", "2025-07-17", "2025-12-31"):
        resume(monkeypatch, home, end, dataset)
    assert_same_dataset(long_dir, dataset)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_resume_keeps_the_vaccination_history(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The doses dated up to the first end date are the same after a resume to a later one (Issue #5163)."""
    home, dataset = tmp_path / "H", tmp_path / "dataset"
    first_run(monkeypatch, country, 200, "2024-01-01", "2024-12-31", home, dataset)
    before = _doses_up_to(dataset / "cif", "2024-12-31")
    assert any(before.values())
    resume(monkeypatch, home, "2025-06-30", dataset)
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
