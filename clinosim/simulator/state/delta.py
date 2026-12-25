"""The delta of a run: what changed since the run the state was saved at."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from clinosim.modules.output.cif_reader import _DEFAULT_NARRATIVE_VERSION_FALLBACK
from clinosim.modules.output.fhir_r4.lib.used_codes import UsedCodesCatalog, catalog_path_for
from clinosim.simulator.state.ledger import Ledger, fhir_ledger, resource_hash

DELETED_FILE = "_deleted.ndjson"
DELETED_RECORDS_FILE = "_deleted_records.txt"
REPLACED_RECORDS_FILE = "_replaced_records.csv"


@dataclass
class DeltaCounts:
    """How many resources are new, changed and no longer exported."""

    new: int
    changed: int
    deleted: int


def write_fhir_delta(
    full_fhir: Path,
    previous: dict[tuple[str, str], str],
    out_fhir: Path,
    *,
    base_end: str,
    end: str,
) -> tuple[dict[tuple[str, str], str], DeltaCounts]:
    """Write the new and changed resources of ``full_fhir`` and the ids that are gone.

    Returns the FHIR ledger of the full export (the next run's ``previous``) and the counts.
    """
    full_fhir, out_fhir = Path(full_fhir), Path(out_fhir)
    _require_fresh(out_fhir, full_fhir)
    out_fhir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((full_fhir / "manifest.json").read_text(encoding="utf-8"))
    ledger: dict[tuple[str, str], str] = {}
    new = changed = 0
    written: list[str] = []
    for entry in manifest.get("output", []):
        rtype = entry["type"]
        out_file = out_fhir / f"{rtype}.ndjson"
        handle = None
        try:
            with open(full_fhir / f"{rtype}.ndjson", encoding="utf-8") as src:
                for line in src:
                    if not line.strip():
                        continue
                    resource = json.loads(line)
                    key = (rtype, resource["id"])
                    digest = resource_hash(resource)
                    ledger[key] = digest
                    old = previous.get(key)
                    if old == digest:
                        continue
                    if old is None:
                        new += 1
                    else:
                        changed += 1
                    if handle is None:
                        handle = open(out_file, "w", encoding="utf-8")
                    handle.write(line if line.endswith("\n") else line + "\n")
        finally:
            if handle is not None:
                handle.close()
                written.append(entry["type"])
    gone = sorted(set(previous) - set(ledger))
    if gone:
        with open(out_fhir / DELETED_FILE, "w", encoding="utf-8") as f:
            for rtype, rid in gone:
                f.write(json.dumps({"resourceType": rtype, "id": rid}, ensure_ascii=False) + "\n")
    counts = DeltaCounts(new=new, changed=changed, deleted=len(gone))
    manifest["output"] = [e for e in manifest.get("output", []) if e["type"] in written]
    manifest["incremental"] = {
        "base_end": base_end,
        "end": end,
        "new": counts.new,
        "changed": counts.changed,
        "deleted": counts.deleted,
    }
    (out_fhir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    metadata = full_fhir / "_generator_metadata.json"
    if metadata.is_file():
        shutil.copyfile(metadata, out_fhir / "_generator_metadata.json")
    return ledger, counts


def write_catalog_from_delta(out_fhir: Path) -> None:
    """Write the used-codes catalog from the resources of the delta only."""
    out_fhir = Path(out_fhir)
    manifest = json.loads((out_fhir / "manifest.json").read_text(encoding="utf-8"))
    catalog = UsedCodesCatalog()
    for rtype in sorted(e["type"] for e in manifest.get("output", [])):
        with open(out_fhir / f"{rtype}.ndjson", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    catalog.observe(json.loads(line))
    catalog.end_bundle()
    catalog.write(catalog_path_for(str(out_fhir)))


def _require_not_full(out: Path, full: Path) -> None:
    if out.resolve() == full.resolve():
        raise ValueError(f"the delta output directory {out} is the full output directory")


def _require_fresh(out: Path, full: Path) -> None:
    """Refuse an output directory that is the full output or already holds files."""
    _require_not_full(out, full)
    if out.is_dir() and any(out.iterdir()):
        raise ValueError(f"the delta output directory {out} is not empty")


def record_narrative_dirs(record: dict) -> list[str]:
    """Encounter directory names holding the record's narrative documents, sorted and unique.

    The same walk as ``CIFReader._merge_narrative_into``: the encounter id of every document stub, plus the
    first encounter of a record that has stubs (companion vaccination and ED-bridge encounters included).
    """
    stubs = record.get("documents") or []
    if not stubs:
        return []
    enc_ids = {str(s.get("encounter_id", "") or "") for s in stubs}
    encs = record.get("encounters") or []
    if encs:
        enc_ids.add(str(encs[0].get("encounter_id", "") or ""))
    enc_ids.discard("")
    return sorted(enc_ids)


def _narrative_docs_dir(cif: Path) -> Path:
    pointer = cif / "narratives" / "current_version.txt"
    version = _DEFAULT_NARRATIVE_VERSION_FALLBACK
    if pointer.is_file():
        version = pointer.read_text(encoding="utf-8").strip() or version
    return cif / "narratives" / version / "documents"


def _csv_tables(full_dir: Path) -> list[Path]:
    csv_dir = full_dir / "csv"
    if not csv_dir.is_dir():
        return []
    return sorted(p for p in csv_dir.glob("*.csv") if p.name != REPLACED_RECORDS_FILE)


def _csv_digests(full_dir: Path) -> dict[str, bytes]:
    """Per record key, a digest of its rows of every table; each table is streamed once."""
    hashers: dict[str, hashlib._Hash] = {}
    for table in _csv_tables(full_dir):
        seen: set[str] = set()
        with open(table, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if None in row:  # DictReader files the fields beyond the header under the key None
                    raise ValueError(f"{table.name}: a row has more fields than the header")
                key = row.get("record_id") or ""
                if not key:
                    continue
                h = hashers.setdefault(key, hashlib.sha256())
                if key not in seen:
                    seen.add(key)
                    h.update(b"\x00" + table.stem.encode("utf-8") + b"\x00")
                h.update(json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n")
    return {k: h.digest() for k, h in hashers.items()}


def record_hashes(full_dir: Path, formats: Sequence[str]) -> dict[str, str]:
    """SHA-256 per CIF record key over its structural file, narrative files and (with csv) CSV rows."""
    full_dir = Path(full_dir)
    cif = full_dir / "cif"
    structural = cif / "structural" / "patients"
    docs = _narrative_docs_dir(cif)
    csv_digests = _csv_digests(full_dir) if "csv" in formats else {}
    out: dict[str, str] = {}
    for path in sorted(structural.glob("*.json")):
        raw = path.read_bytes()
        h = hashlib.sha256()
        h.update(raw)
        for enc in record_narrative_dirs(json.loads(raw)):
            enc_dir = docs / enc
            if not enc_dir.is_dir():
                continue
            for doc in sorted(p for p in enc_dir.rglob("*") if p.is_file()):
                h.update(b"\x00" + doc.relative_to(docs).as_posix().encode("utf-8") + b"\x00")
                h.update(doc.read_bytes())
        h.update(csv_digests.get(path.stem, b""))
        out[path.stem] = h.hexdigest()
    return out


def write_record_delta(
    full_dir: Path,
    previous: dict[str, str],
    out_dir: Path,
    *,
    formats: Sequence[str],
) -> tuple[dict[str, str], DeltaCounts]:
    """Write the CIF (and CSV) files of new and changed records of ``full_dir`` into the fresh ``out_dir``.

    Returns the record ledger of the full output (the next run's ``previous``) and the counts.
    """
    full_dir, out_dir = Path(full_dir), Path(out_dir)
    with_csv = "csv" in formats
    _require_not_full(out_dir, full_dir)
    for sub in ("cif", "csv"):
        if (out_dir / sub).is_dir() and any(p.is_file() for p in (out_dir / sub).rglob("*")):
            raise ValueError(f"the delta output directory {out_dir / sub} is not empty")
    ledger = record_hashes(full_dir, formats)
    new_keys = sorted(k for k in ledger if k not in previous)
    changed_keys = sorted(k for k in ledger if k in previous and previous[k] != ledger[k])
    deleted_keys = sorted(set(previous) - set(ledger))
    send = set(new_keys) | set(changed_keys)

    cif, out_cif = full_dir / "cif", out_dir / "cif"
    patients = out_cif / "structural" / "patients"
    patients.mkdir(parents=True, exist_ok=True)
    docs, out_docs = _narrative_docs_dir(cif), None
    if docs.is_dir():
        out_docs = out_cif / docs.relative_to(cif)
    for key in sorted(send):
        src = cif / "structural" / "patients" / f"{key}.json"
        shutil.copy2(src, patients / src.name)
        if out_docs is None:
            continue
        for enc in record_narrative_dirs(json.loads(src.read_text(encoding="utf-8"))):
            if (docs / enc).is_dir():
                shutil.copytree(docs / enc, out_docs / enc, dirs_exist_ok=True)
    for name in ("metadata.json", "hospital.json"):
        if (cif / name).is_file():
            shutil.copy2(cif / name, out_cif / name)
    if (cif / "summary").is_dir():
        shutil.copytree(cif / "summary", out_cif / "summary")
    pointer = cif / "narratives" / "current_version.txt"
    if pointer.is_file():
        (out_cif / "narratives").mkdir(parents=True, exist_ok=True)
        shutil.copy2(pointer, out_cif / "narratives" / pointer.name)
    manifest = docs.parent / "manifest.json"
    if manifest.is_file():
        (out_cif / manifest.parent.relative_to(cif)).mkdir(parents=True, exist_ok=True)
        shutil.copy2(manifest, out_cif / manifest.relative_to(cif))
    if deleted_keys:
        (out_cif / "structural" / DELETED_RECORDS_FILE).write_text(
            "".join(f"{k}\n" for k in deleted_keys), encoding="utf-8"
        )

    if with_csv:
        out_csv = out_dir / "csv"
        out_csv.mkdir(parents=True, exist_ok=True)
        for table in _csv_tables(full_dir):
            with (
                open(table, newline="", encoding="utf-8") as table_in,
                open(out_csv / table.name, "w", newline="", encoding="utf-8") as dst,
            ):
                reader = csv.reader(table_in)
                writer = csv.writer(dst)
                header = next(reader, None)
                if header is None:
                    continue
                writer.writerow(header)
                idx = header.index("record_id") if "record_id" in header else None
                for row in reader:
                    if idx is not None and idx < len(row) and row[idx] in send:
                        writer.writerow(row)
        with open(out_csv / REPLACED_RECORDS_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["record_id"])
            for key in sorted(set(changed_keys) | set(deleted_keys)):
                writer.writerow([key])
    return ledger, DeltaCounts(new=len(new_keys), changed=len(changed_keys), deleted=len(deleted_keys))


def ledger_from_output(output: Path, formats: Sequence[str]) -> Ledger:
    """The ledger of a full output directory: its FHIR resources (with ``fhir-r4``) and its CIF records."""
    output = Path(output)
    fhir = fhir_ledger(output / "fhir_r4") if "fhir-r4" in formats else {}
    return Ledger(fhir=fhir, records=record_hashes(output, formats))
