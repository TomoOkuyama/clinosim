"""The engine state as files: a core, one unit per patient, and the event queue.

The state the forward loop leaves at the end date is written as three files so that a later step can load
only what it needs and so that no single pickle holds the whole run:

* ``core.pkl.gz``: the population, hospital state, dispatch state, ED sampler state, known persons, counters and
  the table of named shared objects.
* ``patients.sqlite``: table ``units`` with one gzip-pickled unit per patient (records, profiles, day spans and
  the newborn tracker entry of that patient), each with its SHA-256 and a digest of its layout; table ``classes``
  lists the classes the units hold.
* ``queue.pkl.gz``: the pending event heap, with records written as record keys.

References that cross a file are written as persistent ids:

* ``("person", id)``: a person of the population (in units and the queue).
* ``("shared", person id, field, n)``: a mutable object that lives in the core and that a unit or the queue also
  holds: the visit ledger, the longitudinal history, the identity timeline, the chronic onsets, the allergies, the
  home, held and ledger medications, the state periods, and anything else inside a person. The name is given when the
  object is first referenced and kept in the core's table with the object itself, so it does not depend on the
  object's position in a list, and it stays valid when the person drops the object. ``n`` only tells apart the names
  of one person field.
* ``("record", pid, encounter id, n)``, ``("record_patient", pid, encounter id, n)`` and
  ``("profile", (pid, year))``: in the queue only (``n`` counts a patient's records with that first encounter).

A unit that reaches a record or profile of another patient, or the core reaching any record or profile, is refused.
So is any other mutable object that two of the files reach: it has no stable name and would be copied silently.

:func:`save_state` writes everything. :func:`save_state_partial` rewrites only the units it is given, in a new
directory, so the state it starts from stays as it was until the caller replaces it.
"""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import io
import json
import pickle
import shutil
import sqlite3
import types
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any

from clinosim.modules.newborn import perinatal_baseline_snapshot
from clinosim.simulator._dispatch import _DispatchState
from clinosim.simulator.phases._forward_loop import ForwardContext
from clinosim.simulator.state.checkpoint import (
    UNIT_STORE_FILE,
    StateError,
    check_unit_data,
    file_sha256,
    unit_index_digest,
)
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

CORE_FILE = "core.pkl.gz"
QUEUE_FILE = "queue.pkl.gz"
PATIENT_STORE = UNIT_STORE_FILE

_PROTOCOL = 5
_GZIP_LEVEL = 6
_RECORD, _PROFILE = 1, 2


@dataclass
class EngineState:
    """Everything the forward loop leaves at its end date that a later step needs to resume."""

    population: Any
    hospital_state: Any
    dispatch_state: _DispatchState
    queue_heap: list[tuple]
    queue_next_seq: int
    ed_sampler_state: dict[str, Any]
    known_persons: set[str]
    n_life_events: int
    n_hospital_events: int
    patient_records: list[CIFPatientRecord]
    patient_cache: dict[tuple[str, int | None], PatientProfile]
    visit_day_spans: dict[tuple[str, date], list]
    perinatal_emitted: dict[str, set[str]]
    # Name -> object, for the objects of the core that units or the queue hold, as stored in the core.
    shared: dict[tuple, Any] = field(default_factory=dict)
    # The unit index digest of the saved directory these objects were loaded from or saved to.
    source: str | None = None


@dataclass
class SaveResult:
    """What a save wrote: the SHA-256 of the core and queue files, the unit index digest and the classes pickled."""

    files: dict[str, str]
    units_digest: str
    classes: list[str]  # sorted "module:qualname"


