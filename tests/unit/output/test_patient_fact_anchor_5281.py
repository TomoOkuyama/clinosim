"""Issue #5281: a fact the patient has one of is recorded at their earliest contact, whichever records exist."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clinosim.modules.output.cif_reader import CIFReader
from clinosim.modules.output.fhir_r4.export_facts import ExportFacts

pytestmark = pytest.mark.unit


def _keyed(patient_id: str, key: str, start: str) -> tuple[str, dict]:
    """One ``(record key, record dict)`` pair of ``patient_id`` whose single encounter starts at ``start``."""
    return (
        key,
        {
            "patient": {"patient_id": patient_id, "sex": "M"},
            "encounters": [
                {
                    "encounter_id": key,
                    "encounter_type": "outpatient",
                    "admission_datetime": start,
                    "attending_physician_id": "DR-1",
                }
            ],
            "orders": [],
        },
    )


def _anchors(pairs: list[tuple[str, dict]]) -> dict[str, str]:
    """The first record of each patient in the order an export writes them."""
    facts = ExportFacts()
    for key, record in pairs:
        facts.add_record(key, record)
    found: dict[str, str] = {}
    for key in facts.order():
        found.setdefault(facts.patients[key], key)
    return found


def test_the_anchor_is_the_earliest_record_not_the_first_key() -> None:
    pairs = [
        _keyed("P1", "ENC-A", "2025-07-02T09:00:00"),
        _keyed("P1", "ENC-B", "2025-01-20T09:00:00"),
        _keyed("P2", "ENC-C", "2025-03-05T09:00:00"),
    ]
    assert _anchors(pairs) == {"P1": "ENC-B", "P2": "ENC-C"}


def test_a_later_record_does_not_move_the_anchor() -> None:
    before = [_keyed("P1", "ENC-B", "2025-01-20T09:00:00"), _keyed("P1", "ENC-D", "2025-05-01T09:00:00")]
    after = [*before, _keyed("P1", "ENC-A", "2025-11-30T09:00:00")]  # a later visit whose key sorts first
    assert _anchors(before) == _anchors(after) == {"P1": "ENC-B"}


def test_a_record_without_a_patient_id_is_still_written() -> None:
    key, record = _keyed("", "ENC-A", "2025-01-20T09:00:00")
    record["patient"] = {}
    assert _anchors([(key, record)]) == {"": "ENC-A"}


def test_the_reader_yields_the_anchor_records_first(tmp_path: Path) -> None:
    structural = tmp_path / "structural" / "patients"
    structural.mkdir(parents=True)
    for key, record in (
        _keyed("P1", "ENC-A", "2025-07-02T09:00:00"),
        _keyed("P1", "ENC-B", "2025-01-20T09:00:00"),
        _keyed("P2", "ENC-C", "2025-03-05T09:00:00"),
    ):
        (structural / f"{key}.json").write_text(json.dumps(record), encoding="utf-8")
    reader = CIFReader(str(tmp_path))
    assert [key for key, _ in reader.iter_records()] == ["ENC-A", "ENC-B", "ENC-C"]
    assert [key for key, _ in reader.iter_records(["ENC-B", "ENC-A"])] == ["ENC-B", "ENC-A"]
