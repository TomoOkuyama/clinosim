"""The ledger of written resources: hashing, the SQLite file and the FHIR scan."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clinosim.simulator.state.checkpoint import StateError
from clinosim.simulator.state.ledger import (
    LEDGER_FILE,
    Ledger,
    fhir_ledger,
    read_ledger,
    resource_hash,
    write_ledger,
)


def test_resource_hash_ignores_last_updated():
    a = {"resourceType": "Patient", "id": "p1", "meta": {"lastUpdated": "2026-01-01T00:00:00Z"}}
    b = {"resourceType": "Patient", "id": "p1", "meta": {"lastUpdated": "2030-05-05T00:00:00Z"}}
    c = {"resourceType": "Patient", "id": "p1"}
    d = {"resourceType": "Patient", "id": "p1", "meta": {"lastUpdated": "x", "profile": ["u"]}}
    assert resource_hash(a) == resource_hash(b) == resource_hash(c)
    assert resource_hash(d) != resource_hash(c)
    assert len(resource_hash(a)) == 64
    assert "meta" in d and "lastUpdated" in d["meta"]  # the input is not modified


def test_ledger_round_trip(tmp_path: Path):
    ledger = Ledger(fhir={("Patient", "p2"): "bb", ("Encounter", "e1"): "aa"}, records={"r2": "22", "r1": "11"})
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    write_ledger(ledger, one)
    write_ledger(
        Ledger(fhir=dict(reversed(list(ledger.fhir.items()))), records=dict(reversed(list(ledger.records.items())))),
        two,
    )
    assert read_ledger(one) == ledger
    assert (one / LEDGER_FILE).read_bytes() == (two / LEDGER_FILE).read_bytes()
    write_ledger(ledger, one)
    assert read_ledger(one) == ledger


def test_read_ledger_missing_is_state_error(tmp_path: Path):
    with pytest.raises(StateError, match="no ledger"):
        read_ledger(tmp_path)


def test_fhir_ledger_reads_only_listed_types(tmp_path: Path):
    (tmp_path / "Patient.ndjson").write_text(json.dumps({"resourceType": "Patient", "id": "p1"}) + "\n")
    (tmp_path / "Stray.ndjson").write_text(json.dumps({"resourceType": "Stray", "id": "s"}) + "\n")
    (tmp_path / "manifest.json").write_text(json.dumps({"output": [{"type": "Patient", "url": "Patient.ndjson"}]}))
    got = fhir_ledger(tmp_path)
    assert list(got) == [("Patient", "p1")]
    assert got[("Patient", "p1")] == resource_hash({"resourceType": "Patient", "id": "p1"})


def test_check_ledger_readable(tmp_path: Path):
    from clinosim.simulator.state.ledger import check_ledger_readable

    with pytest.raises(StateError, match="new HOME"):
        check_ledger_readable(tmp_path)
    write_ledger(Ledger(fhir={("Patient", "p"): "aa"}, records={"r": "11"}), tmp_path)
    check_ledger_readable(tmp_path)
    (tmp_path / LEDGER_FILE).write_bytes(b"not a database" * 100)
    with pytest.raises(StateError, match="cannot be read"):
        check_ledger_readable(tmp_path)
