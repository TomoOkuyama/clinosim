"""The delta of a run: what changed since the run the state was saved at."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from clinosim.modules.output.cif_reader import DEFAULT_NARRATIVE_VERSION
from clinosim.modules.output.cif_writer import RecordWriter, compact_text, record_key, record_text
from clinosim.modules.output.cohort_summary import merge_record_summaries, record_summary, write_cohort_summary
from clinosim.modules.output.fhir_r4.export_facts import ExportFacts, gather_export_facts
from clinosim.modules.output.fhir_r4.lib.used_codes import UsedCodesCatalog, catalog_path_for
from clinosim.next_change import NextChanges
from clinosim.simulator.state.ledger import (
    LEDGER_FILE,
    Ledger,
    RecordRow,
    deleted_resources,
    open_ledger,
    resource_hash,
)
from clinosim.simulator.state.record_extract import record_extract
from clinosim.types.output import CIFDataset

DELETED_FILE = "_deleted.ndjson"
DELETED_RECORDS_FILE = "_deleted_records.txt"
REPLACED_RECORDS_FILE = "_replaced_records.csv"


@dataclass
class DeltaCounts:
    """How many resources are new, changed and no longer exported."""

    new: int
    changed: int
    deleted: int


class ChangedResources:
    """Tells the export of a resume which resources differ from the run before (``PartialExport.changed``), so that it
    writes those only and nothing has to be read back (Issue #5273).

    Every resource the export asks about gets its digest in this run's ledger. The changed ones are counted and feed the
    used-codes catalog of the delta.
    """

    def __init__(self, before: Ledger, current: Ledger) -> None:
        """Compare with the ledger ``before`` and store the digests in ``current``."""
        self._before = before
        self._current = current
        self.new = self.changed = 0
        self.catalog = UsedCodesCatalog()

    def __call__(self, resource: dict) -> bool:
        """Whether ``resource``, as the export is about to write it, is new or differs from the run before."""
        rtype, rid = resource["resourceType"], resource["id"]
        digest = resource_hash(resource)
        self._current.set_resource_digest(rtype, rid, digest)
        old = self._before.resource_digest(rtype, rid)
        if old == digest:
            return False
        if old is None:
            self.new += 1
        else:
            self.changed += 1
        self.catalog.observe(resource)
        return True


def write_fhir_delta(
    exported: Path,
    previous: Path,
    run: Path,
    out_fhir: Path,
    changes: ChangedResources,
    *,
    base_end: str,
    end: str,
    patients: Collection[str] | None = None,
    records: Collection[str] | None = None,
) -> DeltaCounts:
    """Move the new and changed resources, which is what ``exported`` holds after an export that asked ``changes``,
    to ``out_fhir``, and add the ids that are gone and, next to ``out_fhir``, the used-codes catalog of what was
    written.

    ``previous`` is the directory of the ledger of the run before and ``run`` that of this run's own ledger. When the
    export held ``patients`` only, a resource is gone only if it was one of theirs, and when it wrote ``records`` only,
    only if it had been written at one of them (Issue #5292).
    """
    exported, out_fhir = Path(exported), Path(out_fhir)
    _require_fresh(out_fhir, exported)
    out_fhir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((exported / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest.get("output", []):
        shutil.move(exported / f"{entry['type']}.ndjson", out_fhir / f"{entry['type']}.ndjson")
    changes.catalog.end_bundle()
    changes.catalog.write(catalog_path_for(str(out_fhir)))
    gone = deleted_resources(previous, run, patients, records)
    if gone:
        with open(out_fhir / DELETED_FILE, "w", encoding="utf-8") as f:
            for rtype, rid, _patient in gone:
                f.write(json.dumps({"resourceType": rtype, "id": rid}, ensure_ascii=False) + "\n")
    counts = DeltaCounts(new=changes.new, changed=changes.changed, deleted=len(gone))
    manifest["incremental"] = {
        "base_end": base_end,
        "end": end,
        "new": counts.new,
        "changed": counts.changed,
        "deleted": counts.deleted,
    }
    (out_fhir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    metadata = exported / "_generator_metadata.json"
    if metadata.is_file():
        shutil.copyfile(metadata, out_fhir / "_generator_metadata.json")
    return counts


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


@dataclass
class RecordInputs:
    """What the output of every record of a CIF is made from (:func:`record_inputs`)."""

    # Per record key, its patient id and a SHA-256 over its inputs.
    digests: dict[str, tuple[str, bytes]]
    facts: ExportFacts
    rows: dict[str, RecordRow]

    @property
    def extracts(self) -> dict[str, dict[str, Any]]:
        """The extract of every record, by record key."""
        return {key: row.extract for key, row in self.rows.items()}


def record_inputs(cif_dir: Path, country: str, end: date) -> RecordInputs:
    """The inputs of every record of the CIF in ``cif_dir``, a run to ``end``: its structural file and what its output
    takes from the patient's other records (:class:`ExportFacts`).

    The narrative, the CSV rows and the FHIR resources of a record follow from these and from the end date of the run,
    whose effect the next-change date of the record announces.
    """
    paths = sorted((Path(cif_dir) / "structural" / "patients").glob("*.json"))
    return _inputs_of({path.stem: _record_row(path.read_bytes()) for path in paths}, country, end)


def _record_row(raw: bytes) -> RecordRow:
    """What is kept of the record in the structural file with the content ``raw``."""
    record = json.loads(raw)
    patient = record.get("patient") or {}
    return RecordRow(
        patient=str(patient.get("patient_id") or ""),
        content=hashlib.sha256(compact_text(raw, record)).digest(),
        patient_part=_text_digest(record_text(patient, indent=None)),
        extract=record_extract(record),
    )


def _text_digest(text: str) -> bytes:
    return hashlib.sha256(text.encode("utf-8")).digest()


def _inputs_of(rows: dict[str, RecordRow], country: str, end: date) -> RecordInputs:
    """The inputs of the records whose ``rows`` these are, which hold every record of their patients."""
    extracts = {key: row.extract for key, row in rows.items()}
    facts = gather_export_facts(extracts.items, country, end.isoformat())
    texts = facts.inputs(
        {key: row.content.hex() for key, row in rows.items()},
        {key: _text_digest(json.dumps(e, sort_keys=True, ensure_ascii=False)).hex() for key, e in extracts.items()},
    )
    return RecordInputs({key: (facts.patients[key], _text_digest(text)) for key, text in texts}, facts, rows)


class WorkingRecords:
    """The record files a resume works with: the file of a record is written when something first needs it."""

    def __init__(self, dataset: CIFDataset, cif_dir: Path) -> None:
        """Start the CIF directory ``cif_dir`` of the finished ``dataset``, without any record."""
        self._writer = RecordWriter(dataset, str(cif_dir), indent=None)
        self._records = {record_key(record, index): record for index, record in enumerate(dataset.patients)}
        self._written: set[str] = set()

    def write(self, keys: Iterable[str]) -> None:
        """Write the files of the records ``keys`` that are not there yet."""
        for key in sorted(set(keys) - self._written):
            self._write(key)

    def _write(self, key: str) -> bytes:
        self._written.add(key)
        return self._writer.write(key, self._records[key]).encode("utf-8")

    def inputs(self, previous: Path | None, country: str, end: date) -> RecordInputs:
        """The inputs of every record of the dataset, a run to ``end``, as :func:`record_inputs` gives them.

        A visit that had ended by the end date of the run before is final: its record is the one that run wrote, unless
        its next-change date has come (something of it was after that end date, or it was still open) or its patient
        reads differently now (a death). Its row is therefore taken from the ledger of ``previous``, and the record is
        not built. Without ``previous`` (a full recompute) every record is built.
        """
        known: dict[str, RecordRow] = {}
        if previous is not None:
            with open_ledger(previous) as before:
                due, dated = before.record_next_changes(end)
                rows = before.record_rows({str(r.patient.patient_id) for r in self._records.values()})
            known = {key: row for key, row in rows.items() if key in dated and key not in due}
        rows = {}
        for key in sorted(self._records):
            row = known.get(key)
            if row is None or row.patient_part != _text_digest(self._writer.patient_text(self._records[key])):
                row = _record_row(self._write(key))
            rows[key] = row
        return _inputs_of(rows, country, end)


def records_to_write(now: RecordInputs, previous: Path, end: date) -> set[str]:
    """The records whose narrative and exports a resume to ``end`` writes again.

    A record is one of them when its inputs differ from those in the ledger of ``previous`` (it is new, the simulation
    wrote it differently, or another record of the patient changed what it takes from them), when its own next-change
    date has come, or when no such date was collected. Any other record has the output it had.
    """
    with open_ledger(previous) as before:
        old = before.record_inputs()
        due, dated = before.record_next_changes(end)
    return {
        key
        for key, (_patient, digest) in now.digests.items()
        if old.get(key) != digest or key in due or key not in dated
    }


def records_to_refresh(now: RecordInputs, previous: Path, end: date) -> set[str]:
    """The records at which the run of the ledger in ``previous`` wrote a Patient or a Coverage that the date changes by
    ``end``: a resume that does not write the record writes those resources (``PartialExport.refreshed``)."""
    with open_ledger(previous) as before:
        return before.records_to_refresh(end) & now.digests.keys()


class HeldElsewhere:
    """Tells a partial export which resources belong to a record it does not write (``PartialExport.held_elsewhere``).

    The ledger in ``previous`` names the record each resource was written at. When that record is still in the CIF, is
    not written by this run and is earlier than the one that builds the resource now, its copy stands. The resources
    left out this way are collected in ``several``: more than one record builds them.
    """

    def __init__(self, before: Ledger, facts: ExportFacts, records: Collection[str]) -> None:
        self.before = before
        self.marks = facts.marks
        self.records = records
        self.several: set[tuple[str, str]] = set()

    def __call__(self, rtype: str, rid: str, record: str) -> bool:
        """Whether an earlier record that this run does not write holds ``rtype/rid``."""
        holder = self.before.resource_record(rtype, rid)
        if not holder or holder in self.records or holder not in self.marks:
            return False
        if self.marks[holder] >= self.marks[record]:
            return False
        self.several.add((rtype, rid))
        return True


def patients_with_a_lost_resource(previous: Path, run: Path, now: RecordInputs, records: Collection[str]) -> set[str]:
    """The patients of whom one of ``records`` no longer builds a resource that another record of theirs, not written
    by this run, may build.

    Only writing every record of such a patient tells whether the resource is gone or has moved. ``previous`` and
    ``run`` are the directories of the two ledgers.
    """
    left_out = {patient for key, (patient, _digest) in now.digests.items() if key not in records}
    lost = deleted_resources(previous, run, None, records, several=True)
    return {patient for _type, _id, patient in lost} & left_out


def gone_records(previous: Path, patients: Collection[str] | None, now: Collection[str]) -> set[str]:
    """The records of the ledger in ``previous`` (of ``patients`` when given) that are not among the keys ``now``."""
    with open_ledger(previous) as before:
        return set(before.record_digests(patients)) - set(now)


def record_hashes(
    full_dir: Path, formats: Sequence[str], records: Collection[str] | None = None
) -> dict[str, tuple[str, bytes]]:
    """Per CIF record key, its patient id and a SHA-256 over its structural file, narrative files and CSV rows.

    With ``records``, those records only: the output of the others was not produced by this run (Issue #5292), so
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
        h.update(compact_text(raw, record))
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
    inputs: RecordInputs | None = None,
) -> DeltaCounts:
    """Write the CIF (and CSV) files of new and changed records of ``full_dir`` into the fresh ``out_dir``.

    ``previous`` is the directory of the ledger of the run before and ``run`` that of this run's own ledger, which
    receives the record digests. When the export held ``patients`` only, a record is deleted only if it was theirs.
    With ``records`` the run wrote those records only (Issue #5292); ``inputs``, whose digests the ledger receives too,
    then names every record of the CIF, and only a record that is not among them counts as deleted.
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
    digests = {} if inputs is None else inputs.digests
    with Ledger(Path(run) / LEDGER_FILE) as current:
        for key, (patient, digest) in now.items():
            _set_record(current, key, patient, digest, inputs)
        headers.update(_csv_headers(full_dir) if with_csv else {})
        for name, header in headers.items():
            current.set_csv_header(name, header)
    new_keys = sorted(k for k in now if k not in old)
    changed_keys = sorted(k for k in now if k in old and old[k] != now[k][1])
    deleted_keys = sorted(set(old) - set(digests or now))
    send = set(new_keys) | set(changed_keys)

    cif, out_cif = full_dir / "cif", out_dir / "cif"
    patients_dir = out_cif / "structural" / "patients"
    patients_dir.mkdir(parents=True, exist_ok=True)
    docs, out_docs = _narrative_docs_dir(cif), None
    if docs.is_dir():
        out_docs = out_cif / docs.relative_to(cif)
    for key in sorted(send):
        record = json.loads((cif / "structural" / "patients" / f"{key}.json").read_text(encoding="utf-8"))
        (patients_dir / f"{key}.json").write_text(record_text(record), encoding="utf-8")
        if out_docs is None:
            continue
        for enc in record_narrative_dirs(record):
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


def _set_record(ledger: Ledger, key: str, patient: str, digest: bytes, inputs: RecordInputs | None) -> None:
    """Store the output ``digest`` of a record with what ``inputs`` holds of it."""
    if inputs is None:
        ledger.set_record(key, patient, digest)
    else:
        ledger.set_record(key, patient, digest, inputs.digests[key][1], inputs.rows[key])


def ledger_from_output(output: Path, formats: Sequence[str], run: Path, inputs: RecordInputs | None = None) -> None:
    """Complete the ledger in ``run`` (the export's owners) with the digests of a full output directory and of the
    ``inputs`` of its records; without those the next resume writes every record of the patients it recomputes."""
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
        for key, (patient, digest) in record_hashes(output, formats).items():
            _set_record(current, key, patient, digest, inputs)
        for name, header in _csv_headers(output).items():
            current.set_csv_header(name, header)


def add_contributions(
    full_dir: Path,
    run: Path,
    narrative: Mapping[str, Mapping[str, Any]],
    changes: NextChanges | None = None,
    records: Collection[str] | None = None,
    patients: Collection[str] = (),
) -> None:
    """Store in the ledger in ``run`` what each exported record adds to the cohort summary and the run totals.

    ``narrative`` is the per-record counts of the narrative pass (``NarrativePass.record_counts``). ``changes`` holds
    the next change dates reported while the run was finished and exported; without it the ledger records that no date
    was collected, and the next resume recomputes these records. With ``records`` only those records are stored: the
    others were not written by this run (Issue #5292), and their rows of the run before stand. ``patients`` are further
    patients the run recomputed, of whom it may have written no record; their next-change dates are stored too.
    """
    cif = Path(full_dir) / "cif"
    country = str(json.loads((cif / "metadata.json").read_text(encoding="utf-8")).get("country") or "")
    seen = {patient for patient in patients if patient}
    with Ledger(Path(run) / LEDGER_FILE) as current:
        for path in sorted((cif / "structural" / "patients").glob("*.json")):
            key = path.stem
            if records is not None and key not in records:
                continue
            record = json.loads(path.read_text(encoding="utf-8"))
            patient, summary = record_summary(record, country=country)
            documents = narrative.get(key) or {}
            next_change, refresh = None, ""
            if changes is not None:
                day = changes.record_next_change_date(key)
                next_change = day.isoformat() if day else ""
                day = changes.record_refresh_date(key)
                refresh = day.isoformat() if day else ""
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
                refresh,
            )
            if patient:
                seen.add(patient)
        for patient in sorted(seen):
            next_change = None
            if changes is not None:
                day = changes.next_change_date(patient)
                next_change = day.isoformat() if day else ""
            current.set_patient_next_change(patient, next_change)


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