def capture_state(ctx: ForwardContext) -> EngineState:
    """Reference the context's state objects (no copies) with the queue, ED sampler and tracker snapshots."""
    if ctx.queue is None or ctx.ed_sampler is None:
        raise StateError("the forward context has no event queue or ED sampler: run the forward loop first")
    heap, next_seq = ctx.queue.snapshot()
    return EngineState(
        population=ctx.population,
        hospital_state=ctx.hospital_state,
        dispatch_state=ctx.dispatch_state,
        queue_heap=heap,
        queue_next_seq=next_seq,
        ed_sampler_state=ctx.ed_sampler.state(),
        known_persons=ctx.known_persons,
        n_life_events=ctx.n_life_events,
        n_hospital_events=ctx.n_hospital_events,
        patient_records=ctx.patient_records,
        patient_cache=ctx.patient_cache,
        visit_day_spans=ctx.visit_day_spans,
        perinatal_emitted=perinatal_baseline_snapshot(),
    )


def _kind_of(t: type) -> int:
    """1 for a patient record class, 2 for a patient profile class, 0 for anything else."""
    if issubclass(t, CIFPatientRecord):
        return _RECORD
    if issubclass(t, PatientProfile):
        return _PROFILE
    return 0


def _is_model(t: type) -> bool:
    """Whether ``t`` is a dataclass or a pydantic model class."""
    if dataclasses.is_dataclass(t):
        return True
    return hasattr(t, "model_fields") and hasattr(t, "model_dump")


def _owner(obj: Any, kind: int) -> str:
    """The patient id a record or profile belongs to."""
    return str(obj.patient.patient_id if kind == _RECORD else obj.patient_id)


class _Pickler(pickle.Pickler):
    """A pickler whose ``persistent_id`` swaps shared objects for references and guards ownership."""

    def __init__(
        self,
        file: io.BufferedIOBase,
        refs: dict[int, tuple],
        names: _Names | None,
        classes: set[str],
        *,
        owner: str | None,
        forbid_patients: bool,
    ) -> None:
        """``refs`` maps ``id(obj)`` to a record or profile reference; ``names`` names core objects (``None`` in
        the core itself); ``owner`` is the unit's patient id, if a unit.
        """
        super().__init__(file, protocol=_PROTOCOL)
        self._refs = refs
        self._names = names
        self._known = names.known if names is not None else {}
        self._found = names.found if names is not None else {}
        self._classes = classes
        self._owner = owner
        self._forbid = forbid_patients
        self._types: dict[type, int] = {}

    def persistent_id(self, obj: Any) -> tuple | None:
        """Return the reference for a shared object, collect its class, refuse records or profiles out of place."""
        t = type(obj)
        if t is str or t is int or t is float or t is bool:  # most of what is pickled; never shared by reference
            return None
        kind = self._types.get(t)
        if kind is None:
            kind = _kind_of(t)
            self._types[t] = kind
            if _is_model(t):
                self._classes.add(f"{t.__module__}:{t.__qualname__}")
        key = id(obj)
        ref = self._refs.get(key)
        if ref is None:
            ref = self._known.get(key)
            if ref is None and key in self._found:
                ref = self._names.use(obj)  # type: ignore[union-attr]
        if ref is not None:
            return ref
        if kind:
            who = _owner(obj, kind)
            if self._forbid:
                raise StateError(f"the core or the queue reaches a {t.__name__} of patient {who} that is not saved")
            if self._owner is not None and who != self._owner:
                raise StateError(
                    f"the unit of patient {self._owner} reaches a {t.__name__} of patient {who}; "
                    "units must not reference each other"
                )
        return None


# Immutable values: writing one twice loses nothing. Tuples and frozensets are containers whose contents the pickler
# visits on its own, so the mutable objects inside them are still checked.
_IMMUTABLE = (
    str,
    bytes,
    int,
    float,
    complex,
    bool,
    type(None),
    date,
    timedelta,
    tzinfo,
    Decimal,
    Enum,
    tuple,
    frozenset,
    type,
    types.FunctionType,
    types.BuiltinFunctionType,
    types.ModuleType,
)


