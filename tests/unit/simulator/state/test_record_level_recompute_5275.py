"""A resume renders the records whose output changed, not every record of a patient it recomputed (Issue #5275)."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

from clinosim.simulator.state.delta import (
    gone_records,
    patients_fully_rendered,
    records_to_render,
    structural_digests,
)
from clinosim.simulator.state.ledger import create_ledger, deleted_resources, merge_ledger, open_ledger

DIGEST = b"d" * 32


def _cif(directory: Path, records: dict[str, str]) -> Path:
    """A CIF in ``directory`` holding one structural file per record key, with the patient it names."""
    patients = directory / "cif" / "structural" / "patients"
    patients.mkdir(parents=True, exist_ok=True)
    for key, patient in records.items():
        (patients / f"{key}.json").write_text(
            json.dumps({"patient": {"patient_id": patient}, "encounters": [{"encounter_id": key}]}),
            encoding="utf-8",
        )
    return directory


def _state(
    directory: Path,
    records: dict[str, tuple[str, bytes, str | None]],
    patients: dict[str, tuple[str | None, str | None]] | None = None,
) -> Path:
    """A ledger whose records hold ``(patient, structural digest, next change)`` and whose patients hold their dates."""
    directory.mkdir(parents=True, exist_ok=True)
    with create_ledger(directory) as ledger:
        for key, (patient, structural, next_change) in records.items():
            ledger.set_record(key, patient, DIGEST, structural)
            if next_change is not None:
                ledger.set_record_contribution(key, patient, {"summary": None}, next_change)
        for patient, (next_change, bare) in (patients or {}).items():
            ledger.set_patient_next_change(patient, next_change, bare)
    return directory


def _structural(full: Path, key: str) -> bytes:
    return hashlib.sha256((full / "cif" / "structural" / "patients" / f"{key}.json").read_bytes()).digest()


def test_a_patient_whose_records_are_all_unchanged_is_not_rendered_again(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1", "r2": "P1", "r3": "P2"})
    previous = _state(
        tmp_path / "before",
        {
            "r1": ("P1", _structural(full, "r1"), ""),
            "r2": ("P1", _structural(full, "r2"), ""),
            "r3": ("P2", b"other", ""),
        },
        {"P1": ("", ""), "P2": ("", "")},
    )
    assert records_to_render(full, previous, date(2025, 12, 31)) == {"r3"}


def test_a_changed_record_brings_the_rest_of_its_patient(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1", "r2": "P1", "r3": "P2"})
    previous = _state(
        tmp_path / "before",
        {
            "r1": ("P1", _structural(full, "r1"), ""),
            "r2": ("P1", b"other", ""),
            "r3": ("P2", _structural(full, "r3"), ""),
        },
        {"P1": ("", ""), "P2": ("", "")},
    )
    # What a record holds is decided in part from the other records of the patient, so the patient is rendered whole.
    assert records_to_render(full, previous, date(2025, 12, 31)) == {"r1", "r2"}


def test_a_record_the_ledger_has_never_seen_is_rendered(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1", "r2": "P1", "r3": "P2"})
    previous = _state(
        tmp_path / "before",
        {"r1": ("P1", _structural(full, "r1"), ""), "r3": ("P2", _structural(full, "r3"), "")},
        {"P1": ("", ""), "P2": ("", "")},
    )
    assert records_to_render(full, previous, date(2025, 12, 31)) == {"r1", "r2"}


def test_a_due_next_change_date_brings_a_record_back(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1", "r2": "P1"})
    previous = _state(
        tmp_path / "before",
        {"r1": ("P1", _structural(full, "r1"), "2025-06-01"), "r2": ("P1", _structural(full, "r2"), "2027-01-01")},
        {"P1": ("2025-06-01", "")},
    )
    assert records_to_render(full, previous, date(2025, 12, 31)) == {"r1", "r2"}


def test_a_record_whose_date_was_never_collected_is_rendered(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1"})
    previous = _state(tmp_path / "before", {"r1": ("P1", _structural(full, "r1"), None)}, {"P1": ("", "")})
    assert records_to_render(full, previous, date(2025, 12, 31)) == {"r1"}


def test_a_date_reported_outside_any_record_brings_the_whole_patient_back(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1", "r2": "P1", "r3": "P2"})
    previous = _state(
        tmp_path / "before",
        {
            "r1": ("P1", _structural(full, "r1"), ""),
            "r2": ("P1", _structural(full, "r2"), ""),
            "r3": ("P2", _structural(full, "r3"), ""),
        },
        {"P1": ("", "2025-03-01"), "P2": ("", "")},
    )
    assert records_to_render(full, previous, date(2025, 12, 31)) == {"r1", "r2"}


def test_the_patients_whose_every_record_is_rendered_are_named(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1", "r2": "P1", "r3": "P2"})
    assert patients_fully_rendered(full, {"r1", "r3"}) == {"P2"}
    assert patients_fully_rendered(full, {"r1", "r2", "r3"}) == {"P1", "P2"}
    assert patients_fully_rendered(full, set()) == set()


def test_a_record_the_cif_no_longer_holds_is_gone(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1"})
    previous = _state(
        tmp_path / "before",
        {"r1": ("P1", _structural(full, "r1"), ""), "r2": ("P1", b"x", ""), "r3": ("P2", b"y", "")},
    )
    assert gone_records(previous, full, {"P1"}) == {"r2"}
    assert gone_records(previous, full, None) == {"r2", "r3"}


def test_structural_digests_name_the_patient_of_every_record(tmp_path: Path):
    full = _cif(tmp_path / "full", {"r1": "P1", "r2": "P2"})
    digests = structural_digests(full)
    assert {key: patient for key, (patient, _d) in digests.items()} == {"r1": "P1", "r2": "P2"}
    assert digests["r1"][1] == _structural(full, "r1")


def _run(directory: Path, fhir: list[tuple[str, str, str, str]], records: dict[str, str]) -> Path:
    """The ledger of a run that wrote ``(type, id, patient, record)`` resources and the records ``records``."""
    directory.mkdir(parents=True, exist_ok=True)
    with create_ledger(directory) as ledger:
        for rtype, rid, patient, record in fhir:
            ledger.own_resource(rtype, rid, patient, record)
            ledger.set_resource_digest(rtype, rid, DIGEST)
        for key, patient in records.items():
            ledger.set_record(key, patient, DIGEST, b"s")
    return directory


def test_the_merge_keeps_the_row_of_a_record_the_run_did_not_render(tmp_path: Path):
    before = _run(
        tmp_path / "before",
        [("Encounter", "e1", "P1", "r1"), ("Encounter", "e2", "P1", "r2"), ("Encounter", "e3", "P1", "r3")],
        {"r1": "P1", "r2": "P1", "r3": "P1"},
    )
    run = _run(tmp_path / "run", [("Encounter", "e2b", "P1", "r2")], {"r2": "P1"})
    after = tmp_path / "after"
    after.mkdir()
    # r1 was not rendered, r2 was, r3 is gone.
    merge_ledger(before, run, after, {"P1"}, {"r2", "r3"}, set())
    with open_ledger(after) as ledger:
        assert sorted(ledger.record_digests()) == ["r1", "r2"]
        assert sorted(rid for _t, rid, _p, _h in ledger.fhir_rows()) == ["e1", "e2b"]


def test_a_resource_of_a_record_the_run_left_alone_is_not_gone(tmp_path: Path):
    before = _run(
        tmp_path / "before",
        [("Encounter", "e1", "P1", "r1"), ("Encounter", "e2", "P1", "r2"), ("Patient", "P1", "P1", "")],
        {"r1": "P1", "r2": "P1"},
    )
    run = _run(tmp_path / "run", [], {})
    # The run rendered r2 alone, so only its resources can be gone; the patient-level one stands.
    assert deleted_resources(before, run, {"P1"}, {"r2"}, set()) == [("Encounter", "e2")]
    # With every record of the patient rendered, the patient-level resource counts as well.
    assert deleted_resources(before, run, {"P1"}, {"r1", "r2"}, {"P1"}) == [
        ("Encounter", "e1"),
        ("Encounter", "e2"),
        ("Patient", "P1"),
    ]
