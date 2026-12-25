"""The ledger: a hash of everything a saved state has written so far.

A delta run compares what it would write now with the ledger of the run before,
so "changed" means the same for the CIF records, the CSV rows and the FHIR
resources. The hash leaves out ``meta.lastUpdated``, the one wall-clock field of a
resource, so a re-export of unchanged content hashes the same.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from clinosim.simulator.state.checkpoint import StateError

LEDGER_FILE = "ledger.sqlite"
NO_LEDGER_MESSAGE = (
    "the saved state has no ledger; it was saved before delta output existed. "
    "Start again with --save-state on a new HOME"
)


@dataclass
class Ledger:
    """Hex digests of what was written: FHIR resources by (type, id), CIF records by key."""

    fhir: dict[tuple[str, str], str] = field(default_factory=dict)
    records: dict[str, str] = field(default_factory=dict)


def resource_hash(resource: dict) -> str:
    """SHA-256 of the canonical JSON of a resource without ``meta.lastUpdated``."""
    meta = resource.get("meta")
    if isinstance(meta, dict) and "lastUpdated" in meta:
        kept = {k: v for k, v in meta.items() if k != "lastUpdated"}
        resource = {k: v for k, v in resource.items() if k != "meta"}
        if kept:
            resource["meta"] = kept
    text = json.dumps(resource, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_ledger(ledger: Ledger, directory: Path) -> None:
    """Write the ledger as SQLite, rows in sorted order so the same ledger gives the same bytes."""
    path = Path(directory) / LEDGER_FILE
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    try:
        con.execute("CREATE TABLE fhir (type TEXT NOT NULL, id TEXT NOT NULL, hash TEXT NOT NULL)")
        con.execute("CREATE TABLE records (key TEXT NOT NULL, hash TEXT NOT NULL)")
        con.executemany("INSERT INTO fhir VALUES (?, ?, ?)", [(t, i, h) for (t, i), h in sorted(ledger.fhir.items())])
        con.executemany("INSERT INTO records VALUES (?, ?)", sorted(ledger.records.items()))
        con.commit()
    finally:
        con.close()


def read_ledger(directory: Path) -> Ledger:
    """Read the ledger written by :func:`write_ledger`."""
    path = Path(directory) / LEDGER_FILE
    if not path.is_file():
        raise StateError(NO_LEDGER_MESSAGE)
    con = sqlite3.connect(path)
    try:
        fhir = {(t, i): h for t, i, h in con.execute("SELECT type, id, hash FROM fhir")}
        records = {k: h for k, h in con.execute("SELECT key, hash FROM records")}
    finally:
        con.close()
    return Ledger(fhir=fhir, records=records)


def check_ledger_readable(directory: Path) -> None:
    """Refuse a state whose ledger is missing or is not a ledger, without loading its rows.

    Opens the file read-only and runs one cheap query per table, so a resume learns this before it writes anything.
    """
    path = Path(directory) / LEDGER_FILE
    if not path.is_file():
        raise StateError(NO_LEDGER_MESSAGE)
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            con.execute("SELECT 1 FROM fhir LIMIT 1").fetchall()
            con.execute("SELECT 1 FROM records LIMIT 1").fetchall()
        finally:
            con.close()
    except sqlite3.Error as e:
        raise StateError(f"the ledger of the saved state cannot be read ({e}). {NO_LEDGER_MESSAGE}") from e


def fhir_ledger(fhir_dir: Path) -> dict[tuple[str, str], str]:
    """Hash every resource of the ``<Type>.ndjson`` files listed in ``manifest.json``."""
    fhir_dir = Path(fhir_dir)
    manifest = json.loads((fhir_dir / "manifest.json").read_text(encoding="utf-8"))
    out: dict[tuple[str, str], str] = {}
    for entry in manifest.get("output", []):
        rtype = entry["type"]
        with open(fhir_dir / f"{rtype}.ndjson", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    resource = json.loads(line)
                    out[(rtype, resource["id"])] = resource_hash(resource)
    return out