class _Guard:
    """Refuses a mutable object that two files reach without a reference: loading would give two copies of it."""

    def __init__(self) -> None:
        """Empty: no file written yet."""
        self._writer: dict[int, str] = {}
        self._alive: list[Any] = []  # keeps temporary objects the pickler made, so that no id is reused
        self._immutable: dict[type, bool] = {}

    def add(self, writer: str, pickler: pickle.Pickler) -> None:
        """Record what ``pickler`` wrote into its own file (its memo), refusing what another file already has."""
        immutable = self._immutable
        wrote: dict[int, Any] = {}
        for key, (_, obj) in pickler.memo.copy().items():
            t = type(obj)
            skip = immutable.get(t)
            if skip is None:
                skip = immutable[t] = issubclass(t, _IMMUTABLE)
            if not skip:
                wrote[key] = obj
        both = wrote.keys() & self._writer.keys()
        if both:
            key = min(both)
            raise StateError(
                f"a {type(wrote[key]).__name__} is shared by {self._writer[key]} and {writer} and has no stable name, "
                "so loading would copy it; keep it inside a person of the population, or give it a name in the state "
                "store"
            )
        self._writer.update(dict.fromkeys(wrote, writer))
        self._alive.extend(wrote.values())


class _Unpickler(pickle.Unpickler):
    """An unpickler that resolves persistent ids through a lookup function."""

    def __init__(self, file: io.BufferedIOBase, resolve: Any) -> None:
        """``resolve(pid)`` returns the object a persistent id stands for."""
        super().__init__(file)
        self._resolve = resolve

    def persistent_load(self, pid: Any) -> Any:
        """Return the object for ``pid``."""
        return self._resolve(pid)


def _gzip_writer(target: Any) -> gzip.GzipFile:
    """A gzip stream onto ``target`` (deterministic: fixed level, mtime 0, no file name in the header)."""
    return gzip.GzipFile(filename="", mode="wb", compresslevel=_GZIP_LEVEL, fileobj=target, mtime=0)


def _dump_file(
    obj: Any,
    path: Path,
    refs: dict[int, tuple],
    names: _Names | None,
    classes: set[str],
    guard: _Guard,
    *,
    writer: str,
) -> None:
    """Pickle ``obj`` (the core or the queue) straight into the gzip file ``path`` (streamed)."""
    with path.open("wb") as raw, _gzip_writer(raw) as stream:
        pickler = _Pickler(stream, refs, names, classes, owner=None, forbid_patients=True)
        pickler.dump(obj)
        guard.add(writer, pickler)


def _dumps(obj: Any, names: _Names, classes: set[str], guard: _Guard, *, owner: str) -> bytes:
    """Pickle one patient unit and return the gzip bytes (deterministic: mtime 0)."""
    buf = io.BytesIO()
    with _gzip_writer(buf) as stream:
        pickler = _Pickler(stream, {}, names, classes, owner=owner, forbid_patients=False)
        pickler.dump(obj)
        guard.add(f"the unit of patient {owner}", pickler)
    return buf.getvalue()


def _loads(data: bytes, resolve: Any) -> Any:
    """Unpickle the gzip bytes of one patient unit, resolving persistent ids with ``resolve``."""
    with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
        return _Unpickler(stream, resolve).load()


def _load_file(path: Path, resolve: Any) -> Any:
    """Unpickle the gzip file ``path`` as a stream, resolving persistent ids with ``resolve``."""
    try:
        with gzip.open(path, "rb") as stream:
            return _Unpickler(stream, resolve).load()
    except (OSError, EOFError) as exc:
        raise StateError(f"{path}: cannot read ({exc})") from exc


_VALUE_TYPES = (str, int, float, bool, bytes, date, datetime, Enum, type(None))


