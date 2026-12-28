"""The ledger of written resources: digests, the SQLite file per patient, and the merge of a subset run."""

from __future__ import annotations

from pathlib import Path

import pytest

from clinosim.simulator.state.checkpoint import StateError
from clinosim.simulator.state.ledger import (
    LEDGER_FILE,
    check_ledger_readable,
    create_ledger,
    deleted_resources,
    merge_ledger,
    open_ledger,
    resource_hash,
)

DIGEST_A, DIGEST_B = b"a" * 32, b"b" * 32


def test_resource_hash_ignores_last_updated():
    a = {"resourceType": "Patient", "id": "p1", "meta": {"lastUpdated": "2026-01-01T00:00:00Z"}}
    b = {"resourceType": "Patient", "id": "p1", "meta": {"lastUpdated": "2030-05-05T00:00:00Z"}}
    c = {"resourceType": "Patient", "id": "p1"}
    d = {"resourceType": "Patient", "id": "p1", "meta": {"lastUpdated": "x", "profile": ["u"]}}
    assert resource_hash(a) == resource_hash(b) == resource_hash(c)
    assert resource_hash(d) != resource_hash(c)
    assert len(resource_hash(a)) == 32
    assert "meta" in d and "lastUpdated" in d["meta"]  # the input is not modified


def _ledger(directory: Path, fhir: list[tuple[str, str, str]], records: dict[str, str]) -> Path:
    """A ledger in ``directory`` with ``(type, id, patient)`` resources and records by key with their patient."""
    directory.mkdir()
    with create_ledger(directory) as ledger:
        for rtype, rid, patient in fhir:
            ledger.own_resource(rtype, rid, patient)
            ledger.set_resource_digest(rtype, rid, DIGEST_A)
        for key, patient in records.items():
            ledger.set_record(key, patient, DIGEST_A)
            ledger.set_record_contribution(key, patient, {"summary": None}, "")
            ledger.set_patient_next_change(patient, "")
    return directory


def _rows(directory: Path) -> set[tuple[str, str, str]]:
    with open_ledger(directory) as ledger:
        return {(t, i, p) for t, i, p, _ in ledger.fhir_rows()}


def test_shared_types_belong_to_no_patient(tmp_path: Path):
    one = _ledger(tmp_path / "one", [("Organization", "o", "P1"), ("Patient", "P1", "P1")], {})
    assert _rows(one) == {("Organization", "o", ""), ("Patient", "P1", "P1")}


def test_resources_written_in_several_parts_are_one_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A run holds a number of resources in memory; where it writes them out makes no difference."""
    steps = [
        ("Condition", "c", "P1", "early"),
        ("Patient", "P1", "P1", "early"),
        ("Condition", "c", "P1", "late"),
        ("Patient", "P1", "P1", "early"),
        ("Organization", "o", "P1", "late"),
        ("Observation", "x", "P2", ""),
        ("Observation", "x", "P2", "late"),
    ]
    rows = {}
    for held in (1, 2, 1000):
        monkeypatch.setattr("clinosim.simulator.state.ledger._RESOURCES_HELD", held)
        directory = tmp_path / str(held)
        directory.mkdir()
        with create_ledger(directory) as ledger:
            for n, (rtype, rid, patient, record) in enumerate(steps):
                ledger.own_resource(rtype, rid, patient, record)
                if n < 2:
                    ledger.digest_resource({"resourceType": rtype, "id": rid})
            ledger.set_resource_digest("Device", "unnamed", DIGEST_B)
            assert ledger.resource_record("Condition", "c") == "early"
        with open_ledger(directory) as ledger:
            rows[held] = ledger.db.execute("SELECT * FROM fhir ORDER BY type, id").fetchall()
    digest = {r: resource_hash({"resourceType": r, "id": i}) for r, i in (("Condition", "c"), ("Patient", "P1"))}
    assert rows[1] == rows[2] == rows[1000]
    assert rows[1] == [
        ("Condition", "c", "P1", "early", digest["Condition"], 1),
        ("Device", "unnamed", "", "", DIGEST_B, 0),
        ("Observation", "x", "P2", "", b"", 1),
        ("Organization", "o", "", "", b"", 0),
        ("Patient", "P1", "P1", "early", digest["Patient"], 0),
    ]


def test_the_first_owner_is_kept(tmp_path: Path):
    one = _ledger(tmp_path / "one", [("Device", "d", ""), ("Device", "d", "P1")], {})
    assert _rows(one) == {("Device", "d", "")}


def test_a_subset_reports_only_its_own_patients_as_deleted(tmp_path: Path):
    before = _ledger(
        tmp_path / "before",
        [("Encounter", "e1", "P1"), ("Encounter", "e2", "P2"), ("Practitioner", "d1", "P1")],
        {"r1": "P1", "r2": "P2"},
    )
    now = _ledger(tmp_path / "now", [], {})
    assert deleted_resources(before, now, {"P1"}) == [("Encounter", "e1", "P1")]
    assert deleted_resources(before, now, set()) == []
    assert deleted_resources(before, now, None) == [
        ("Encounter", "e1", "P1"),
        ("Encounter", "e2", "P2"),
        ("Practitioner", "d1", ""),
    ]


def test_merge_replaces_the_rows_of_the_exported_patients(tmp_path: Path):
    before = _ledger(
        tmp_path / "before",
        [("Encounter", "e1", "P1"), ("Encounter", "e2", "P2"), ("Practitioner", "d1", "P1")],
        {"r1": "P1", "r2": "P2"},
    )
    run = _ledger(tmp_path / "run", [("Encounter", "e3", "P1"), ("Location", "w", "P1")], {"r3": "P1"})
    after = tmp_path / "after"
    after.mkdir()
    merge_ledger(before, run, after, {"P1"})
    assert _rows(after) == {
        ("Encounter", "e2", "P2"),
        ("Encounter", "e3", "P1"),
        ("Practitioner", "d1", ""),  # shared: kept although the subset no longer refers to it
        ("Location", "w", ""),
    }
    with open_ledger(after) as ledger:
        assert ledger.record_digests() == {"r2": DIGEST_A, "r3": DIGEST_A}
        assert ledger.record_digests({"P2"}) == {"r2": DIGEST_A}
        assert [p for p, _ in ledger.record_contributions()] == ["P1", "P2"]


def test_merge_of_a_full_run_is_the_run_ledger(tmp_path: Path):
    before = _ledger(tmp_path / "before", [("Encounter", "e1", "P1")], {"r1": "P1"})
    run = _ledger(tmp_path / "run", [("Encounter", "e2", "P2")], {"r2": "P2"})
    after = tmp_path / "after"
    after.mkdir()
    merge_ledger(before, run, after, None)
    assert (after / LEDGER_FILE).read_bytes() == (run / LEDGER_FILE).read_bytes()


def test_missing_and_damaged_ledgers_are_state_errors(tmp_path: Path):
    with pytest.raises(StateError, match="no ledger"):
        open_ledger(tmp_path)
    with pytest.raises(StateError, match="new HOME"):
        check_ledger_readable(tmp_path)
    with create_ledger(tmp_path) as ledger:
        ledger.set_resource_digest("Patient", "p", DIGEST_B)
    check_ledger_readable(tmp_path)
    (tmp_path / LEDGER_FILE).write_bytes(b"not a database" * 100)
    with pytest.raises(StateError, match="cannot be read"):
        check_ledger_readable(tmp_path)
