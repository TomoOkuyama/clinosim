"""The checkpoint of a saved engine state: what the state is, and the checks that refuse one from another build.

``checkpoint.json`` sits beside the state file and the ledger. It records the clinosim version and commit, the
configuration, the end date, a digest of the state file, the SHA-256 of the ledger and a fingerprint of the classes the
state holds, so a later load can refuse a state written by a different version, commit or class layout instead of
misreading it.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import importlib
import json
import sqlite3
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import clinosim

CHECKPOINT_FILE = "checkpoint.json"
STATE_FILE = "state.sqlite"
# 2: stable names for the objects units share with the core, records by key in the queue, a hash per unit (#5172).
# 3: the unit store holds the length of each list and the persons a unit refers to, so units load on demand (#5201).
# 4: the ledger keeps the digests and the extract of each record, so finished visits stay closed (#5273).
# 6: one state file with a row per person, record and queued day (#5313).
CHECKPOINT_SCHEMA = 6


class StateError(Exception):
    """A saved state is refused; the message names the field, the saved value and the current value."""


@dataclass
class Checkpoint:
    """What a saved state is: its build, configuration, end date, files and class layout."""

    schema: int
    clinosim_version: str
    commit: str | None
    config: dict[str, Any]
    catchment_population: int
    first_start: str
    end: str
    end_chain: list[str]
    hospital_config_hash: str
    formats: list[str]
    terminology: dict[str, str]
    files: dict[str, str]  # SHA-256 per file; the state file is covered by ``store_digest``
    store_digest: str  # digest of the state file (:func:`store_digest`)
    classes: list[str]  # "module:qualname" of each pickled model class
    class_fingerprint: str


def write_checkpoint(checkpoint: Checkpoint, directory: Path) -> None:
    """Write ``checkpoint`` as ``checkpoint.json`` in ``directory`` (UTF-8, sorted keys, indented)."""
    text = json.dumps(dataclasses.asdict(checkpoint), sort_keys=True, indent=2, ensure_ascii=False)
    (directory / CHECKPOINT_FILE).write_text(text + "\n", encoding="utf-8")


def read_checkpoint(directory: Path) -> Checkpoint:
    """Read ``checkpoint.json`` from ``directory``; :class:`StateError` if missing, unparsable or other schema"""
    path = directory / CHECKPOINT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise StateError(f"{path}: cannot read the checkpoint ({exc})") from exc
    except ValueError as exc:
        raise StateError(f"{path}: the checkpoint is not valid JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise StateError(f"{path}: the checkpoint is not a JSON object")
    schema = data.get("schema")
    if isinstance(schema, int) and schema < CHECKPOINT_SCHEMA:
        raise StateError(
            f"checkpoint schema: saved {schema}, current {CHECKPOINT_SCHEMA}; the state has an older state layout "
            "that this version cannot read. Start again with --save-state on a new HOME"
        )
    if schema != CHECKPOINT_SCHEMA:
        raise StateError(f"checkpoint schema: saved {data.get('schema')!r}, current {CHECKPOINT_SCHEMA}")
    try:
        return Checkpoint(**data)
    except TypeError as exc:
        raise StateError(f"{path}: the checkpoint fields do not match ({exc})") from exc


def _resolve_class(spec: str) -> type:
    """Import the class named ``module:qualname`` (walking nested names) and return it.

    Only modules inside ``clinosim`` are imported: the names come from ``checkpoint.json``, which is not
    authenticated, so a name outside the package raises :class:`StateError` without importing anything.
    """
    module_name, sep, qualname = spec.partition(":")
    if not sep or not module_name or not qualname:
        raise StateError(f"class {spec}: not written as module:qualname")
    if module_name != "clinosim" and not module_name.startswith("clinosim."):
        raise StateError(f"class {spec}: the module is outside clinosim and is not imported")
    try:
        found: Any = importlib.import_module(module_name)
        for part in qualname.split("."):
            found = getattr(found, part)
    except (ImportError, AttributeError, ValueError) as exc:
        raise StateError(f"class {spec}: saved in the state, no longer importable ({exc})") from exc
    if not isinstance(found, type):
        raise StateError(f"class {spec}: saved in the state, now not a class")
    return found


def _layout(cls: type) -> Any:
    """The part of ``cls`` that its fingerprint covers: field names and declared types, or the name alone."""
    if dataclasses.is_dataclass(cls):
        return [[f.name, str(f.type)] for f in dataclasses.fields(cls)]
    model_fields = getattr(cls, "model_fields", None)
    if isinstance(model_fields, dict):
        return [[name, str(info.annotation)] for name, info in model_fields.items()]
    return cls.__name__


def class_fingerprint(specs: Iterable[str]) -> str:
    """SHA-256 of the field layout of the classes named ``module:qualname`` (sorted), so a changed class changes it."""
    layout = [[q, _layout(_resolve_class(q))] for q in sorted(specs)]
    return hashlib.sha256(json.dumps(layout, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def hospital_config_hash(hospital_ops: dict[str, Any]) -> str:
    """SHA-256 of the hospital operations configuration, independent of key order."""
    return hashlib.sha256(
        json.dumps(hospital_ops, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


def terminology_identity(country: str) -> dict[str, str]:
    """The installed terminology a run for ``country`` reads, per source (local files only, no network).

    Covers every fetch-required source that is required for the country or optional for all (an empty
    ``required_for``, such as SNOMED CT, which a run reads when installed).

    A package gives ``<package>#<installed version>`` (``missing`` when absent); a rolling source gives
    ``<edition>:<sha256>``; any other gives its installed content directory name, or ``missing``.
    """
    from clinosim.codes import fetched, terminology_cache
    from clinosim.codes import sources as source_manifest

    cc = country.strip().lower()

    identity: dict[str, str] = {}
    for source in source_manifest.load_sources().sources:
        if source.distribution != "fetch-required" or not (
            cc in source.required_for or "*" in source.required_for or not source.required_for
        ):
            continue
        if source.packages:
            for package in source.packages:
                where = terminology_cache.locate_package(package)
                identity[f"{source.id}/{package.id}"] = (
                    "missing" if where is None else f"{package.id}#{where.version or 'unversioned'}"
                )
            continue
        record = fetched.rolling_record(source) if source.rolling is not None else None
        if record is not None:
            identity[source.id] = f"{record['edition']}:{record['sha256']}"
            continue
        try:
            identity[source.id] = fetched.content_dir(source.id).name
        except fetched.FetchedContentMissingError:
            identity[source.id] = "missing"
    return identity


def source_commit() -> str | None:
    """``git rev-parse HEAD`` of the checkout the package runs from; ``None`` when it is not a checkout or git fails."""
    root = Path(clinosim.__file__).resolve().parent.parent
    if not (root / ".git").exists():
        return None
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=10, check=True
        )
    except Exception:
        return None
    return done.stdout.strip() or None


_BUILD_HINT = "a state can be resumed only by the clinosim version and commit that saved it"


def check_build(checkpoint: Checkpoint) -> None:
    """Refuse a checkpoint written by another version, or another commit when both are known (imports nothing)."""
    if checkpoint.clinosim_version != clinosim.__version__:
        raise StateError(
            f"clinosim_version: saved {checkpoint.clinosim_version!r}, current {clinosim.__version__!r}; {_BUILD_HINT}"
        )
    current = source_commit()
    if checkpoint.commit is not None and current is not None and checkpoint.commit != current:
        raise StateError(f"commit: saved {checkpoint.commit}, current {current}; {_BUILD_HINT}")


def check_classes(checkpoint: Checkpoint) -> None:
    """Refuse a checkpoint whose saved class layout differs from the current one.

    This imports the classes the checkpoint names, so call it only after :func:`verify_files` has passed.
    """
    now = class_fingerprint(checkpoint.classes)
    if now != checkpoint.class_fingerprint:
        raise StateError(f"class_fingerprint: saved {checkpoint.class_fingerprint}, current {now}")


def file_sha256(path: Path) -> str:
    """SHA-256 hex of a file, read in 1 MiB blocks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def check_row(row: str, data: bytes, saved: str) -> None:
    """Refuse a row of the state whose bytes do not hash to ``saved``; ``row`` names it."""
    current = hashlib.sha256(data).hexdigest()
    if current != saved:
        raise StateError(f"file {STATE_FILE}, {row}: saved hash {saved}, current {current}")