def _inner_objects(roots: Iterable[Any], seen: set[int]) -> Iterator[Any]:
    """Every mutable object reachable from ``roots``, depth first, each once.

    Sets are not entered (their order is not stable); immutable values and empty tuples are not listed.
    """
    stack: list[Any] = list(roots)[::-1]
    while stack:
        obj = stack.pop()
        if isinstance(obj, _VALUE_TYPES) or isinstance(obj, (type, types.FunctionType, types.ModuleType)):
            continue
        if id(obj) in seen:
            continue
        if isinstance(obj, (tuple, frozenset)) and not obj:
            continue
        seen.add(id(obj))
        yield obj
        if isinstance(obj, dict):
            children = list(obj.values())
        elif isinstance(obj, (list, tuple)):
            children = list(obj)
        elif _is_model(type(obj)) and hasattr(obj, "__dict__"):
            children = list(vars(obj).values())
        else:
            continue
        stack.extend(reversed(children))


class _Names:
    """The references for the persons and for the objects in the core that units and the queue hold.

    Any object inside a person, or inside an object already named, can be referenced. A named object keeps its name;
    a new one is named after the person and person field it was found under. ``table`` holds what goes to the core.
    """

    def __init__(self, population: Any, shared: dict[tuple, Any], *, keep_all: bool) -> None:
        """``shared`` is the table the state was loaded with; with ``keep_all`` every entry of it is written again."""
        self.table: dict[tuple, Any] = dict(shared) if keep_all else {}
        # id -> reference, for what needs nothing more: the persons, and the named objects already used.
        self.known: dict[int, tuple] = {id(person): ("person", pid) for pid, person in population.persons.items()}
        # id -> its name, or (person id, field) of an object not named yet.
        self.found: dict[int, tuple] = {}
        self._next: dict[tuple[str, str], int] = {}
        for pid, person in population.persons.items():
            seen = {id(person)}
            for attr, value in vars(person).items():
                where = (pid, attr)
                for obj in _inner_objects([value], seen):
                    self.found[id(obj)] = where
        # An object a person has dropped is reachable only through the table; so is everything inside it.
        seen = set(self.found) | set(self.known)
        for name, obj in shared.items():
            key = (name[1], name[2])
            self._next[key] = max(self._next.get(key, 0), name[3] + 1)
            seen.discard(id(obj))
            for inner in _inner_objects([obj], seen):
                self.found.setdefault(id(inner), key)
        for name, obj in shared.items():
            self.found[id(obj)] = name

    def use(self, obj: Any) -> tuple:
        """The name of ``obj`` (which is in ``found``), given now if it has none; puts it in the table."""
        key = id(obj)
        name = self.found[key]
        if len(name) == 2:
            n = self._next.get(name, 0)
            self._next[name] = n + 1
            name = ("shared", *name, n)
        self.table[name] = obj
        self.known[key] = name
        return name


def _record_keys(records: list[CIFPatientRecord]) -> list[tuple[str, str, int]]:
    """A key per record, in list order: patient, first encounter id and a count of that patient's records with it.

    Records are only ever appended, so a record keeps its key.
    """
    counts: dict[tuple[str, str], int] = {}
    keys = []
    for record in records:
        pid = str(record.patient.patient_id)
        encounter = str(record.encounters[0].encounter_id) if record.encounters else ""
        n = counts.get((pid, encounter), 0)
        counts[(pid, encounter)] = n + 1
        keys.append((pid, encounter, n))
    return keys


def _resolver(population: Any, shared: dict[tuple, Any], **queue_objects: dict) -> Any:
    """A ``persistent_load`` function for persons and named objects, plus records and profiles when given."""
    persons = population.persons
    records = queue_objects.get("records", {})
    profiles = queue_objects.get("profiles", {})

    def resolve(pid: Any) -> Any:
        """Return the object a persistent id stands for; an unknown reference is an error."""
        kind, *rest = pid
        try:
            if kind == "person":
                return persons[rest[0]]
            if kind == "shared":
                return shared[pid]
            if kind == "record":
                return records[tuple(rest)]
            if kind == "record_patient":
                return records[tuple(rest)].patient
            if kind == "profile":
                return profiles[rest[0]]
        except KeyError:
            raise StateError(f"the saved state holds no object for the reference {pid!r}") from None
        raise StateError(f"unknown persistent reference {pid!r}")

    return resolve


