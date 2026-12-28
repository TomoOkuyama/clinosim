"""The ledger: a digest of everything a saved state has written so far, kept per patient.

A delta run compares what it would write now with the ledger of the run before, so "changed" means the same for the
CIF records, the CSV rows and the FHIR resources. The digest leaves out ``meta.lastUpdated``, the one wall-clock
field of a resource, so a re-export of unchanged content gives the same digest.

The ledger is one SQLite file that is read and written row by row, so a run does not hold it in memory:

* ``fhir(type, id, patient, record, hash, several)``: one row per resource. ``patient`` is the patient whose record
  emitted it, or ``""`` for a resource that belongs to no patient (facility, staff, payers, pharmacies), and
  ``record`` is the CIF record it is written at (``""`` for a shared one): the earliest record that builds it, so a
  resume that writes some records leaves alone what the others hold. ``several`` is 1 when another record has built it
  too, and so may hold it once the first one no longer does.
* ``records(key, patient, hash, inputs, next_change, refresh, contribution, content, patient_part, extract)``: one row
  per CIF record. ``hash`` is the digest of its output and ``inputs`` the digest of what that output is made from (its
  structural file and what it takes from the patient's other records, ``ExportFacts.inputs``). ``next_change`` is the
  first later end date at which the record's output changes with no new event (``""``: only a new record can change it;
  ``NULL``: no date was collected) and ``refresh`` the first at which only the Patient or a Coverage written at it does.
  ``contribution`` is what the record adds to the cohort summary and the run totals (JSON). ``content`` and
  ``patient_part`` are digests of its structural file and of the patient in it, and ``extract`` is what the patient's
  other records read of it (JSON, :mod:`record_extract`): with them a resume does not build the record of a finished
  visit again (:class:`RecordRow`).
* ``csv_tables(name, header)``: every CSV table the dataset has had, so a delta holds the same tables whichever
  patients it was exported from.
* ``patients(patient, next_change)``: the first later end date at which the patient's output changes with no new event
  (:mod:`clinosim.next_change`), never later than the date of any of their records: ``""`` when only a new record can
  change it, ``NULL`` when no date was collected. What a patient adds to the cohort summary is the sum of their
  records' contributions.

A run that exports only some patients replaces the rows of those patients and adds or updates the shared rows it
wrote (:func:`merge_ledger`). Shared rows are never removed by such a run: the patients it did not export may still
refer to them.

The hashes and the contributions state what the output *is*, so a resume and a full recompute of the same end date
hold the same ones. A next-change date is a hint about when to look again, and a resume keeps the hint that the run
which wrote the row gave it. Some of those dates are anchored on that run's end date rather than on the patient --
the day an immunization history is drawn to, a dispense held at the end date, the season of a checkup two years out --
so a kept hint can be older than the one a full recompute of the same end date writes. Reading a hint must therefore
treat it as a lower bound: an older hint brings the next look at the row forward, which costs work but never skips
any, while a hint later than the truth would miss a change. Nothing may turn a hint into a claim about the output.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import TracebackType
from typing import Any

from clinosim.simulator.state.checkpoint import StateError

LEDGER_FILE = "ledger.sqlite"
NO_LEDGER_MESSAGE = (
    "the saved state has no ledger; it was saved before delta output existed. "
    "Start again with --save-state on a new HOME"
)
# Resource types that describe the facility, its staff and the organisations it deals with. They belong to no
# patient, whichever patient's record happened to emit them first.
SHARED_RESOURCE_TYPES = frozenset({"Organization", "Location", "Practitioner", "PractitionerRole"})
_NO_DIGEST = b""
# How many resources a run holds in memory before it writes them to its ledger, in the order of the table.
_RESOURCES_HELD = 50_000
# A ledger is written into a directory that a killed run leaves behind and the next one discards, so it needs no
# journal on disk to go back to; the page cache (KiB, negative by SQLite's convention) keeps the index in memory.
_READING = f"PRAGMA mmap_size = {1 << 30}"  # an export looks up every resource, in no order of the file
_WRITING = ("PRAGMA journal_mode = MEMORY", "PRAGMA cache_size = -65536")

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS fhir (type TEXT NOT NULL, id TEXT NOT NULL, patient TEXT NOT NULL, "
    "record TEXT NOT NULL DEFAULT '', hash BLOB NOT NULL, several INTEGER NOT NULL DEFAULT 0, "
    "PRIMARY KEY (type, id)) WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS records (key TEXT PRIMARY KEY, patient TEXT NOT NULL, hash BLOB NOT NULL, "
    "inputs BLOB NOT NULL DEFAULT x'', next_change TEXT, refresh TEXT, contribution TEXT, content BLOB, "
    "patient_part BLOB, extract TEXT) WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS patients (patient TEXT PRIMARY KEY, next_change TEXT) WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS csv_tables (name TEXT PRIMARY KEY, header TEXT NOT NULL) WITHOUT ROWID",
    "CREATE INDEX IF NOT EXISTS fhir_patient ON fhir (patient)",
    "CREATE INDEX IF NOT EXISTS records_patient ON records (patient)",
)
# The tables with rows per patient, and the key that orders each.
_TABLES = ("fhir", "records", "patients")


def resource_hash(resource: dict) -> bytes:
    """SHA-256 (32 bytes) of the canonical JSON of a resource without ``meta.lastUpdated``."""
    meta = resource.get("meta")
    if isinstance(meta, dict) and "lastUpdated" in meta:
        kept = {k: v for k, v in meta.items() if k != "lastUpdated"}
        resource = {k: v for k, v in resource.items() if k != "meta"}
        if kept:
            resource["meta"] = kept
    text = json.dumps(resource, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).digest()


@dataclass(frozen=True)
class RecordRow:
    """What is kept of a CIF record so that a later run need not build it again."""

    patient: str
    content: bytes  # digest of the compact text of the structural file
    patient_part: bytes  # digest of the compact text of its patient
    extract: dict[str, Any]


class Ledger:
    """One open ledger file. Use it as a context manager; leaving it normally commits."""

    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        """Open the ledger file ``path``, creating it and its tables unless ``read_only``."""
        if read_only:
            self.db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
            self.db.execute(_READING)
        else:
            self.db = sqlite3.connect(path)
            for statement in (*_WRITING, *_SCHEMA):
                self.db.execute(statement)
        # Resources not written yet: by type and id their patient, record (None: not named yet), digest and several.
        self._held: dict[tuple[str, str], list[Any]] = {}
        self._last: tuple[tuple[str, str], tuple[str, bytes] | None] | None = None

    def __enter__(self) -> Ledger:
        """The open ledger."""
        return self

    def __exit__(
        self, kind: type[BaseException] | None, _error: BaseException | None, _trace: TracebackType | None
    ) -> None:
        """Commit (unless an exception leaves the block) and close."""
        if kind is None:
            self._write_held()
            self.db.commit()
        self.db.close()

    def own_resource(self, rtype: str, rid: str, patient: str, record: str = "") -> None:
        """Record that the export wrote ``rtype/rid`` for ``patient`` (``""``: no patient) from the CIF record
        ``record`` (``""``: none); the digest comes later. Called again for a later record that builds the same
        resource, it keeps the first and notes that there are several."""
        if rtype in SHARED_RESOURCE_TYPES:
            patient, record = "", ""
        held = self._hold(rtype, rid)
        if held[1] is None:
            held[0], held[1] = patient, record
        elif held[1] != record:
            held[3] = 1

    def _hold(self, rtype: str, rid: str) -> list[Any]:
        """The values of ``rtype/rid`` that wait to be written."""
        held = self._held.get((rtype, rid))
        if held is None:
            if len(self._held) >= _RESOURCES_HELD:
                self._write_held()
            held = self._held[(rtype, rid)] = ["", None, _NO_DIGEST, 0]
        return held

    def _write_held(self) -> None:
        """Write the resources held in memory; one that is in the file already keeps its patient and record."""
        self.db.executemany(
            "INSERT INTO fhir VALUES (?1, ?2, ?3, COALESCE(?4, ''), ?5, ?6) ON CONFLICT (type, id) DO UPDATE SET "
            "several = several OR excluded.several OR (?4 IS NOT NULL AND record <> ?4), "
            "hash = CASE WHEN excluded.hash = x'' THEN hash ELSE excluded.hash END",
            ((*key, *self._held[key]) for key in sorted(self._held)),
        )
        self._held.clear()

    def _resource(self, rtype: str, rid: str) -> tuple[str, bytes] | None:
        """The record and the digest of ``rtype/rid`` in the file. An export asks for the one and then for the other,
        so the last answer is kept."""
        key = (rtype, rid)
        if self._held:
            self._write_held()
            self._last = None
        if self._last is None or self._last[0] != key:
            row = self.db.execute("SELECT record, hash FROM fhir WHERE type = ? AND id = ?", key).fetchone()
            self._last = (key, row)
        return self._last[1]

    def resource_record(self, rtype: str, rid: str) -> str:
        """The CIF record ``rtype/rid`` is written at, ``""`` when it is none or the ledger has no such resource."""
        row = self._resource(rtype, rid)
        return "" if row is None else row[0]

    def set_resource_digest(self, rtype: str, rid: str, digest: bytes) -> None:
        """Store the digest of ``rtype/rid``; a resource the export named no patient for is a shared one."""
        self._hold(rtype, rid)[2] = digest

    def digest_resource(self, resource: dict) -> None:
        """Store the digest of ``resource`` as it is written."""
        self.set_resource_digest(resource["resourceType"], resource["id"], resource_hash(resource))

    def resource_digest(self, rtype: str, rid: str) -> bytes | None:
        """The stored digest of ``rtype/rid``, or ``None`` when the ledger has no such resource."""
        row = self._resource(rtype, rid)
        return None if row is None else row[1]

    def fhir_rows(self) -> Iterator[tuple[str, str, str, bytes]]:
        """``(type, id, patient, digest)`` of every resource, ordered by type and id."""
        yield from self.db.execute("SELECT type, id, patient, hash FROM fhir ORDER BY type, id")

    def set_record(
        self, key: str, patient: str, digest: bytes, inputs: bytes = _NO_DIGEST, row: RecordRow | None = None
    ) -> None:
        """Store the digest of the output of the CIF record ``key`` of ``patient`` and of its inputs, and its ``row``,
        keeping its next change date and its contribution, which :meth:`set_record_contribution` writes in its own
        pass."""
        kept: tuple[bytes | None, bytes | None, str | None] = (None, None, None)
        if row is not None:
            kept = (row.content, row.patient_part, json.dumps(row.extract, ensure_ascii=False))
        self.db.execute(
            "INSERT INTO records VALUES (?, ?, ?, ?, NULL, NULL, NULL, ?, ?, ?) ON CONFLICT (key) DO UPDATE SET "
            "patient = excluded.patient, hash = excluded.hash, inputs = excluded.inputs, content = excluded.content, "
            "patient_part = excluded.patient_part, extract = excluded.extract",
            (key, patient, digest, inputs, *kept),
        )

    def record_rows(self, patients: Collection[str]) -> dict[str, RecordRow]:
        """The rows of the records of ``patients`` that have one, by record key."""
        _select(self.db, "selected", patients)
        return {
            key: RecordRow(patient, content, part, json.loads(extract))
            for key, patient, content, part, extract in self.db.execute(
                "SELECT key, patient, content, patient_part, extract FROM records "
                "WHERE extract IS NOT NULL AND patient IN (SELECT name FROM selected)"
            )
        }

    def set_record_contribution(
        self,
        key: str,
        patient: str,
        contribution: dict[str, Any],
        next_change: str | None,
        refresh: str = "",
    ) -> None:
        """Store what the CIF record ``key`` adds to the cohort summary and the run totals, the next change date of its
        output (``""``: none; ``None``: not collected) and that of the Patient and Coverage written at it, keeping the
        digest when there is one."""
        text = json.dumps(contribution, sort_keys=True, ensure_ascii=False)
        self.db.execute(
            "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL) ON CONFLICT (key) DO UPDATE SET "
            "patient = excluded.patient, next_change = excluded.next_change, refresh = excluded.refresh, "
            "contribution = excluded.contribution",
            (key, patient, _NO_DIGEST, _NO_DIGEST, next_change, refresh, text),
        )

    def record_contributions(self) -> Iterator[tuple[str, dict[str, Any]]]:
        """``(patient, contribution)`` of every record that has one, ordered by patient and record key."""
        for patient, text in self.db.execute(
            "SELECT patient, contribution FROM records WHERE contribution IS NOT NULL ORDER BY patient, key"
        ):
            yield patient, json.loads(text)

    def record_next_changes(self, end: date) -> tuple[set[str], set[str]]:
        """The records whose next change date is on or before ``end``, and those whose date was collected."""
        due: set[str] = set()
        dated: set[str] = set()
        for key, day in self.db.execute("SELECT key, next_change FROM records"):
            if day is None:
                continue
            dated.add(key)
            if day and day <= end.isoformat():
                due.add(key)
        return due, dated

    def records_to_refresh(self, end: date) -> set[str]:
        """The records at which a resource is written that a date on or before ``end`` changes alone."""
        return {
            key
            for (key,) in self.db.execute(
                "SELECT key FROM records WHERE refresh <> '' AND refresh <= ?", (end.isoformat(),)
            )
        }

    def record_inputs(self) -> dict[str, bytes]:
        """The digest of the inputs of every record, by record key; ``b""`` for a record that has none stored."""
        return dict(self.db.execute("SELECT key, inputs FROM records"))

    def record_digests(self, patients: Collection[str] | None = None) -> dict[str, bytes]:
        """Digest by record key, of ``patients`` only when given."""
        if patients is None:
            return dict(self.db.execute("SELECT key, hash FROM records"))
        _select(self.db, "selected", patients)
        return dict(self.db.execute("SELECT key, hash FROM records WHERE patient IN (SELECT name FROM selected)"))

    def set_csv_header(self, name: str, header: list[str]) -> None:
        """Store the header of the CSV table ``name``."""
        self.db.execute("INSERT OR REPLACE INTO csv_tables VALUES (?, ?)", (name, json.dumps(header)))

    def csv_headers(self) -> dict[str, list[str]]:
        """The header of every CSV table by name."""
        return {name: json.loads(header) for name, header in self.db.execute("SELECT name, header FROM csv_tables")}

    def set_patient_next_change(self, patient: str, next_change: str | None) -> None:
        """Store the next change date of ``patient``'s output (``""``: none; ``None``: not collected)."""
        self.db.execute("INSERT OR REPLACE INTO patients VALUES (?, ?)", (patient, next_change))

    def next_changes(self, end: date) -> tuple[set[str], set[str], set[str]]:
        """The patients whose next change date is on or before ``end``, those whose date was collected, and all."""
        due: set[str] = set()
        dated: set[str] = set()
        known: set[str] = set()
        for patient, day in self.db.execute("SELECT patient, next_change FROM patients"):
            known.add(patient)
            if day is None:
                continue
            dated.add(patient)
            if day and day <= end.isoformat():
                due.add(patient)
        return due, dated, known


