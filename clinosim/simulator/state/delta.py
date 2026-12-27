"""The delta of a run: what changed since the run the state was saved at."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from clinosim.modules.output.cif_reader import DEFAULT_NARRATIVE_VERSION
from clinosim.modules.output.cohort_summary import merge_record_summaries, record_summary, write_cohort_summary
from clinosim.modules.output.fhir_r4.lib.used_codes import UsedCodesCatalog, catalog_path_for
from clinosim.next_change import NextChanges
from clinosim.simulator.state.ledger import (
    LEDGER_FILE,
    Ledger,
    deleted_resources,
    open_ledger,
    resource_hash,
)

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
    previous: Path,
    run: Path,
    out_fhir: Path,
    *,
    base_end: str,
    end: str,
    patients: Collection[str] | None = None,
    records: Collection[str] | None = None,
    whole_patients: Collection[str] = (),
) -> DeltaCounts:
    """Write the new and changed resources of ``full_fhir`` and the ids that are gone.

    ``previous`` is the directory of the ledger of the run before. ``run`` is the directory of this run's own ledger, in
    which the export recorded who each resource belongs to; the digests are added to it here. When the export held
    ``patients`` only, a resource is gone only if it was one of theirs, and when it held ``records`` of those
    patients only, only if the record it was recorded at was one of them, or it belongs to no single record and every
    record of its patient was in (``whole_patients``, Issue #5275).
    """
    full_fhir, out_fhir = Path(full_fhir), Path(out_fhir)
    _require_fresh(out_fhir, full_fhir)
    out_fhir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((full_fhir / "manifest.json").read_text(encoding="utf-8"))
    new = changed = 0
    written: list[str] = []
    with open_ledger(previous) as before, Ledger(Path(run) / LEDGER_FILE) as current:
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
                        rid = resource["id"]
                        digest = resource_hash(resource)
                        current.set_resource_digest(rtype, rid, digest)
                        old = before.resource_digest(rtype, rid)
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
                    written.append(rtype)
    gone = deleted_resources(previous, run, patients, records, whole_patients)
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
    return counts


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
    version = DEFAULT_NARRATIVE_VERSION
    if pointer.is_file():
        version = pointer.read_text(encoding="utf-8").strip() or version
    return cif / "narratives" / version / "documents"


def _csv_tables(full_dir: Path) -> list[Path]:
    csv_dir = full_dir / "csv"
    if not csv_dir.is_dir():
        return []
    return sorted(p for p in csv_dir.glob("*.csv") if p.name != REPLACED_RECORDS_FILE)


def _csv_headers(full_dir: Path) -> dict[str, list[str]]:
    """The header of every CSV table of ``full_dir``, by table name."""
    headers: dict[str, list[str]] = {}
    for table in _csv_tables(full_dir):
        with open(table, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), None)
        if header is not None:
            headers[table.stem] = header
    return headers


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


def structural_digests(full_dir: Path, anchors: dict[str, str] | None = None) -> dict[str, tuple[str, bytes]]:
    """Per CIF record key, its patient id and a SHA-256 over its structural file alone.

    The narrative and the CSV rows of a record follow from its structural file, so an unchanged digest here means
    the rest of its output is unchanged as well, which is what lets a resume leave a record alone (Issue #5275).

    When ``anchors`` is given it is filled with the key of each patient's earliest record, the one a patient-level
    fact is recorded at (Issue #5281), by the same rule the FHIR export uses.
    """
    from clinosim.modules.output.fhir_r4.conditions.conditions import record_first_start

    out: dict[str, tuple[str, bytes]] = {}
    earliest: dict[str, tuple[str, str]] = {}
    for path in sorted((Path(full_dir) / "cif" / "structural" / "patients").glob("*.json")):
        raw = path.read_bytes()
        record = json.loads(raw)
        patient = str((record.get("patient") or {}).get("patient_id") or "")
        out[path.stem] = (patient, hashlib.sha256(raw).digest())
        if anchors is not None and patient:
            mark = (str(record_first_start(record) or "9999-12-31"), path.stem)
            if patient not in earliest or mark < earliest[patient]:
                earliest[patient] = mark
                anchors[patient] = path.stem
    return out


def records_to_render(
    full_dir: Path,
    previous: Path,
    end: date,
    structurals: Mapping[str, tuple[str, bytes]] | None = None,
    anchors: Mapping[str, str] | None = None,
) -> set[str]:
    """The records of the CIF in ``full_dir`` whose narrative and exports a resume has to produce again.

    A record is in when its structural file differs from the one the ledger in ``previous`` recorded (it is new, or
    the simulation wrote it differently), when a next-change date of its own is due by ``end``, when no such date
    was ever collected for it, or when a date reported for the patient outside any one record is due. Every
    record of that patient is then in with it, because the export decides part of what a record holds from the
    patient's other records: it closes a prescription against the visit that renews it, writes the resources of
    the whole patient at their earliest record (Issue #5281) and reads every record for the advance directives.
    The patient is therefore the unit a resume can leave alone, and one it leaves alone keeps the output of the
    run that wrote it -- which is why that output must not depend on the end date of the run.
    """
    now = structural_digests(full_dir) if structurals is None else structurals
    with open_ledger(previous) as before:
        old = before.record_structurals()
        due, dated = before.record_next_changes(end)
        bare_due = before.bare_next_changes(end)
    changed: set[str] = set()
    for key, (patient, digest) in now.items():
        if old.get(key, b"") != digest or key not in dated or key in due or patient in bare_due:
            changed.add(key)
    # A record the simulation wrote differently takes the rest of its patient with it: what a record holds is not
    # settled by its own structural file alone, since the export closes a prescription against the visit that
    # renews it, records a patient-level fact at the earliest record (Issue #5281) and decides the advance
    # directives from every record. A record that only has a date of its own due is rendered alone: nothing else
    # of the patient moved, so only its own as-of content changes. A patient with neither is skipped whole, which
    # is what a resume gains here.
    touched = {now[key][0] for key in changed}
    return {key for key, (patient, _digest) in now.items() if patient in touched}


def gone_records(
    previous: Path,
    full_dir: Path,
    patients: Collection[str] | None,
    structurals: Mapping[str, tuple[str, bytes]] | None = None,
) -> set[str]:
    """The records of the ledger in ``previous`` (of ``patients`` when given) that the CIF in ``full_dir`` no longer
    holds."""
    with open_ledger(previous) as before:
        old = set(before.record_digests(patients))
    return old - set(structural_digests(full_dir) if structurals is None else structurals)


def patients_fully_rendered(
    full_dir: Path, records: Collection[str], structurals: Mapping[str, tuple[str, bytes]] | None = None
) -> set[str]:
    """The patients of the CIF in ``full_dir`` whose every record is in ``records``.

    A resource that belongs to a patient but to no single record is built from whichever record of theirs is built,
    so only for these patients does this run say anything about such a resource (Issue #5275).
    """
    keys: dict[str, list[str]] = {}
    for key, (patient, _digest) in (structural_digests(full_dir) if structurals is None else structurals).items():
        if patient:
            keys.setdefault(patient, []).append(key)
    chosen = set(records)
    return {patient for patient, ks in keys.items() if all(k in chosen for k in ks)}


def record_hashes(
    full_dir: Path, formats: Sequence[str], records: Collection[str] | None = None
) -> dict[str, tuple[str, bytes]]:
    """Per CIF record key, its patient id and a SHA-256 over its structural file, narrative files and CSV rows.

    With ``records``, those records only: the output of the others was not produced by this run (Issue #5275), so
    there is nothing of theirs to hash.
    """
    full_dir = Path(full_dir)
    cif = full_dir / "cif"
    structural = cif / "structural" / "patients"
    docs = _narrative_docs_dir(cif)
    csv_digests = _csv_digests(full_dir) if "csv" in formats else {}
    out: dict[str, tuple[str, bytes]] = {}
    for path in sorted(structural.glob("*.json")):
        if records is not None and path.stem not in records:
            continue
        raw = path.read_bytes()
        record = json.loads(raw)
        h = hashlib.sha256()
        h.update(raw)
        for enc in record_narrative_dirs(record):
            enc_dir = docs / enc
            if not enc_dir.is_dir():
                continue
            for doc in sorted(p for p in enc_dir.rglob("*") if p.is_file()):
                h.update(b"\x00" + doc.relative_to(docs).as_posix().encode("utf-8") + b"\x00")
                h.update(doc.read_bytes())
        h.update(csv_digests.get(path.stem, b""))
        out[path.stem] = (str((record.get("patient") or {}).get("patient_id") or ""), h.digest())
    return out


def write_record_delta(
    full_dir: Path,
    previous: Path,
    run: Path,
    out_dir: Path,
    *,
    formats: Sequence[str],
    patients: Collection[str] | None = None,
    records: Collection[str] | None = None,
    structurals: Mapping[str, tuple[str, bytes]] | None = None,
) -> DeltaCounts:
    """Write the CIF (and CSV) files of new and changed records of ``full_dir`` into the fresh ``out_dir``.

    ``previous`` is the directory of the ledger of the run before and ``run`` that of this run's own ledger, which
    receives the record digests. When the export held ``patients`` only, a record is deleted only if it was theirs.
    With ``records`` the run produced the output of those records only (Issue #5275): the rest keep the digest and
    the hints of the run that wrote them, and a record counts as gone only when the CIF no longer holds it at all.
    """
    full_dir, out_dir = Path(full_dir), Path(out_dir)
    with_csv = "csv" in formats
    _require_not_full(out_dir, full_dir)
    for sub in ("cif", "csv"):
        if (out_dir / sub).is_dir() and any(p.is_file() for p in (out_dir / sub).rglob("*")):
            raise ValueError(f"the delta output directory {out_dir / sub} is not empty")
    with open_ledger(previous) as before:
        old = before.record_digests(patients)
        headers = before.csv_headers()
    now = record_hashes(full_dir, formats, records)
    # Every record the CIF holds, which is what tells a record that is gone from one this run did not render.
    structurals = structural_digests(full_dir) if structurals is None else structurals
    with Ledger(Path(run) / LEDGER_FILE) as current:
        for key, (patient, digest) in now.items():
            current.set_record(key, patient, digest, structurals.get(key, ("", b""))[1])
        headers.update(_csv_headers(full_dir) if with_csv else {})
        for name, header in headers.items():
            current.set_csv_header(name, header)
    new_keys = sorted(k for k in now if k not in old)
    changed_keys = sorted(k for k in now if k in old and old[k] != now[k][1])
    deleted_keys = sorted(set(old) - set(structurals))
    send = set(new_keys) | set(changed_keys)

    cif, out_cif = full_dir / "cif", out_dir / "cif"
    patients_dir = out_cif / "structural" / "patients"
    patients_dir.mkdir(parents=True, exist_ok=True)
    docs, out_docs = _narrative_docs_dir(cif), None
    if docs.is_dir():
        out_docs = out_cif / docs.relative_to(cif)
    for key in sorted(send):
        src = cif / "structural" / "patients" / f"{key}.json"
        shutil.copy2(src, patients_dir / src.name)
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
        # Every table the dataset has had, so the delta holds the same files however few patients were exported.
        for name, header in sorted(headers.items()):
            with open(out_csv / f"{name}.csv", "w", newline="", encoding="utf-8") as dst:
                writer = csv.writer(dst)
                writer.writerow(header)
                table = full_dir / "csv" / f"{name}.csv"
                if not table.is_file():
                    continue
                with open(table, newline="", encoding="utf-8") as table_in:
                    reader = csv.reader(table_in)
                    next(reader, None)
                    idx = header.index("record_id") if "record_id" in header else None
                    for row in reader:
                        if idx is not None and idx < len(row) and row[idx] in send:
                            writer.writerow(row)
        with open(out_csv / REPLACED_RECORDS_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["record_id"])
            for key in sorted(set(changed_keys) | set(deleted_keys)):
                writer.writerow([key])
    return DeltaCounts(new=len(new_keys), changed=len(changed_keys), deleted=len(deleted_keys))


def ledger_from_output(output: Path, formats: Sequence[str], run: Path) -> None:
    """Complete the ledger in ``run`` (the export's owners) with the digests of a full output directory."""
    output = Path(output)
    with Ledger(Path(run) / LEDGER_FILE) as current:
        if "fhir-r4" in formats:
            manifest = json.loads((output / "fhir_r4" / "manifest.json").read_text(encoding="utf-8"))
            for entry in manifest.get("output", []):
                rtype = entry["type"]
                with open(output / "fhir_r4" / f"{rtype}.ndjson", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            resource = json.loads(line)
                            current.set_resource_digest(rtype, resource["id"], resource_hash(resource))
        structurals = structural_digests(output)
        for key, (patient, digest) in record_hashes(output, formats).items():
            current.set_record(key, patient, digest, structurals.get(key, ("", b""))[1])
        for name, header in _csv_headers(output).items():
            current.set_csv_header(name, header)


def add_contributions(
    full_dir: Path,
    run: Path,
    narrative: Mapping[str, Mapping[str, Any]],
    changes: NextChanges | None = None,
    records: Collection[str] | None = None,
) -> None:
    """Store in the ledger in ``run`` what each exported record adds to the cohort summary and the run totals.

    ``narrative`` is the per-record counts of the narrative pass (``NarrativePass.record_counts``). ``changes`` holds
    the next change dates reported while the run was finished and exported; without it the ledger records that no date
    was collected, and the next resume recomputes these records. With ``records`` only those records are stored: the
    others were not exported by this run (Issue #5275), and their rows of the run before stand; every patient of the
    CIF still gets their next-change dates, which the run computed for all of them.
    """
    cif = Path(full_dir) / "cif"
    country = str(json.loads((cif / "metadata.json").read_text(encoding="utf-8")).get("country") or "")
    seen: set[str] = set()
    with Ledger(Path(run) / LEDGER_FILE) as current:
        for path in sorted((cif / "structural" / "patients").glob("*.json")):
            key = path.stem
            record = json.loads(path.read_text(encoding="utf-8"))
            if records is not None and key not in records:
                # The patient still gets their row below: their next-change dates come from the run that
                # recomputed them, not from the records it rendered.
                skipped = str((record.get("patient") or {}).get("patient_id") or "")
                if skipped:
                    seen.add(skipped)
                continue
            patient, summary = record_summary(record, country=country)
            documents = narrative.get(key) or {}
            next_change = None
            if changes is not None:
                day = changes.record_next_change_date(key)
                next_change = day.isoformat() if day else ""
            current.set_record_contribution(
                key,
                patient,
                {
                    "summary": summary if patient else None,
                    "documents": dict(documents.get("documents") or {}),
                    "languages": sorted(documents.get("languages") or ()),
                    "document_encounters": len(documents.get("encounters") or ()),
                },
                next_change,
            )
            if patient:
                seen.add(patient)
        for patient in sorted(seen):
            dates: list[str | None] = [None, None]
            if changes is not None:
                day = changes.next_change_date(patient)
                bare = changes.bare_next_change_date(patient)
                dates = [day.isoformat() if day else "", bare.isoformat() if bare else ""]
            current.set_patient_next_change(patient, dates[0], dates[1])


def write_cohort_totals(out_dir: Path, ledger_dir: Path) -> None:
    """Give the delta in ``out_dir`` the cohort summary and the run totals of the whole cohort.

    They are added up from the per-record contributions of the ledger in ``ledger_dir``, so they cover the records
    this run did not export too.
    """
    out_dir = Path(out_dir)
    cif = out_dir / "cif"
    totals: Counter[str] = Counter()
    documents: Counter[str] = Counter()
    languages: set[str] = set()
    summaries: list[dict[str, Any]] = []
    by_patient: dict[str, list[dict[str, Any]]] = {}
    with open_ledger(ledger_dir) as ledger:
        for patient, item in ledger.record_contributions():
            totals["records"] += 1
            totals["encounters"] += item["document_encounters"]
            documents.update(item["documents"])
            languages.update(item["languages"])
            if patient and item["summary"] is not None:
                by_patient.setdefault(patient, []).append(item["summary"])
    totals["patients"] = len(by_patient)
    summaries = [merge_record_summaries(items) for _, items in sorted(by_patient.items())]

    cohort = {"total_patients": totals["patients"], "total_records": totals["records"]}
    _update_json(cif / "metadata.json", cohort)
    _update_json(out_dir / "fhir_r4" / "_generator_metadata.json", cohort, under="cif_metadata")
    narratives = _narrative_docs_dir(cif).parent / "manifest.json"
    _update_json(
        narratives,
        {
            "encounter_count": totals["encounters"],
            "document_count": sum(documents.values()),
            "document_counts_by_type": dict(sorted(documents.items())),
            "doc_types_enabled": sorted(documents),
            "languages_used": sorted(languages),
        },
    )
    if (cif / "metadata.json").is_file():
        write_cohort_summary(str(cif), summaries)


def _update_json(path: Path, values: dict[str, Any], *, under: str | None = None) -> None:
    """Replace ``values`` in the JSON object of ``path`` (in its member ``under``, when given); no file, no change."""
    if not path.is_file():
        return
    content = json.loads(path.read_text(encoding="utf-8"))
    (content if under is None else content.setdefault(under, {})).update(values)
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")
