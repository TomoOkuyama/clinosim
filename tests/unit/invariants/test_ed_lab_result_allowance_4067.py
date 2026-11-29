"""An ED lab result issued after the ED bridge Encounter ended (Issue #4067).

A patient admitted through the emergency department has two FHIR Encounters:
the ED bridge and the inpatient stay. A specimen collected in the ED belongs to
the bridge (its order, specimen, Observation and DiagnosticReport), also when
the laboratory reports it after the patient has moved to the ward. The
allowance table (``encounter/reference_data/rules/temporal_allowances.yaml``)
lets such a result follow the end of an emergency Encounter by at most the
routine lab turnaround cap of the hospital configuration (2 hours); the tests
read the real table, so they assert the stated rule.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from clinosim.modules.encounter import load_temporal_allowances
from tests.invariants import registry
from tests.invariants.cif import RecordView, sample_order, sample_record
from tests.invariants.fhir import ED_ENC, find, records_from_resources, sample_resources

SNAPSHOT = date(2026, 6, 30)
_ED = {"reference": "Encounter/enc-ed"}


@pytest.fixture(autouse=True)
def _fresh_table():
    load_temporal_allowances.cache_clear()
    yield
    load_temporal_allowances.cache_clear()


def _violations(resources: dict[str, list[dict[str, Any]]]) -> list[registry.Violation]:
    allowances = load_temporal_allowances()
    return [
        v
        for record in records_from_resources(resources)
        for v in registry.check_record(RecordView.of(record, SNAPSHOT, allowances))
    ]


def _ed_draw(issued: str) -> dict[str, list[dict[str, Any]]]:
    """The sample stay with its CRP drawn in the ED at 08:00 (bridge 06:30-10:00), issued at ``issued``."""
    res = sample_resources()
    collected = "2025-08-01T08:00:00Z"
    sr = find(res, "ServiceRequest", "sr-1")
    sr.update(encounter=dict(_ED), authoredOn=collected)
    find(res, "Specimen", "spec-1")["collection"] = {"collectedDateTime": collected}
    find(res, "Observation", "lab-1").update(encounter=dict(_ED), effectiveDateTime=collected, issued=issued)
    find(res, "DiagnosticReport", "dr-lab").update(encounter=dict(_ED), effectiveDateTime=collected, issued=issued)
    return res


def test_the_table_allows_a_lab_result_after_an_emergency_encounter_by_two_hours() -> None:
    lab = load_temporal_allowances()["lab_result"]
    assert lab.hours_for("emergency") == 2.0
    assert lab.hours_for("outpatient") == 2.0  # the outpatient row is unchanged
    assert lab.hours_for("inpatient") == 0.0


def test_an_ed_result_reported_after_the_move_to_the_ward_stays_on_the_bridge() -> None:
    assert _violations(_ed_draw("2025-08-01T11:30:00Z")) == []  # 90 minutes after the bridge ended
    assert _violations(_ed_draw("2025-08-01T12:00:00Z")) == []  # the bound itself


def test_an_ed_result_later_than_the_bound_is_still_a_violation() -> None:
    (v,) = _violations(_ed_draw("2025-08-01T12:30:00Z"))
    assert (v.rule, v.encounter_id, v.item) == ("window.after_end", ED_ENC, "lab_result L1")


def test_an_inpatient_result_after_the_discharge_gets_no_allowance() -> None:
    result = {"result_datetime": "2025-08-05T12:00:00", "lab_name": "CRP"}  # one hour after the discharge
    rec = sample_record(orders=[sample_order("L1", "2025-08-05T09:00:00", result=result)])
    rules = [v.rule for v in registry.check_record(RecordView.of(rec, SNAPSHOT, load_temporal_allowances()))]
    assert rules == ["window.after_end"]