def _select(db: sqlite3.Connection, table: str, names: Collection[str]) -> None:
    """Fill the temporary table ``table`` with ``names`` (patients or record keys)."""
    db.execute(f"CREATE TEMP TABLE IF NOT EXISTS {table} (name TEXT PRIMARY KEY)")
    db.execute(f"DELETE FROM {table}")
    # "" stands for the shared resources and is never a patient or a record.
    db.executemany(f"INSERT OR IGNORE INTO {table} VALUES (?)", [(n,) for n in names if n])


def create_ledger(directory: Path) -> Ledger:
    """Start a new, empty ledger in ``directory``, replacing one that is there."""
    path = Path(directory) / LEDGER_FILE
    path.unlink(missing_ok=True)
    return Ledger(path)


def open_ledger(directory: Path) -> Ledger:
    """Open the ledger of ``directory`` for reading."""
    path = Path(directory) / LEDGER_FILE
    if not path.is_file():
        raise StateError(NO_LEDGER_MESSAGE)
    return Ledger(path, read_only=True)


def deleted_resources(
    previous: Path,
    current: Path,
    patients: Collection[str] | None,
    records: Collection[str] | None = None,
    *,
    several: bool = False,
) -> list[tuple[str, str, str]]:
    """``(type, id, patient)`` of the resources of the ledger in ``previous`` that the ledger in ``current`` no longer
    has.

    With ``patients`` only their resources count: the rest of the cohort and the shared resources were not exported,
    so their absence says nothing. With ``records`` the export wrote those records only, and a resource counts only if
    it was written at one of them (Issue #5292). With ``several`` only a resource that more than one record had built.
    """
    with Ledger(Path(current) / LEDGER_FILE) as ledger:
        db = ledger.db
        db.execute("ATTACH DATABASE ? AS before", (str(Path(previous) / LEDGER_FILE),))
        where = ""
        if patients is not None:
            _select(db, "selected", patients)
            where = "AND p.patient IN (SELECT name FROM selected)"
        if records is not None:
            _select(db, "selected_records", records)
            where += " AND p.record IN (SELECT name FROM selected_records)"
        if several:
            where += " AND p.several"
        gone = db.execute(
            "SELECT p.type, p.id, p.patient FROM before.fhir AS p WHERE NOT EXISTS "
            f"(SELECT 1 FROM main.fhir AS c WHERE c.type = p.type AND c.id = p.id) {where} ORDER BY p.type, p.id"
        ).fetchall()
        db.commit()
    return gone


