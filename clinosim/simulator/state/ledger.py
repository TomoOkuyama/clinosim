"""The ledger: a digest of everything a saved state has written so far, kept per patient.

A delta run compares what it would write now with the ledger of the run before, so "changed" means the same for the
CIF records, the CSV rows and the FHIR resources. The digest leaves out ``meta.lastUpdated``, the one wall-clock
field of a resource, so a re-export of unchanged content gives the same digest.

The ledger is one SQLite file that is read and written row by row, so a run does not hold it in memory:

* ``fhir(type, id, patient, hash)``: one row per resource. ``patient`` is the patient whose record emitted it, or
  ``""`` for a resource that belongs to no patient (facility, staff, payers, pharmacies).
* ``records(key, patient, hash)``: one row per CIF record.
* ``csv_tables(name, header)``: every CSV table the dataset has had, so a delta holds the same tables whichever
  patients it was exported from.
* ``patients(patient, contribution, next_change)``: what each patient adds to the cohort summary and the run totals
  (JSON), and the first later end date at which the patient's output changes with no new event
  (:mod:`clinosim.next_change`): ``""`` when only a new record can change it, ``NULL`` when no date was collected.

A run that exports only some patients replaces the rows of those patients and adds or updates the shared rows it
wrote (:func:`merge_ledger`). Shared rows are never removed by such a run: the patients it did not export may still
refer to them.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from collections.abc import Collection, Iterator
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

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS fhir (type TEXT NOT NULL, id TEXT NOT NULL, patient TEXT NOT NULL, "
    "hash BLOB NOT NULL, PRIMARY KEY (type, id)) WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS records (key TEXT PRIMARY KEY, patient TEXT NOT NULL, hash BLOB NOT NULL) "
    "WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS patients (patient TEXT PRIMARY KEY, contribution TEXT NOT NULL, next_change TEXT) "
    "WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS csv_tables (name TEXT PRIMARY KEY, header TEXT NOT NULL) WITHOUT ROWID",
)
# The tables with rows per patient, and the key that orders each.
_TABLES = ("fhir", "records", "patients")
_ORDER = {"fhir": "type, id", "records": "key", "patients": "patient", "csv_tables": "name"}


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


class Ledger:
    """One open ledger file. Use it as a context manager; leaving it normally commits."""

    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        """Open the ledger file ``path``, creating it and its tables unless ``read_only``."""
        if read_only:
            self.db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
        else:
            self.db = sqlite3.connect(path)
            for statement in _SCHEMA:
                self.db.execute(statement)

    def __enter__(self) -> Ledger:
        """The open ledger."""
        return self

    def __exit__(
        self, kind: type[BaseException] | None, _error: BaseException | None, _trace: TracebackType | None
    ) -> None:
        """Commit (unless an exception leaves the block) and close."""
        if kind is None:
            self.db.commit()
        self.db.close()

    def own_resource(self, rtype: str, rid: str, patient: str) -> None:
        """Record that the export wrote ``rtype/rid`` for ``patient`` (``""``: no patient); the digest comes later."""
        if rtype in SHARED_RESOURCE_TYPES:
            patient = ""
        self.db.execute("INSERT OR IGNORE INTO fhir VALUES (?, ?, ?, ?)", (rtype, rid, patient, _NO_DIGEST))

    def set_resource_digest(self, rtype: str, rid: str, digest: bytes) -> None:
        """Store the digest of ``rtype/rid``; a resource the export named no patient for is a shared one."""
        self.db.execute(
            "INSERT INTO fhir VALUES (?, ?, '', ?) ON CONFLICT (type, id) DO UPDATE SET hash = excluded.hash",
            (rtype, rid, digest),
        )

    def resource_digest(self, rtype: str, rid: str) -> bytes | None:
        """The stored digest of ``rtype/rid``, or ``None`` when the ledger has no such resource."""
        row = self.db.execute("SELECT hash FROM fhir WHERE type = ? AND id = ?", (rtype, rid)).fetchone()
        return None if row is None else row[0]

    def fhir_rows(self) -> Iterator[tuple[str, str, str, bytes]]:
        """``(type, id, patient, digest)`` of every resource, ordered by type and id."""
        yield from self.db.execute("SELECT type, id, patient, hash FROM fhir ORDER BY type, id")

    def set_record(self, key: str, patient: str, digest: bytes) -> None:
        """Store the digest of the CIF record ``key`` of ``patient``."""
        self.db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?)", (key, patient, digest))

    def record_digests(self, patients: Collection[str] | None = None) -> dict[str, bytes]:
        """Digest by record key, of ``patients`` only when given."""
        if patients is None:
            return dict(self.db.execute("SELECT key, hash FROM records"))
        _select(self.db, patients)
        return dict(self.db.execute("SELECT key, hash FROM records WHERE patient IN (SELECT patient FROM selected)"))

    def set_csv_header(self, name: str, header: list[str]) -> None:
        """Store the header of the CSV table ``name``."""
        self.db.execute("INSERT OR REPLACE INTO csv_tables VALUES (?, ?)", (name, json.dumps(header)))

    def csv_headers(self) -> dict[str, list[str]]:
        """The header of every CSV table by name."""
        return {name: json.loads(header) for name, header in self.db.execute("SELECT name, header FROM csv_tables")}

    def set_contribution(self, patient: str, contribution: dict[str, Any], next_change: str | None) -> None:
        """Store what ``patient`` adds to the cohort summary and the run totals, and the next change date of their
        output (``""``: none; ``None``: not collected)."""
        text = json.dumps(contribution, sort_keys=True, ensure_ascii=False)
        self.db.execute("INSERT OR REPLACE INTO patients VALUES (?, ?, ?)", (patient, text, next_change))

    def next_changes(self, end: date) -> tuple[set[str], set[str]]:
        """The patients whose next change date is on or before ``end``, and all patients whose date was collected."""
        due: set[str] = set()
        dated: set[str] = set()
        for patient, day in self.db.execute("SELECT patient, next_change FROM patients"):
            if day is None:
                continue
            dated.add(patient)
            if day and day <= end.isoformat():
                due.add(patient)
        return due, dated

    def contributions(self) -> Iterator[dict[str, Any]]:
        """The contribution of every patient, ordered by patient id."""
        for (text,) in self.db.execute("SELECT contribution FROM patients ORDER BY patient"):
            yield json.loads(text)


def _select(db: sqlite3.Connection, patients: Collection[str]) -> None:
    """Fill the temporary table ``selected`` with ``patients``."""
    db.execute("CREATE TEMP TABLE IF NOT EXISTS selected (patient TEXT PRIMARY KEY)")
    db.execute("DELETE FROM selected")
    # "" stands for the shared resources and is never a patient.
    db.executemany("INSERT OR IGNORE INTO selected VALUES (?)", [(p,) for p in patients if p])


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


def deleted_resources(previous: Path, current: Path, patients: Collection[str] | None) -> list[tuple[str, str]]:
    """``(type, id)`` of the resources of the ledger in ``previous`` that the ledger in ``current`` no longer has.

    With ``patients`` only their resources count: the rest of the cohort and the shared resources were not exported,
    so their absence says nothing.
    """
    with Ledger(Path(current) / LEDGER_FILE) as ledger:
        db = ledger.db
        db.execute("ATTACH DATABASE ? AS before", (str(Path(previous) / LEDGER_FILE),))
        where = ""
        if patients is not None:
            _select(db, patients)
            where = "AND p.patient IN (SELECT patient FROM selected)"
        gone = db.execute(
            "SELECT p.type, p.id FROM before.fhir AS p WHERE NOT EXISTS "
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
            "records": "key, patient, hash",
            "patients": "patient, contribution",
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
        _select(db, recomputed)
        db.execute(
            "UPDATE main.patients SET next_change = "
            "(SELECT p.next_change FROM before.patients AS p WHERE p.patient = main.patients.patient) "
            "WHERE patient NOT IN (SELECT patient FROM selected) "
            "AND patient IN (SELECT patient FROM before.patients)"
        )
        db.commit()


def merge_ledger(previous: Path, current: Path, directory: Path, patients: Collection[str] | None) -> None:
    """Write the ledger of the next run into ``directory`` from the run's own ledger in ``current``.

    With every patient exported (``patients`` is ``None``) that is the run's ledger itself. With a subset it is the
    ledger in ``previous`` with the rows of ``patients`` replaced, and the shared resources the run wrote added or
    updated, in one transaction. The file is written row by row in key order, so two ledgers with the same rows are the
    same bytes however they were put together.
    """
    target = Path(directory) / LEDGER_FILE
    merged = Path(current) / LEDGER_FILE
    if patients is not None:
        merged = Path(current) / f"merged-{LEDGER_FILE}"
        shutil.copyfile(Path(previous) / LEDGER_FILE, merged)
        with Ledger(merged) as ledger:
            db = ledger.db
            db.execute("ATTACH DATABASE ? AS run", (str(Path(current) / LEDGER_FILE),))
            _select(db, patients)
            for table in _TABLES:
                db.execute(f"DELETE FROM main.{table} WHERE patient IN (SELECT patient FROM selected)")
                db.execute(f"INSERT OR REPLACE INTO main.{table} SELECT * FROM run.{table}")
            db.execute("INSERT OR REPLACE INTO main.csv_tables SELECT * FROM run.csv_tables")
            db.commit()
    target.unlink(missing_ok=True)
    with Ledger(target) as ledger:
        db = ledger.db
        db.execute("ATTACH DATABASE ? AS source", (str(merged),))
        for table, order in _ORDER.items():
            db.execute(f"INSERT INTO main.{table} SELECT * FROM source.{table} ORDER BY {order}")
        db.commit()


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
