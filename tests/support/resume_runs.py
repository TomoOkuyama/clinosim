"""In-process CLI runs shared by the resume equivalence tests (Issue #5145).

A first run with ``--save-state``, ``--resume`` runs whose deltas are applied to a copy of the first run's output,
and the long run over the whole period that the copy is compared with. The test files are
``tests/integration/simulator/test_resume_equivalence*.py``, cut by topic so that each fits in one CI worker.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from clinosim.simulator import cli
from tests.support.outputs import apply_delta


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
