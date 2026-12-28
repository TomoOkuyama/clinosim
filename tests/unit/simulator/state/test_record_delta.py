"""The CIF and CSV delta: records by key, their narrative directories, rows by record_id."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from clinosim.simulator.state.delta import (
    ChangedResources,
    record_hashes,
    record_narrative_dirs,
    write_fhir_delta,
    write_record_delta,
)
from clinosim.simulator.state.ledger import create_ledger, open_ledger

VERSION = "template"


def _cif_file(key: str, enc_ids: list[str], note: str = "a") -> dict:
    return {
        "patient": {"id": key, "note": note},
        "encounters": [{"encounter_id": enc_ids[0]}] if enc_ids else [],
        "documents": [{"document_id": f"D-{e}", "encounter_id": e} for e in enc_ids],
    }


def _write_full(
    root: Path,
    records: dict[str, dict],
    narratives: dict[str, str] | None = None,
    csv_tables: dict[str, list[dict]] | None = None,
) -> None:
    cif = root / "cif"
    (cif / "structural" / "patients").mkdir(parents=True)
    for key, rec in records.items():
        (cif / "structural" / "patients" / f"{key}.json").write_text(json.dumps(rec), encoding="utf-8")
    (cif / "metadata.json").write_text(json.dumps({"seed": 1}), encoding="utf-8")
    (cif / "hospital.json").write_text(json.dumps({"h": 1}), encoding="utf-8")
    (cif / "summary").mkdir()
    (cif / "summary" / "cohort.json").write_text(json.dumps({"n": len(records)}), encoding="utf-8")
    (cif / "narratives" / VERSION).mkdir(parents=True)
    (cif / "narratives" / "current_version.txt").write_text(VERSION, encoding="utf-8")
    (cif / "narratives" / VERSION / "manifest.json").write_text(json.dumps({"v": VERSION}), encoding="utf-8")
    for rel, text in (narratives or {}).items():
        path = cif / "narratives" / VERSION / "documents" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if csv_tables is not None:
        (root / "csv").mkdir()
        for table, rows in csv_tables.items():
            with open(root / "csv" / f"{table}.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=["record_id", "patient_id", "value"])
                w.writeheader()
                w.writerows(rows)


def _ledger(directory: Path, digests: dict[str, tuple[str, bytes]]) -> Path:
    """A ledger directory holding the record ``digests``."""
    directory.mkdir(parents=True)
    with create_ledger(directory) as ledger:
        for key, (patient, digest) in digests.items():
            ledger.set_record(key, patient, digest)
    return directory


def _delta(full: Path, previous: dict[str, tuple[str, bytes]], out: Path, formats: list[str]):
    """Write the record delta of ``full`` against ``previous``; returns the counts."""
    scratch = out.parent / f"ledgers-{out.name}"
    before = _ledger(scratch / "previous", previous)
    run = _ledger(scratch / "run", {})
    return write_record_delta(full, before, run, out, formats=formats)


def _rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_record_narrative_dirs_walk():
    rec = _cif_file("r", ["ENC-A", "ENC-VAX-B", "ENC-A"])
    assert record_narrative_dirs(rec) == ["ENC-A", "ENC-VAX-B"]
    assert record_narrative_dirs({"documents": []}) == []
    # encounters[0] counts only when the record has document stubs, as in CIFReader
    assert record_narrative_dirs({"encounters": [{"encounter_id": "E"}], "documents": []}) == []
    assert record_narrative_dirs({"encounters": [{"encounter_id": "E"}], "documents": [{"document_id": "d"}]}) == ["E"]


def test_a_compact_working_file_compares_equal_and_is_sent_indented(tmp_path: Path):
    # A resume writes its working files on one line; the layout is not a change, and the delta holds the usual one.
    record = _cif_file("a", ["E1"], note="line\nbreak, 日本語")
    sent = json.dumps(record, indent=2, ensure_ascii=False)
    indented, compact = tmp_path / "indented", tmp_path / "compact"
    for full, text in ((indented, sent), (compact, json.dumps(record, ensure_ascii=False))):
        _write_full(full, {"a": record})
        (full / "cif" / "structural" / "patients" / "a.json").write_text(text, encoding="utf-8")
    assert record_hashes(indented, ["cif"]) == record_hashes(compact, ["cif"])
    _delta(compact, {}, tmp_path / "out", ["cif"])
    assert (tmp_path / "out/cif/structural/patients/a.json").read_text(encoding="utf-8") == sent


def test_record_delta_new_changed_deleted(tmp_path: Path):
    old = tmp_path / "old"
    _write_full(old, {"a": _cif_file("a", ["E1"]), "b": _cif_file("b", ["E2"]), "c": _cif_file("c", ["E3"])})
    previous = record_hashes(old, ["cif"])
    new = tmp_path / "new"
    _write_full(
        new,
        {"a": _cif_file("a", ["E1"]), "b": _cif_file("b", ["E2"], note="changed"), "d": _cif_file("d", ["E4"])},
        narratives={"E4/doc.json": "{}"},
    )
    out = tmp_path / "out"
    counts = _delta(new, previous, out, ["cif"])
    ledger = record_hashes(new, ["cif"])
    assert (counts.new, counts.changed, counts.deleted) == (1, 1, 1)
    assert sorted(ledger) == ["a", "b", "d"]
    assert sorted(p.name for p in (out / "cif" / "structural" / "patients").iterdir()) == ["b.json", "d.json"]
    assert (out / "cif" / "structural" / "_deleted_records.txt").read_text().split() == ["c"]
    assert (out / "cif" / "narratives" / VERSION / "documents" / "E4" / "doc.json").is_file()
    assert (out / "cif" / "narratives" / "current_version.txt").read_text() == VERSION
    assert (out / "cif" / "narratives" / VERSION / "manifest.json").is_file()
    assert json.loads((out / "cif" / "metadata.json").read_text()) == {"seed": 1}
    assert (out / "cif" / "hospital.json").is_file()
    assert (out / "cif" / "summary" / "cohort.json").is_file()
    assert not (out / "csv").exists()
    # unchanged full dir: empty delta, no deleted file
    out2 = tmp_path / "out2"
    counts2 = _delta(new, ledger, out2, ["cif"])
    assert (counts2.new, counts2.changed, counts2.deleted) == (0, 0, 0)
    assert not (out2 / "cif" / "structural" / "_deleted_records.txt").exists()
    assert list((out2 / "cif" / "structural" / "patients").iterdir()) == []


def test_narrative_only_change_marks_record_changed(tmp_path: Path):
    rec = {"a": _cif_file("a", ["E1"])}
    old = tmp_path / "old"
    _write_full(old, rec, narratives={"E1/d.json": "one"})
    previous = record_hashes(old, ["cif"])
    new = tmp_path / "new"
    _write_full(new, rec, narratives={"E1/d.json": "two"})
    counts = _delta(new, previous, tmp_path / "out", ["cif"])
    assert (counts.new, counts.changed, counts.deleted) == (0, 1, 0)
    assert (tmp_path / "out/cif/narratives" / VERSION / "documents/E1/d.json").read_text() == "two"


def test_record_narratives_include_companion_encounters(tmp_path: Path):
    full = tmp_path / "full"
    _write_full(
        full,
        {"a": _cif_file("a", ["ENC-A", "ENC-VAX-B"])},
        narratives={"ENC-A/x.json": "x", "ENC-VAX-B/y.json": "y", "ENC-OTHER/z.json": "z"},
    )
    out = tmp_path / "out"
    _delta(full, {}, out, ["cif"])
    docs = out / "cif" / "narratives" / VERSION / "documents"
    assert sorted(p.name for p in docs.iterdir()) == ["ENC-A", "ENC-VAX-B"]


def test_family_history_rows_move_with_first_record(tmp_path: Path):
    old = tmp_path / "old"
    old_rows = {
        "family_history": [
            {"record_id": "p-r2", "patient_id": "P", "value": "fh1"},
            {"record_id": "p-r2", "patient_id": "P", "value": "fh2"},
        ],
        "lab": [{"record_id": "p-r2", "patient_id": "P", "value": "l1"}],
    }
    _write_full(old, {"p-r2": _cif_file("p-r2", ["E2"])}, csv_tables=old_rows)
    previous = record_hashes(old, ["cif", "csv"])
    new = tmp_path / "new"
    new_rows = {
        "family_history": [
            {"record_id": "p-r1", "patient_id": "P", "value": "fh1"},
            {"record_id": "p-r1", "patient_id": "P", "value": "fh2"},
        ],
        "lab": [{"record_id": "p-r2", "patient_id": "P", "value": "l1"}],
    }
    _write_full(new, {"p-r1": _cif_file("p-r1", ["E1"]), "p-r2": _cif_file("p-r2", ["E2"])}, csv_tables=new_rows)
    out = tmp_path / "out"
    counts = _delta(new, previous, out, ["cif", "csv"])
    assert (counts.new, counts.changed, counts.deleted) == (1, 1, 0)
    replaced = {r["record_id"] for r in _rows(out / "csv" / "_replaced_records.csv")}
    assert replaced == {"p-r2"}
    for table, expected in new_rows.items():
        kept = [r for r in old_rows[table] if r["record_id"] not in replaced]
        applied = kept + _rows(out / "csv" / f"{table}.csv")
        key = lambda rows: Counter(tuple(sorted(r.items())) for r in rows)  # noqa: E731
        assert key(applied) == key(expected)


def test_csv_delta_skipped_without_csv_format(tmp_path: Path):
    full = tmp_path / "full"
    _write_full(
        full, {"a": _cif_file("a", ["E1"])}, csv_tables={"lab": [{"record_id": "a", "patient_id": "P", "value": "1"}]}
    )
    out = tmp_path / "out"
    _delta(full, {}, out, ["cif"])
    assert not (out / "csv").exists()


def test_record_hash_includes_csv_rows_only_with_csv_format(tmp_path: Path):
    full = tmp_path / "full"
    _write_full(
        full, {"a": _cif_file("a", ["E1"])}, csv_tables={"lab": [{"record_id": "a", "patient_id": "P", "value": "1"}]}
    )
    assert record_hashes(full, ["cif"]) != record_hashes(full, ["cif", "csv"])


def test_record_delta_refuses_used_or_aliased_out_dir(tmp_path: Path):
    full = tmp_path / "full"
    _write_full(full, {"a": _cif_file("a", ["E1"])}, csv_tables={"lab": []})
    with pytest.raises(ValueError):
        write_record_delta(full, tmp_path, tmp_path, full, formats=["cif"])
    with pytest.raises(ValueError):
        _delta(full, {}, tmp_path / "sub" / ".." / "full", ["cif"])
    used = tmp_path / "used"
    (used / "cif").mkdir(parents=True)
    (used / "cif" / "x").write_text("x")
    with pytest.raises(ValueError):
        _delta(full, {}, used, ["cif"])
    used2 = tmp_path / "used2"
    (used2 / "csv").mkdir(parents=True)
    (used2 / "csv" / "x.csv").write_text("x")
    with pytest.raises(ValueError):
        _delta(full, {}, used2, ["cif", "csv"])
    # an empty cif/ directory is fine
    ok = tmp_path / "ok"
    (ok / "cif").mkdir(parents=True)
    _delta(full, {}, ok, ["cif"])


def test_fhir_delta_refuses_used_or_aliased_out_dir(tmp_path: Path):
    full = tmp_path / "fhir"
    full.mkdir()
    (full / "manifest.json").write_text(json.dumps({"output": []}))
    ledgers, run = _ledger(tmp_path / "ledgers", {}), _ledger(tmp_path / "run", {})
    with open_ledger(ledgers) as before, open_ledger(run) as current:
        changed = ChangedResources(before, current)
    with pytest.raises(ValueError):
        write_fhir_delta(full, full, full, full, changed, base_end="a", end="b")
    used = tmp_path / "used"
    used.mkdir()
    (used / "x").write_text("x")
    with pytest.raises(ValueError):
        write_fhir_delta(full, full, full, used, changed, base_end="a", end="b")
    empty = tmp_path / "empty"
    empty.mkdir()
    write_fhir_delta(full, ledgers, run, empty, changed, base_end="a", end="b")


def test_ragged_csv_row_is_refused_naming_the_table(tmp_path: Path):
    """A row with more fields than the header is an error that names the table, not a silently wrong hash."""
    full = tmp_path / "full"
    _write_full(
        full,
        {"R1": _cif_file("R1", ["E1"])},
        csv_tables={"labs": [{"record_id": "R1", "patient_id": "P", "value": "1"}]},
    )
    with open(full / "csv" / "labs.csv", "a", encoding="utf-8") as f:
        f.write("R1,P,1,extra\n")
    with pytest.raises(ValueError, match="labs"):
        record_hashes(full, ["csv"])


def test_record_delta_accepts_an_existing_empty_patients_dir(tmp_path: Path):
    """An out dir that already holds an empty cif/structural/patients is still fresh."""
    full, out = tmp_path / "full", tmp_path / "out"
    _write_full(full, {"R1": _cif_file("R1", ["E1"])})
    (out / "cif" / "structural" / "patients").mkdir(parents=True)
    counts = _delta(full, {}, out, ["cif"])
    assert counts.new == 1
    assert (out / "cif" / "structural" / "patients" / "R1.json").is_file()