def changed_patients(previous: Path, current: Path) -> set[str]:
    """The patients whose resources, records or contribution differ between the ledger in ``previous`` and the one in
    ``current``, which holds a full export."""
    out: set[str] = set()
    with Ledger(Path(current) / LEDGER_FILE) as ledger:
        db = ledger.db
        db.execute("ATTACH DATABASE ? AS before", (str(Path(previous) / LEDGER_FILE),))
        columns = {
            "fhir": "type, id, patient, hash",
            "records": "key, patient, hash, contribution",
        }
        for table, names in columns.items():
            for old, new in (("before", "main"), ("main", "before")):
                query = (
                    f"SELECT DISTINCT patient FROM (SELECT {names} FROM {old}.{table} "
                    f"EXCEPT SELECT {names} FROM {new}.{table})"
                )
                out.update(patient for (patient,) in db.execute(query) if patient)
        db.commit()
    return out


def keep_next_changes(previous: Path, current: Path, recomputed: Collection[str]) -> None:
    """Give every patient of the ledger in ``current`` outside ``recomputed`` the next change date of ``previous``.

    A full recompute thereby ends in the same ledger as a resume of the affected patients alone, which does not compute
    the other patients' dates again. A stored date that is earlier than a new one only costs a recompute.
    """
    with Ledger(Path(current) / LEDGER_FILE) as ledger:
        db = ledger.db
        db.execute("ATTACH DATABASE ? AS before", (str(Path(previous) / LEDGER_FILE),))
        _select(db, "selected", recomputed)
        db.execute(
            "UPDATE main.patients SET next_change = "
            "(SELECT p.next_change FROM before.patients AS p WHERE p.patient = main.patients.patient) "
            "WHERE patient NOT IN (SELECT name FROM selected) "
            "AND patient IN (SELECT patient FROM before.patients)"
        )
        db.commit()