def records_digest(records: Iterable[tuple[int, str]]) -> str:
    """The digest of one person's records: ``(number, SHA-256)`` of each, by number."""
    return hashlib.sha256("".join(f"{seq}:{sha}\n" for seq, sha in records).encode("ascii")).hexdigest()


def connect_store(path: Path) -> sqlite3.Connection:
    """Open the state file for reading only."""
    if not path.is_file():
        raise StateError(f"file {path.name}: saved, now missing")
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def store_digest(db: sqlite3.Connection) -> str:
    """SHA-256 over the hashes of the core, the persons (with those of their records) and the queued days.

    The records are covered through their person, so this does not grow with the history.
    """
    digest = hashlib.sha256()
    try:
        for query in (
            "SELECT 'core', sha256 FROM core",
            "SELECT 'person', person_id, sha256, records_sha256 FROM persons ORDER BY seq",
            "SELECT 'queue', day, sha256 FROM queue ORDER BY seq",
        ):
            for row in db.execute(query):
                digest.update(json.dumps(row, ensure_ascii=False).encode("utf-8"))
                digest.update(b"\n")
    except sqlite3.Error as exc:
        raise StateError(f"file {STATE_FILE}: cannot read the saved state ({exc})") from exc
    return digest.hexdigest()


def verify_store(path: Path, saved: str, *, rows: bool = True) -> None:
    """Check the state file against ``saved`` (:func:`store_digest`) and every row against its own hash.

    Nothing is unpickled. Without ``rows`` only the hashes are read; whoever reads a row checks it then
    (:func:`check_row`).
    """
    with contextlib.closing(connect_store(path)) as db:
        current = store_digest(db)
        if current != saved:
            raise StateError(f"file {path.name}: saved digest {saved}, current {current}")
        if not rows:
            return
        try:
            for data, sha in db.execute("SELECT data, sha256 FROM core"):
                check_row("the core", data, sha)
            for number, day, data, sha in db.execute("SELECT seq, day, data, sha256 FROM queue"):
                check_row(f"queue row {number} ({day})", data, sha)
            records: dict[str, list[tuple[int, str]]] = {}
            for number, pid, data, sha in db.execute("SELECT seq, person_id, data, sha256 FROM records ORDER BY seq"):
                check_row(f"record {number} of patient {pid}", data, sha)
                records.setdefault(pid, []).append((number, sha))
            for pid, data, sha, of_records in db.execute("SELECT person_id, data, sha256, records_sha256 FROM persons"):
                check_row(f"person {pid}", data, sha)
                if records_digest(records.pop(pid, [])) != of_records:
                    raise StateError(f"file {path.name}: the records of patient {pid} are not the ones saved")
        except sqlite3.Error as exc:
            raise StateError(f"file {path.name}: cannot read the saved state ({exc})") from exc
        if records:
            raise StateError(f"file {path.name}: it holds records of {min(records)}, who is not in the population")


def verify_files(checkpoint: Checkpoint, directory: Path, *, rows: bool = True) -> None:
    """Check every listed file and every row of the state file has its recorded hash; raises :class:`StateError`.

    Without ``rows`` the rows are not read, only their hashes are checked.
    """
    for name, saved in sorted(checkpoint.files.items()):
        path = directory / name
        if not path.is_file():
            raise StateError(f"file {name}: saved with hash {saved}, now missing")
        current = file_sha256(path)
        if current != saved:
            raise StateError(f"file {name}: saved hash {saved}, current {current}")
    if checkpoint.store_digest:
        verify_store(directory / STATE_FILE, checkpoint.store_digest, rows=rows)