def _units(state: EngineState) -> dict[str, dict[str, Any]]:
    """Group records, profiles, day spans and tracker entries by patient id (sorted by id)."""
    units: dict[str, dict[str, Any]] = {}

    def unit(pid: str) -> dict[str, Any]:
        """The unit of ``pid``, created on first use."""
        return units.setdefault(pid, {"records": [], "profiles": [], "day_spans": [], "perinatal": None})

    for i, record in enumerate(state.patient_records):
        unit(record.patient.patient_id)["records"].append((i, record))
    for i, (key, profile) in enumerate(state.patient_cache.items()):
        unit(key[0])["profiles"].append((i, key, profile))
    for i, (span_key, spans) in enumerate(state.visit_day_spans.items()):
        unit(span_key[0])["day_spans"].append((i, span_key, spans))
    for i, (pid, codes) in enumerate(state.perinatal_emitted.items()):
        unit(pid)["perinatal"] = (i, codes)
    return dict(sorted(units.items()))


def _layout(unit: dict[str, Any], keys: list[tuple[str, str, int]]) -> str:
    """A digest of which entries a unit holds and where they sit in the run's lists (not of their content)."""
    perinatal = unit["perinatal"]
    what = [
        [(i, keys[i]) for i, _ in unit["records"]],
        [(i, key) for i, key, _ in unit["profiles"]],
        [(i, key, len(spans)) for i, key, spans in unit["day_spans"]],
        None if perinatal is None else (perinatal[0], sorted(perinatal[1])),
    ]
    return hashlib.sha256(json.dumps(what, default=str).encode("utf-8")).hexdigest()


def _write_units(
    db: sqlite3.Connection,
    units: dict[str, dict[str, Any]],
    patient_ids: Iterable[str],
    keys: list[tuple[str, str, int]],
    names: _Names,
    guard: _Guard,
) -> None:
    """Insert or replace the units of ``patient_ids``, in that order, and add their classes to the store's list."""
    classes: set[str] = set()
    for pid in patient_ids:
        unit = units[pid]
        data = _dumps(unit, names, classes, guard, owner=pid)
        db.execute(
            "INSERT OR REPLACE INTO units (patient_id, data, sha256, layout) VALUES (?, ?, ?, ?)",
            (pid, data, hashlib.sha256(data).hexdigest(), _layout(unit, keys)),
        )
    db.executemany("INSERT OR IGNORE INTO classes VALUES (?)", [(name,) for name in sorted(classes)])


def _finish_save(
    state: EngineState,
    directory: Path,
    keys: list[tuple[str, str, int]],
    names: _Names,
    guard: _Guard,
    index: list[tuple[str, str, str]],
    unit_classes: Iterable[str],
) -> SaveResult:
    """Write the queue and the core (after the units, which name the core's objects) and report the save."""
    classes = set(unit_classes)
    refs: dict[int, tuple] = {}
    for record, key in zip(state.patient_records, keys, strict=True):
        refs[id(record)] = ("record", *key)
    for profile_key, profile in state.patient_cache.items():
        refs.setdefault(id(profile), ("profile", profile_key))
    # A newborn's profile exists only as its record's patient: point to it through the record.
    for record, key in zip(state.patient_records, keys, strict=True):
        refs.setdefault(id(record.patient), ("record_patient", *key))
    queue = {"heap": state.queue_heap, "next_seq": state.queue_next_seq}
    # A record or profile the queue holds that is not in the lists would be copied: the pickler refuses it.
    _dump_file(queue, directory / QUEUE_FILE, refs, names, classes, guard, writer="the queue")
    del refs

    core = {
        "population": state.population,
        "hospital_state": state.hospital_state,
        "dispatch_state": state.dispatch_state,
        "ed_sampler_state": state.ed_sampler_state,
        "known_persons": state.known_persons,
        "n_life_events": state.n_life_events,
        "n_hospital_events": state.n_hospital_events,
        "shared": sorted(names.table.items()),
    }
    state.shared = dict(core["shared"])
    _dump_file(core, directory / CORE_FILE, {}, None, classes, guard, writer="the core")

    state.source = unit_index_digest(index)
    files = {name: file_sha256(directory / name) for name in (CORE_FILE, QUEUE_FILE)}
    return SaveResult(files=files, units_digest=state.source, classes=sorted(classes))


