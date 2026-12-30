"""The first run with the deltas of its resumes applied in order equals one run over the whole period (Issue #5145).

This file holds the single-resume cases: the reference case, CSV only and the health-checkup module.

Each case runs the CLI in-process, once straight to the final end and once as a first run with ``--save-state``
followed by one or more ``--resume`` runs, applies each delta to a copy of the first run's output and compares the
result with the long run (FHIR by resource, CIF by file with the wall-clock fields masked, CSV by row). The helpers
are in ``tests/support/resume_runs.py``.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from clinosim.types.config import SimulatorConfig
from tests.support.outputs import apply_delta, assert_same_dataset
from tests.support.resume_runs import first_run, main, resume, run


@pytest.mark.parametrize("country", ["US", "JP"])
def test_reference_case(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Saved at 2024-12-31 (a month end, then a new year on resume) and resumed to 2025-12-31 equals one run."""
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    run(monkeypatch, country, 100, "2024-01-01", "2025-12-31", long_dir)
    first_run(monkeypatch, country, 100, "2024-01-01", "2024-12-31", home, dataset)
    resume(monkeypatch, home, "2025-12-31", dataset)
    assert_same_dataset(long_dir, dataset)


def test_health_checkup_module_across_a_new_year(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, select_all) -> None:
    """JP with the health-checkup module on, saved in September 2024 and resumed into August 2025, equals one run.

    The CLI has no option for opt-in modules, so the module is switched on at the configuration.
    """
    monkeypatch.setattr(
        SimulatorConfig, "is_module_enabled", lambda self, name, default=False: name == "health_checkup"
    )
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    run(monkeypatch, "JP", 100, "2024-01-01", "2025-08-31", long_dir)
    fiscal_years = sorted(
        path.name.rsplit("-", 1)[1].removesuffix(".json")
        for path in (long_dir / "cif" / "structural" / "patients").glob("CHK-*.json")
    )
    assert set(fiscal_years) == {"2024", "2025"}, "raise the population: a fiscal year holds no checkup"
    first_run(monkeypatch, "JP", 100, "2024-01-01", "2024-09-15", home, dataset)
    resume(monkeypatch, home, "2025-08-31", dataset)
    assert_same_dataset(long_dir, dataset)


def test_csv_only_resume_delta_equals_long_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With --format csv the delta holds cif/ and csv/ but no fhir_r4/, and applying it equals a long csv run."""
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    base = ["--country", "US", "-p", "100", "-s", "42", "--start", "2025-01-01"]
    main(monkeypatch, *base, "--end", "2025-03-31", "--format", "csv", "-o", str(long_dir))
    main(monkeypatch, *base, "--end", "2025-02-28", "--format", "csv", "--save-state", str(home))
    shutil.copytree(home / "deltas" / "2025-02-28", dataset)
    main(monkeypatch, "--resume", str(home), "--end", "2025-03-31")
    delta = home / "deltas" / "2025-03-31"
    assert (delta / "cif").is_dir() and (delta / "csv").is_dir()
    assert not (delta / "fhir_r4").exists()
    apply_delta(dataset, delta)
    assert_same_dataset(long_dir, dataset)
