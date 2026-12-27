"""Issue #5282: a collected record keeps the patient as they were at its own visit."""

from __future__ import annotations

import pytest

from clinosim.simulator.record_collect import collect_record
from clinosim.types.patient import ChronicCondition
from tests.factories import build_record

pytestmark = pytest.mark.unit


def test_a_later_condition_does_not_reach_a_collected_record() -> None:
    record = build_record("POP-000001")
    record.patient.chronic_conditions = [ChronicCondition(code="I10")]
    live = record.patient  # the profile the person keeps across the visits of the year
    collected: list = []
    collect_record(collected, record)
    assert collected == [record]
    live.chronic_conditions.append(ChronicCondition(code="N18.3"))  # a later visit adds CKD
    assert [c.code for c in record.patient.chronic_conditions] == ["I10"]


def test_the_record_holds_its_own_profile_but_the_persons_visit_ledger() -> None:
    record = build_record("POP-000002")
    before = record.patient
    collect_record([], record)
    assert record.patient is not before
    assert record.patient.visit_ledger is before.visit_ledger


def test_a_record_without_a_patient_is_still_collected() -> None:
    class _Bare:
        patient = None

    bare = _Bare()
    collected: list = []
    collect_record(collected, bare)
    assert collected == [bare]
