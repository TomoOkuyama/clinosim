"""The ledger: a digest of everything a saved state has written so far, kept per patient.

A delta run compares what it would write now with the ledger of the run before, so "changed" means the same for the
CIF records, the CSV rows and the FHIR resources. The digest leaves out ``meta.lastUpdated``, the one wall-clock
field of a resource, so a re-export of unchanged content gives the same digest.

The ledger is one SQLite file that is read and written row by row, so a run does not hold it in memory:

* ``fhir(type, id, patient, record, hash)``: one row per resource. ``patient`` is the patient whose record emitted
  it, or ``""`` for a resource that belongs to no patient (facility, staff, payers, pharmacies), and ``record`` is
  the CIF record that emitted it (``""`` for a shared one), so the resources of a record that a resume did not
  regenerate can be told from those of a record that is gone.
* ``records(key, patient, hash, structural, next_change, contribution)``: one row per CIF record, with the digest of
  its structural file alone beside the digest of all its output -- the narrative and the CSV rows of a record follow
  from its structural file, so an unchanged structural digest means the rest is unchanged too -- the first later end
  date
  at which the record's output changes with no new event (``""``: only a new record can change it; ``NULL``: no date
  was collected) and what the record adds to the cohort summary and the run totals (JSON).
* ``csv_tables(name, header)``: every CSV table the dataset has had, so a delta holds the same tables whichever
  patients it was exported from.
* ``patients(patient, next_change, bare_next_change)``: the first later end date at which the patient's output
  changes with no new event (:mod:`clinosim.next_change`), and the earliest such date that was reported outside any
  one record and so reaches every record of the patient: ``""`` when only a new record can change it, ``NULL`` when
  no date was collected. What a patient adds to the cohort summary is the sum of their records' contributions.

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
    "record TEXT NOT NULL DEFAULT '', hash BLOB NOT NULL, PRIMARY KEY (type, id)) WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS records (key TEXT PRIMARY KEY, patient TEXT NOT NULL, hash BLOB NOT NULL, "
    "structural BLOB NOT NULL DEFAULT x'', next_change TEXT, contribution TEXT) WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS patients (patient TEXT PRIMARY KEY, next_change TEXT, bare_next_change TEXT) "
    "WITHOUT ROWID",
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

    def own_resource(self, rtype: str, rid: str, patient: str, record: str = "") -> None:
        """Record that the export wrote ``rtype/rid`` for ``patient`` (``""``: no patient) from the CIF record
        ``record`` (``""``: none); the digest comes later."""
        if rtype in SHARED_RESOURCE_TYPES:
            patient, record = "", ""
        self.db.execute("INSERT OR IGNORE INTO fhir VALUES (?, ?, ?, ?, ?)", (rtype, rid, patient, record, _NO_DIGEST))

    def set_resource_digest(self, rtype: str, rid: str, digest: bytes) -> None:
        """Store the digest of ``rtype/rid``; a resource the export named no patient for is a shared one."""
        self.db.execute(
            "INSERT INTO fhir VALUES (?, ?, '', '', ?) ON CONFLICT (type, id) DO UPDATE SET hash = excluded.hash",
            (rtype, rid, digest),
        )

    def resource_digest(self, rtype: str, rid: str) -> bytes | None:
        """The stored digest of ``rtype/rid``, or ``None`` when the ledger has no such resource."""
        row = self.db.execute("SELECT hash FROM fhir WHERE type = ? AND id = ?", (rtype, rid)).fetchone()
        return None if row is None else row[0]

    def fhir_rows(self) -> Iterator[tuple[str, str, str, bytes]]:
        """``(type, id, patient, digest)`` of every resource, ordered by type and id."""
        yield from self.db.execute("SELECT type, id, patient, hash FROM fhir ORDER BY type, id")

    def set_record(self, key: str, patient: str, digest: bytes, structural: bytes = _NO_DIGEST) -> None:
        """Store the digest of the CIF record ``key`` of ``patient``, and of its structural file alone, keeping its
        next change date and its contribution, which :meth:`set_record_contribution` writes in its own pass."""
        self.db.execute(
            "INSERT INTO records VALUES (?, ?, ?, ?, NULL, NULL) ON CONFLICT (key) DO UPDATE SET "
            "patient = excluded.patient, hash = excluded.hash, structural = excluded.structural",
            (key, patient, digest, structural),
        )

    def set_record_contribution(
        self, key: str, patient: str, contribution: dict[str, Any], next_change: str | None
    ) -> None:
        """Store what the CIF record ``key`` adds to the cohort summary and the run totals, and the next change date
        of its output (``""``: none; ``None``: not collected), keeping the digest when there is one."""
        text = json.dumps(contribution, sort_keys=True, ensure_ascii=False)
        self.db.execute(
            "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (key) DO UPDATE SET "
            "patient = excluded.patient, next_change = excluded.next_change, contribution = excluded.contribution",
            (key, patient, _NO_DIGEST, _NO_DIGEST, next_change, text),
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

    def record_structurals(self) -> dict[str, bytes]:
        """The digest of the structural file of every record, by record key; ``b""`` for a record whose structural
        digest was never written (a ledger from before the column, or a row written by the contribution pass)."""
        return dict(self.db.execute("SELECT key, structural FROM records"))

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

    def set_patient_next_change(self, patient: str, next_change: str | None, bare: str | None) -> None:
        """Store the next change date of ``patient``'s output and the earliest one reported outside any one record
        (``""``: none; ``None``: not collected)."""
        self.db.execute("INSERT OR REPLACE INTO patients VALUES (?, ?, ?)", (patient, next_change, bare))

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

    def bare_next_changes(self, end: date) -> set[str]:
        """The patients with a date on or before ``end`` that was reported outside any one record of theirs."""
        return {
            patient
            for patient, day in self.db.execute("SELECT patient, bare_next_change FROM patients")
            if day and day <= end.isoformat()
        }


def _select(db: sqlite3.Connection, patients: Collection[str]) -> None:
    """Fill the temporary table ``selected`` with ``patients``."""
    db.execute("CREATE TEMP TABLE IF NOT EXISTS selected (patient TEXT PRIMARY KEY)")
    db.execute("DELETE FROM selected")
    # "" stands for the shared resources and is never a patient.
    db.executemany("INSERT OR IGNORE INTO selected VALUES (?)", [(p,) for p in patients if p])


def _select_keys(db: sqlite3.Connection, keys: Collection[str], table: str) -> None:
    """Fill the temporary table ``table`` with the record keys ``keys``."""
    db.execute(f"CREATE TEMP TABLE IF NOT EXISTS {table} (key TEXT PRIMARY KEY)")
    db.execute(f"DELETE FROM {table}")
    # "" stands for a resource that belongs to no single record and is never a record key.
    db.executemany(f"INSERT OR IGNORE INTO {table} VALUES (?)", [(k,) for k in keys if k])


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
    whole_patients: Collection[str] = (),
) -> list[tuple[str, str]]:
    """``(type, id)`` of the resources of the ledger in ``previous`` that the ledger in ``current`` no longer has.

    With ``patients`` only their resources count: the rest of the cohort and the shared resources were not exported,
    so their absence says nothing. With ``records`` the export held those records only (a resume that regenerates
    part of a patient, Issue #5275), and the same reasoning goes one level down: a resource is gone only if the
    record it was recorded at was one of them. A resource that was recorded at no single record counts only for a
    patient in ``whole_patients``, whose every record the export held and who therefore would have re-emitted it.
    """
    with Ledger(Path(current) / LEDGER_FILE) as ledger:
        db = ledger.db
        db.execute("ATTACH DATABASE ? AS before", (str(Path(previous) / LEDGER_FILE),))
        where = ""
        if patients is not None:
            _select(db, patients)
            where = "AND p.patient IN (SELECT patient FROM selected)"
        if records is not None:
            _select_keys(db, records, "selected_records")
            _select_keys(db, whole_patients, "whole_patients")
            where += (
                " AND (p.record IN (SELECT key FROM selected_records)"
                " OR (p.record = '' AND p.patient IN (SELECT key FROM whole_patients)))"
            )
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
        _select(db, recomputed)
        db.execute(
            "UPDATE main.patients SET next_change = "
            "(SELECT p.next_change FROM before.patients AS p WHERE p.patient = main.patients.patient) "
            "WHERE patient NOT IN (SELECT patient FROM selected) "
            "AND patient IN (SELECT patient FROM before.patients)"
        )
        db.commit()


def lower_hints(previous: Path, directory: Path, patients: Collection[str]) -> None:
    """Give each of ``patients`` in the ledger in ``directory`` the earlier of its own next-change dates and those
    of the ledger in ``previous``.

    A run that did not render a patient's records did not run the export passes that report their dates, so the
    dates it computed for them can be later than the truth. A hint must never be later than the truth, only
    earlier (see the module docstring), so the two are combined: not collected (``NULL``) wins over any date, a
    date wins over none (``""``), and of two dates the earlier wins.
    """

    def earlier(a: str | None, b: str | None) -> str | None:
        if a is None or b is None:
            return None
        if not a or not b:
            return a or b
        return min(a, b)

    wanted = {p for p in patients if p}
    if not wanted:
        return
    with open_ledger(previous) as before:
        old = {
            p: (n, b) for p, n, b in before.db.execute("SELECT patient, next_change, bare_next_change FROM patients")
        }
    with Ledger(Path(directory) / LEDGER_FILE) as ledger:
        rows = ledger.db.execute("SELECT patient, next_change, bare_next_change FROM patients").fetchall()
        for patient, next_change, bare in rows:
            if patient not in wanted or patient not in old:
                continue
            was = old[patient]
            ledger.set_patient_next_change(patient, earlier(next_change, was[0]), earlier(bare, was[1]))
        ledger.db.commit()


def merge_ledger(
    previous: Path,
    current: Path,
    directory: Path,
    patients: Collection[str] | None,
    records: Collection[str] | None = None,
    whole_patients: Collection[str] = (),
) -> None:
    """Write the ledger of the next run into ``directory`` from the run's own ledger in ``current``.

    With every patient exported (``patients`` is ``None``) that is the run's ledger itself. With a subset it is the
    ledger in ``previous`` with the rows of ``patients`` replaced, and the shared resources the run wrote added or
    updated, in one transaction. Only those rows are written; two ledgers with the same rows need not be the same bytes.

    With ``records`` the export held those records of those patients only (Issue #5275), so only their rows are
    replaced: a record the run did not render keeps the row of the run that wrote it, hints included. ``records``
    must also name the records that are gone, whose rows are dropped, and ``whole_patients`` the patients whose
    every record the export held, the only ones whose record-less resources the run would have re-emitted.
    """
    target = Path(directory) / LEDGER_FILE
    if patients is None:
        shutil.copyfile(Path(current) / LEDGER_FILE, target)
        return
    shutil.copyfile(Path(previous) / LEDGER_FILE, target)
    with Ledger(target) as ledger:
        db = ledger.db
        db.execute("ATTACH DATABASE ? AS run", (str(Path(current) / LEDGER_FILE),))
        _select(db, patients)
        if records is None:
            for table in _TABLES:
                db.execute(f"DELETE FROM main.{table} WHERE patient IN (SELECT patient FROM selected)")
        else:
            _select_keys(db, records, "selected_records")
            _select_keys(db, whole_patients, "whole_patients")
            db.execute("DELETE FROM main.records WHERE key IN (SELECT key FROM selected_records)")
            db.execute(
                "DELETE FROM main.fhir WHERE record IN (SELECT key FROM selected_records)"
                " OR (record = '' AND patient IN (SELECT key FROM whole_patients))"
            )
            db.execute("DELETE FROM main.patients WHERE patient IN (SELECT patient FROM selected)")
        for table in _TABLES:
            if records is not None and table == "records":
                # The contribution pass walks the whole CIF of the recomputed patients, so the run holds a row for
                # a record it did not render too; that row carries no digest, and the row of the run that rendered
                # the record is the one that stands.
                db.execute(
                    "INSERT OR REPLACE INTO main.records SELECT * FROM run.records "
                    "WHERE key IN (SELECT key FROM selected_records)"
                )
                continue
            db.execute(f"INSERT OR REPLACE INTO main.{table} SELECT * FROM run.{table}")
        db.execute("INSERT OR REPLACE INTO main.csv_tables SELECT * FROM run.csv_tables")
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
