"""Issue #4763: the cohort check that no two encounters of one patient overlap."""

from __future__ import annotations

import pytest

from tests.invariants.encounter_overlap import overlapping_pairs

pytestmark = pytest.mark.unit


def _enc(eid: str, start: str, end: str | None, patient: str = "P1", source: str = "") -> dict:
    return {
        "encounter_id": eid,
        "patient_id": patient,
        "admission_datetime": f"2025-12-13T{start}:00",
        "discharge_datetime": f"2025-12-13T{end}:00" if end else None,
        "admit_source_encounter_id": source,
    }


def test_a_visit_inside_an_ed_visit_is_a_pair_across_records() -> None:
    records = [{"encounters": [_enc("ED", "10:02", "13:08")]}, {"encounters": [_enc("V", "10:42", "10:54")]}]
    assert overlapping_pairs(records) == [("P1", "ED", "V")]


def test_touching_periods_other_patients_and_admission_from_the_ed_are_not_pairs() -> None:
    records = [
        {"encounters": [_enc("A", "10:00", "11:00")]},
        {"encounters": [_enc("B", "11:00", "12:00")]},
        {"encounters": [_enc("C", "10:30", "11:30", patient="P2")]},
        {"encounters": [_enc("ED", "09:00", "12:00", patient="P3")]},
        {"encounters": [_enc("IP", "10:00", None, patient="P3", source="ED")]},
    ]
    assert overlapping_pairs(records) == []


def test_an_open_encounter_overlaps_a_later_visit() -> None:
    records = [{"encounters": [_enc("IP", "08:00", None)]}, {"encounters": [_enc("V", "10:00", "10:20")]}]
    assert overlapping_pairs(records) == [("P1", "IP", "V")]
