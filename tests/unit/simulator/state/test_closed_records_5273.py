"""A resume does not build the record of a finished visit again, unless something about it changed (Issue #5273)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from clinosim.simulator.state.delta import RecordInputs, WorkingRecords, record_inputs
from clinosim.simulator.state.ledger import create_ledger
from clinosim.types.output import CIFDataset, CIFMetadata

pytestmark = pytest.mark.unit

BASE_END, END = date(2025, 6, 30), date(2025, 12, 31)


@pytest.fixture
def dataset(record_factory: Callable[..., Any]) -> CIFDataset:
    """A dataset of one record."""
    return CIFDataset(metadata=CIFMetadata(country="US"), patients=[record_factory()])


def _files(cif: Path) -> list[str]:
    return sorted(p.stem for p in (cif / "structural" / "patients").iterdir())


def _state(directory: Path, inputs: RecordInputs, next_change: str | None) -> Path:
    """The ledger of the run that gave ``inputs``, with one next-change date for every record."""
    directory.mkdir()
    with create_ledger(directory) as ledger:
        for key, (patient, digest) in inputs.digests.items():
            ledger.set_record(key, patient, b"output", digest, inputs.rows[key])
            ledger.set_record_contribution(key, patient, {}, next_change)
    return directory


def _base(tmp_path: Path, dataset: CIFDataset) -> RecordInputs:
    return WorkingRecords(dataset, tmp_path / "base").inputs(None, "US", BASE_END)


def test_the_inputs_are_those_of_the_files(tmp_path: Path, dataset: CIFDataset) -> None:
    inputs = _base(tmp_path, dataset)
    assert _files(tmp_path / "base") == list(inputs.digests)
    assert record_inputs(tmp_path / "base", "US", BASE_END) == inputs


@pytest.mark.parametrize(
    ("next_change", "built"),
    [("", False), ("2026-01-01", False), ("2025-12-31", True), (None, True)],
)
def test_a_record_is_built_when_its_date_has_come_or_is_unknown(
    tmp_path: Path, dataset: CIFDataset, next_change: str | None, built: bool
) -> None:
    before = _base(tmp_path, dataset)
    working = WorkingRecords(dataset, tmp_path / "now")
    now = working.inputs(_state(tmp_path / "s", before, next_change), "US", END)
    assert now.rows == before.rows
    assert _files(tmp_path / "now") == (list(before.rows) if built else [])
    working.write(before.rows)  # an export that needs the file gets it
    assert _files(tmp_path / "now") == list(before.rows)


def test_a_record_is_built_when_its_patient_reads_differently(tmp_path: Path, dataset: CIFDataset) -> None:
    before = _base(tmp_path, dataset)
    state = _state(tmp_path / "s", before, "")
    dataset.patients[0].patient.date_of_death = date(2025, 11, 3)
    now = WorkingRecords(dataset, tmp_path / "now").inputs(state, "US", END)
    (key,) = before.rows
    assert _files(tmp_path / "now") == [key]
    assert now.rows[key].content != before.rows[key].content
    assert now.rows[key].extract["patient"]["date_of_death"] == "2025-11-03"