def merge_ledger(
    previous: Path,
    current: Path,
    directory: Path,
    patients: Collection[str] | None,
    records: Collection[str] | None = None,
    several: Collection[tuple[str, str]] = (),
    refreshed: Mapping[str, str] | None = None,
) -> None:
    """Write the ledger of the next run into ``directory`` from the run's own ledger in ``current``.

    With every patient exported (``patients`` is ``None``) that is the run's ledger itself. With a subset it is the
    ledger in ``previous`` with the rows of ``patients`` replaced, and the shared resources the run wrote added or
    updated, in one transaction. Only those rows are written; two ledgers with the same rows need not be the same bytes.

    With ``records`` the export wrote those records of the patients only (Issue #5292): the other records and the
    resources written at them keep their rows. ``records`` also names the records that are gone, whose rows are
    dropped. ``several`` are the resources the run built but left to a record it did not write. ``refreshed`` gives the
    new ``refresh`` date of each record of which the run wrote only the resources that a date changes alone.
    """
    target = Path(directory) / LEDGER_FILE
    if patients is None:
        shutil.copyfile(Path(current) / LEDGER_FILE, target)
        return
    shutil.copyfile(Path(previous) / LEDGER_FILE, target)
    with Ledger(target) as ledger:
        db = ledger.db
        db.execute("ATTACH DATABASE ? AS run", (str(Path(current) / LEDGER_FILE),))
        _select(db, "selected", patients)
        if records is None:
            for table in _TABLES:
                db.execute(f"DELETE FROM main.{table} WHERE patient IN (SELECT name FROM selected)")
                db.execute(f"INSERT OR REPLACE INTO main.{table} SELECT * FROM run.{table}")
        else:
            refreshed = refreshed or {}
            _select(db, "selected_records", refreshed)
            db.execute(
                "CREATE TEMP TABLE shared AS SELECT type, id FROM main.fhir "
                "WHERE several AND record IN (SELECT name FROM selected_records)"
            )
            _select(db, "selected_records", records)
            in_records = "IN (SELECT name FROM selected_records)"
            db.execute(f"INSERT INTO shared SELECT type, id FROM main.fhir WHERE several AND record {in_records}")
            db.executemany("INSERT INTO shared VALUES (?, ?)", several)
            db.execute(f"DELETE FROM main.fhir WHERE record {in_records}")
            db.execute("INSERT OR REPLACE INTO main.fhir SELECT * FROM run.fhir")
            db.execute("UPDATE main.fhir SET several = 1 WHERE (type, id) IN (SELECT type, id FROM shared)")
            db.execute(f"DELETE FROM main.records WHERE key {in_records}")
            db.execute("INSERT OR REPLACE INTO main.records SELECT * FROM run.records")
            db.executemany(
                "UPDATE main.records SET refresh = ? WHERE key = ?", [(day, key) for key, day in refreshed.items()]
            )
            db.execute("DELETE FROM main.patients WHERE patient IN (SELECT name FROM selected)")
            db.execute("INSERT OR REPLACE INTO main.patients SELECT * FROM run.patients")
            _bound_by_records(db)
        db.execute("INSERT OR REPLACE INTO main.csv_tables SELECT * FROM run.csv_tables")
        db.commit()


