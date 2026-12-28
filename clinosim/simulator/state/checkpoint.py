"""The checkpoint of a saved engine state: what the state is, and the checks that refuse one from another build.

``checkpoint.json`` sits beside the state files. It records the clinosim version and commit, the configuration, the
end date, a SHA-256 per state file, a digest of the
per-patient unit index and a fingerprint of the classes the state holds, so a later load can refuse a state written by
a different version, commit or class layout instead of misreading it.
"""

from __future__ import annotations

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
UNIT_STORE_FILE = "patients.sqlite"
# 2: stable names for the objects units share with the core, records by key in the queue, a hash per unit (#5172).
# 3: the unit store holds the length of each list and the persons a unit refers to, so units load on demand (#5201).
# 4: the ledger keeps the digests and the extract of each record, so finished visits stay closed (#5273).
CHECKPOINT_SCHEMA = 5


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
    files: dict[str, str]  # SHA-256 per file; the unit store is covered by ``units_digest``
    units_digest: str  # digest of the unit index of the patient store (:func:`unit_index_digest`)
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


def unit_index_digest(rows: Iterable[tuple[str, str, str]]) -> str:
    """SHA-256 of the unit index: ``(patient id, data hash, layout)`` of every unit, sorted by patient."""
    digest = hashlib.sha256()
    for row in sorted(rows):
        digest.update(json.dumps(row, ensure_ascii=False).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def check_unit_data(patient_id: str, data: bytes, saved: str) -> None:
    """Refuse the stored unit of ``patient_id`` whose bytes do not hash to ``saved``."""
    current = hashlib.sha256(data).hexdigest()
    if current != saved:
        raise StateError(f"file {UNIT_STORE_FILE}, unit of patient {patient_id}: saved hash {saved}, current {current}")


def verify_unit_store(path: Path, digest: str, *, data: bool = True) -> None:
    """Check every unit of the patient store against its own hash, then the unit index against ``digest``.

    A damaged unit is refused naming its patient; an added, removed or re-hashed unit fails the index digest.
    Nothing is unpickled. Without ``data`` only the index is checked and no unit is read; whoever reads a unit checks it
    then (:func:`check_unit_data`).
    """
    if not path.is_file():
        raise StateError(f"file {path.name}: saved, now missing")
    index = []
    try:
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            column = "data" if data else "NULL"
            for pid, blob, saved, layout in db.execute(
                f"SELECT patient_id, {column}, sha256, layout FROM units ORDER BY patient_id"
            ):
                if data:
                    check_unit_data(pid, blob, saved)
                index.append((pid, saved, layout))
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise StateError(f"file {path.name}: cannot read the unit store ({exc})") from exc
    current = unit_index_digest(index)
    if current != digest:
        raise StateError(f"file {path.name}: saved unit index {digest}, current {current}")


def verify_files(checkpoint: Checkpoint, directory: Path, *, units: bool = True) -> None:
    """Check every listed file and every stored unit has its recorded hash; raises :class:`StateError`.

    Without ``units`` the units are not read, only their index is checked.
    """
    for name, saved in sorted(checkpoint.files.items()):
        path = directory / name
        if not path.is_file():
            raise StateError(f"file {name}: saved with hash {saved}, now missing")
        current = file_sha256(path)
        if current != saved:
            raise StateError(f"file {name}: saved hash {saved}, current {current}")
    if checkpoint.units_digest:
        verify_unit_store(directory / UNIT_STORE_FILE, checkpoint.units_digest, data=units)
