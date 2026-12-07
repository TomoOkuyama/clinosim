"""A discharge dated after the snapshot day is a record violation (Issue #4418, AD-32).

A stay that would end after the snapshot is open at it (no discharge, in progress); an
encounter completed after the snapshot day is flagged by ``encounter.discharge_after_snapshot``,
for a CIF record (``discharge_datetime``) and for a FHIR record (``Encounter.period.end``).
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from clinosim.modules.encounter import load_temporal_allowances
from tests.invariants import registry
from tests.invariants.cif import RecordView, sample_record
from tests.invariants.fhir import records_from_resources, sample_resources

pytestmark = pytest.mark.unit

SNAPSHOT = date(2025, 8, 3)
RULE = "encounter.discharge_after_snapshot"


def _rules(rec: dict[str, Any]) -> list[str]:
    view = RecordView.of(rec, SNAPSHOT, load_temporal_allowances())
    return sorted(v.rule for v in registry.check_record(view) if v.rule == RULE)


def _discharged(when: str | None) -> dict[str, Any]:
    rec = sample_record()
    rec["encounters"][0]["discharge_datetime"] = when
    return rec


def test_a_discharge_the_day_after_the_snapshot_is_flagged() -> None:
    assert _rules(_discharged("2025-08-04T09:00:00")) == [RULE]


def test_a_discharge_on_the_snapshot_day_passes() -> None:
    assert _rules(_discharged("2025-08-03T23:59:59")) == []


def test_a_stay_open_at_the_snapshot_passes() -> None:
    assert _rules(_discharged(None)) == []


def test_no_snapshot_no_check() -> None:
    view = RecordView.of(_discharged("2030-01-01T00:00:00"), None, load_temporal_allowances())
    assert [v for v in registry.check_record(view) if v.rule == RULE] == []


def test_the_rule_is_registered() -> None:
    assert RULE in registry.rule_ids()


def _fhir_rules(period_end: str | None) -> list[str]:
    res = sample_resources()
    (imp,) = [e for e in res["Encounter"] if e["id"] == "enc-imp"]
    if period_end is None:
        del imp["period"]["end"]
    else:
        imp["period"]["end"] = period_end
    return sorted(
        v.rule
        for record in records_from_resources(res)
        for v in registry.check_record(RecordView.of(record, date(2026, 6, 30), {"microbiology_report": 72.0}))
        if v.rule == RULE
    )


def test_a_finished_encounter_ending_after_the_snapshot_day_is_flagged_in_fhir() -> None:
    assert _fhir_rules("2026-07-01T09:00:00Z") == [RULE]


def test_a_finished_encounter_ending_on_the_snapshot_day_passes_in_fhir() -> None:
    assert _fhir_rules("2026-06-30T12:00:00Z") == []


def test_an_encounter_without_period_end_passes_in_fhir() -> None:
    assert _fhir_rules(None) == []