def _check_empty(directory: Path) -> None:
    """Make ``directory``, refusing one that already holds something."""
    if directory.exists() and any(directory.iterdir()):
        raise StateError(f"{directory}: the state directory must not exist or be empty")
    directory.mkdir(parents=True, exist_ok=True)


def _read_index(db: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """``(patient id, data hash, layout)`` of every stored unit."""
    return list(db.execute("SELECT patient_id, sha256, layout FROM units ORDER BY patient_id"))


def _read_classes(db: sqlite3.Connection) -> list[str]:
    """The classes pickled into the units (after a partial save, of replaced units too)."""
    return [name for (name,) in db.execute("SELECT name FROM classes")]


def save_state(state: EngineState, directory: Path) -> SaveResult:
    """Write the core, every per-patient unit and the queue into ``directory`` (new or empty)."""
    _check_empty(directory)
    units = _units(state)
    keys = _record_keys(state.patient_records)
    names = _Names(state.population, state.shared, keep_all=False)
    guard = _Guard()
    db = sqlite3.connect(directory / PATIENT_STORE)
    try:
        db.execute("PRAGMA journal_mode=OFF")
        db.execute(
            "CREATE TABLE units (patient_id TEXT PRIMARY KEY, data BLOB NOT NULL, sha256 TEXT NOT NULL, "
            "layout TEXT NOT NULL)"
        )
        db.execute("CREATE TABLE classes (name TEXT PRIMARY KEY)")
        _write_units(db, units, units, keys, names, guard)
        db.commit()
        index, classes = _read_index(db), _read_classes(db)
    finally:
        db.close()
    return _finish_save(state, directory, keys, names, guard, index, classes)


def save_state_partial(state: EngineState, source: Path, directory: Path, patient_ids: Iterable[str]) -> SaveResult:
    """Write ``state`` into ``directory`` (new or empty), rewriting only the units of ``patient_ids``.

    ``state`` must have been loaded from (or saved to) ``source``. The other units are copied from ``source``
    unchanged, so every patient whose records, profiles, day spans or tracker entry changed must be listed. A unit
    that gained, lost or moved an entry without being listed is refused; a change inside an entry is not visible here.
    ``source`` is only read, and ``directory`` is a state only once this returns and its checkpoint is written, so a
    killed save leaves the previous state as it was. The core and the queue are always written whole.
    """
    _check_empty(directory)
    units = _units(state)
    keys = _record_keys(state.patient_records)
    listed = sorted(set(patient_ids))
    shutil.copyfile(source / PATIENT_STORE, directory / PATIENT_STORE)
    names = _Names(state.population, state.shared, keep_all=True)
    guard = _Guard()
    db = sqlite3.connect(directory / PATIENT_STORE)
    try:
        db.execute("PRAGMA journal_mode=OFF")
        saved = _read_index(db)
        if state.source is None or unit_index_digest(saved) != state.source:
            raise StateError(f"{source}: the state was not loaded from this directory, its other units cannot be kept")
        layouts = {row[0]: row[2] for row in saved}
        unknown = [pid for pid in listed if pid not in units and pid not in layouts]
        if unknown:
            raise StateError(f"unit of patient {unknown[0]}: listed to be saved, but there is no such patient")
        for pid in sorted((set(units) | set(layouts)) - set(listed)):
            if pid not in units or layouts.get(pid) != _layout(units[pid], keys):
                raise StateError(f"unit of patient {pid}: it changed but is not listed to be saved")
        # One transaction: the rows of the listed patients are replaced together.
        db.executemany("DELETE FROM units WHERE patient_id = ?", [(pid,) for pid in listed if pid not in units])
        _write_units(db, units, [pid for pid in listed if pid in units], keys, names, guard)
        db.commit()
        index, classes = _read_index(db), _read_classes(db)
    finally:
        db.close()
    return _finish_save(state, directory, keys, names, guard, index, classes)


def _by_position(items: list[tuple], what: str) -> list[tuple]:
    """Order ``(position, ...)`` entries by position and check the positions are 0..n-1."""
    items.sort(key=lambda item: item[0])
    for expected, item in enumerate(items):
        if item[0] != expected:
            raise StateError(f"the saved {what} positions are not contiguous (missing {expected})")
    return items


def load_state(directory: Path) -> EngineState:
    """Read the state back, rebuilding every list and dict in its saved order (the caller verified the files)."""
    core = _load_file(directory / CORE_FILE, _resolver_none)
    population = core["population"]
    shared = dict(core["shared"])
    resolve = _resolver(population, shared)

    records: list[tuple] = []
    profiles: list[tuple] = []
    spans: list[tuple] = []
    perinatal: list[tuple] = []
    index: list[tuple[str, str, str]] = []
    db = sqlite3.connect(directory / PATIENT_STORE)
    try:
        for pid, data, saved, layout in db.execute(
            "SELECT patient_id, data, sha256, layout FROM units ORDER BY patient_id"
        ):
            check_unit_data(pid, data, saved)
            index.append((pid, saved, layout))
            unit = _loads(data, resolve)
            records.extend(unit["records"])
            profiles.extend(unit["profiles"])
            spans.extend(unit["day_spans"])
            if unit["perinatal"] is not None:
                perinatal.append((unit["perinatal"][0], pid, unit["perinatal"][1]))
    finally:
        db.close()

    record_list = [r for _, r in _by_position(records, "record")]
    profile_rows = _by_position(profiles, "profile")
    span_rows = _by_position(spans, "visit day span")
    perinatal_rows = _by_position(perinatal, "newborn tracker")
    patient_cache = {key: profile for _, key, profile in profile_rows}

    queue = _load_file(
        directory / QUEUE_FILE,
        _resolver(
            population,
            shared,
            records=dict(zip(_record_keys(record_list), record_list, strict=True)),
            profiles=patient_cache,
        ),
    )
    heap = queue["heap"]
    next_seq = queue["next_seq"]
    if heap and next_seq <= max(entry[3] for entry in heap):
        raise StateError(
            f"the saved event queue is corrupt: next sequence number {next_seq} is not above "
            f"the largest in the heap ({max(entry[3] for entry in heap)})"
        )
    return EngineState(
        population=population,
        hospital_state=core["hospital_state"],
        dispatch_state=core["dispatch_state"],
        queue_heap=heap,
        queue_next_seq=next_seq,
        ed_sampler_state=core["ed_sampler_state"],
        known_persons=core["known_persons"],
        n_life_events=core["n_life_events"],
        n_hospital_events=core["n_hospital_events"],
        patient_records=record_list,
        patient_cache=patient_cache,
        visit_day_spans={key: value for _, key, value in span_rows},
        perinatal_emitted={pid: codes for _, pid, codes in perinatal_rows},
        shared=shared,
        source=unit_index_digest(index),
    )


def _resolver_none(pid: Any) -> Any:
    """The core holds no references; any persistent id in it is a corrupt file."""
    raise StateError(f"the core holds an unexpected reference {pid!r}")


__all__ = [
    "CORE_FILE",
    "PATIENT_STORE",
    "QUEUE_FILE",
    "EngineState",
    "SaveResult",
    "capture_state",
    "load_state",
    "save_state",
    "save_state_partial",
]