def _bound_by_records(db: sqlite3.Connection) -> None:
    """Bring the next-change date of the ``selected`` patients forward to the earliest one of their records.

    The run that recomputed them wrote some of their records only, so the dates of the others are in the rows that an
    earlier run wrote. A record whose date was never collected leaves the patient without one, too.
    """
    db.execute(
        "UPDATE main.patients SET next_change = (SELECT CASE WHEN COUNT(*) > COUNT(d.day) THEN NULL "
        "ELSE COALESCE(MIN(NULLIF(d.day, '')), '') END FROM "
        "(SELECT main.patients.next_change AS day UNION ALL "
        "SELECT r.next_change FROM main.records AS r WHERE r.patient = main.patients.patient UNION ALL "
        "SELECT r.refresh FROM main.records AS r WHERE r.patient = main.patients.patient) AS d) "
        "WHERE patient IN (SELECT name FROM selected)"
    )


def check_ledger_readable(directory: Path) -> None:
    """Refuse a state whose ledger is missing or is not a ledger, without loading its rows.

    Opens the file read-only and runs one cheap query per table, so a resume learns this before it writes anything.
    """
    try:
        with open_ledger(directory) as ledger:
            for table in _TABLES:
                ledger.db.execute(f"SELECT patient FROM {table} LIMIT 1").fetchall()
            ledger.db.execute("SELECT next_change FROM patients LIMIT 1").fetchall()
            ledger.db.execute("SELECT header FROM csv_tables LIMIT 1").fetchall()
    except sqlite3.Error as e:
        raise StateError(f"the ledger of the saved state cannot be read ({e}). {NO_LEDGER_MESSAGE}") from e
