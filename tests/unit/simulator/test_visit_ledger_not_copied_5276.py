"""The visit ledger grows with every visit, so no per-record step copies it (Issue #5276)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator.record_collect import collect_record
from clinosim.types.patient import OutpatientVisitLedger

pytestmark = pytest.mark.unit


class _Uncopyable(OutpatientVisitLedger):
    """A ledger that refuses to be copied, by deepcopy or by ``dataclasses.asdict``."""

    def __deepcopy__(self, _memo: dict[int, Any]) -> OutpatientVisitLedger:
        raise AssertionError("the visit ledger was copied")

    def __getattribute__(self, name: str) -> Any:
        if name == "medication_timeline":
            raise AssertionError("the visit ledger was read field by field")
        return super().__getattribute__(name)


def test_a_collected_record_shares_the_ledger(record_factory: Callable[..., Any]) -> None:
    record = record_factory()
    live, ledger = record.patient, _Uncopyable()
    live.visit_ledger = ledger
    records: list[Any] = []
    collect_record(records, record)
    assert records == [record]
    assert record.patient is not live
    assert record.patient.visit_ledger is ledger


def test_the_cif_is_written_without_reading_the_ledger(record_factory: Callable[..., Any]) -> None:
    record = record_factory()
    plain = cif_record_dict(record)
    patient, ledger = record.patient, _Uncopyable()
    patient.visit_ledger = ledger
    assert cif_record_dict(record) == plain
    assert "visit_ledger" not in plain["patient"]
    assert record.patient is patient
    assert patient.visit_ledger is ledger
