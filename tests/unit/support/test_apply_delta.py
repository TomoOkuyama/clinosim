"""``apply_delta`` and ``assert_same_dataset`` on small hand-made datasets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.support.outputs import apply_delta, assert_same_dataset


def _cif_file(*enc_ids: str) -> str:
    return json.dumps(
        {"encounters": [{"encounter_id": enc_ids[0]}], "documents": [{"encounter_id": e} for e in enc_ids]}
    )


def _dataset(root: Path, records: dict[str, tuple[str, ...]], docs: dict[str, str], resources: list[dict]) -> None:
    patients = root / "cif" / "structural" / "patients"
    patients.mkdir(parents=True)
    for key, encs in records.items():
        (patients / f"{key}.json").write_text(_cif_file(*encs), encoding="utf-8")
    (root / "cif" / "narratives").mkdir(parents=True)
    (root / "cif" / "narratives" / "current_version.txt").write_text("template", encoding="utf-8")
    for enc, text in docs.items():
        d = root / "cif" / "narratives" / "template" / "documents" / enc
        d.mkdir(parents=True)
        (d / "note.txt").write_text(text, encoding="utf-8")
    (root / "cif" / "metadata.json").write_text('{"generation_timestamp": "t"}', encoding="utf-8")
    fhir = root / "fhir_r4"
    fhir.mkdir()
    (fhir / "Patient.ndjson").write_text("".join(json.dumps(r) + "\n" for r in resources), encoding="utf-8")
    (root / "csv").mkdir()
    (root / "csv" / "encounters.csv").write_text(
        "record_id,x\n" + "".join(f"{k},{k}-row\n" for k in records), encoding="utf-8"
    )


def _base(tmp_path: Path) -> Path:
    base = tmp_path / "base"
    _dataset(
        base,
        {"A": ("E1", "SHARED"), "B": ("E2", "SHARED"), "C": ("E3",)},
        {"E1": "a1", "E2": "b1", "E3": "c1", "SHARED": "s1"},
        [{"resourceType": "Patient", "id": "p1", "v": 1}, {"resourceType": "Patient", "id": "p2", "v": 1}],
    )
    return base


def test_round_trip_changed_new_and_deleted(tmp_path: Path) -> None:
    base = _base(tmp_path)
    delta = tmp_path / "delta"
    # A changes (new narrative dir E1b replaces E1), C is deleted, D is new, p1 changes, p2 is deleted, p3 is new.
    _dataset(
        delta,
        {"A": ("E1b", "SHARED"), "D": ("E4",)},
        {"E1b": "a2", "SHARED": "s1", "E4": "d1"},
        [{"resourceType": "Patient", "id": "p1", "v": 2}, {"resourceType": "Patient", "id": "p3", "v": 1}],
    )
    (delta / "cif" / "structural" / "_deleted_records.txt").write_text("C\n", encoding="utf-8")
    (delta / "fhir_r4" / "_deleted.ndjson").write_text(
        json.dumps({"resourceType": "Patient", "id": "p2"}) + "\n", encoding="utf-8"
    )
    (delta / "csv" / "encounters.csv").write_text("record_id,x\nA,A-new\nD,D-row\n", encoding="utf-8")
    (delta / "csv" / "_replaced_records.csv").write_text("record_id\nA\nC\n", encoding="utf-8")
    apply_delta(base, delta)

    expected = tmp_path / "expected"
    _dataset(
        expected,
        {"A": ("E1b", "SHARED"), "B": ("E2", "SHARED"), "D": ("E4",)},
        {"E1b": "a2", "E2": "b1", "SHARED": "s1", "E4": "d1"},
        [{"resourceType": "Patient", "id": "p1", "v": 2}, {"resourceType": "Patient", "id": "p3", "v": 1}],
    )
    (expected / "csv" / "encounters.csv").write_text("record_id,x\nB,B-row\nA,A-new\nD,D-row\n", encoding="utf-8")
    assert_same_dataset(expected, base)


def test_shared_narrative_dir_stays_while_a_record_still_refers_to_it(tmp_path: Path) -> None:
    base = _base(tmp_path)
    delta = tmp_path / "delta"
    (delta / "cif" / "structural").mkdir(parents=True)
    (delta / "cif" / "structural" / "_deleted_records.txt").write_text("A\n", encoding="utf-8")
    apply_delta(base, delta)
    docs = base / "cif" / "narratives" / "template" / "documents"
    assert not (docs / "E1").exists(), "the directory only the deleted record used is removed"
    assert (docs / "SHARED").is_dir(), "the shared directory stays: record B still refers to it"
    assert (docs / "E2").is_dir()
    assert not (base / "cif" / "structural" / "patients" / "A.json").exists()


def test_shared_narrative_dir_goes_with_its_last_record(tmp_path: Path) -> None:
    base = _base(tmp_path)
    delta = tmp_path / "delta"
    (delta / "cif" / "structural").mkdir(parents=True)
    (delta / "cif" / "structural" / "_deleted_records.txt").write_text("A\nB\n", encoding="utf-8")
    apply_delta(base, delta)
    assert not (base / "cif" / "narratives" / "template" / "documents" / "SHARED").exists()


def test_assert_same_dataset_names_the_difference(tmp_path: Path) -> None:
    a, b = _base(tmp_path), tmp_path / "other"
    _dataset(
        b,
        {"A": ("E1", "SHARED"), "B": ("E2", "SHARED"), "C": ("E3",)},
        {"E1": "a1", "E2": "b1", "E3": "c1", "SHARED": "s1"},
        [{"resourceType": "Patient", "id": "p1", "v": 1}, {"resourceType": "Patient", "id": "p2", "v": 9}],
    )
    with pytest.raises(AssertionError, match="p2"):
        assert_same_dataset(a, b)


def test_changed_record_drops_a_shared_dir_that_an_unchanged_record_still_uses(tmp_path: Path) -> None:
    base = _base(tmp_path)
    delta = tmp_path / "delta"
    _dataset(delta, {"A": ("E1b",)}, {"E1b": "a2"}, [])
    (delta / "csv" / "encounters.csv").write_text("record_id,x\nA,A-new\n", encoding="utf-8")
    (delta / "csv" / "_replaced_records.csv").write_text("record_id\nA\n", encoding="utf-8")
    apply_delta(base, delta)
    docs = base / "cif" / "narratives" / "template" / "documents"
    assert not (docs / "E1").exists(), "the old directory of the changed record is replaced"
    assert (docs / "E1b" / "note.txt").read_text(encoding="utf-8") == "a2"
    assert (docs / "SHARED" / "note.txt").read_text(encoding="utf-8") == "s1", "record B still refers to it"
    assert (docs / "E2").is_dir()
