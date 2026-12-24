"""The engine state as files: a core, one unit per patient, and the event queue.

The state the forward loop leaves at the end date is written as three files so that a later step can load
only what it needs and so that no single pickle holds the whole run:

* ``core.pkl.gz``: the population, hospital state, dispatch state, ED sampler state, known persons and counters.
* ``patients.sqlite``: table ``units`` with one gzip-pickled unit per patient (records, profiles, day spans and
  the newborn tracker entry of that patient).
* ``queue.pkl.gz``: the pending event heap, with records and profiles written as positions.

References that cross a file are written as persistent ids. ``("person", id)``, ``("ledger", id)`` and, in units
only, ``("obj", id, n)`` (the n-th mutable object inside that person) point into the population held by the core.
``("record", n)``, ``("profile", n)`` and ``("record_patient", n)`` (the patient of the n-th record) appear only
in the queue.
A unit that reaches a record or profile of another patient, or the core reaching any record or profile, is refused.
"""

from __future__ import annotations

import dataclasses
import gzip
import io
import pickle
import sqlite3
import types
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from clinosim.modules.newborn import perinatal_baseline_snapshot
from clinosim.simulator._dispatch import _DispatchState
from clinosim.simulator.phases._forward_loop import ForwardContext
from clinosim.simulator.state.checkpoint import StateError, file_sha256
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

CORE_FILE = "core.pkl.gz"
QUEUE_FILE = "queue.pkl.gz"
PATIENT_STORE = "patients.sqlite"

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


@dataclass
class SaveResult:
    """What ``save_state`` wrote: the SHA-256 of each file and the sorted ``module:qualname`` of the classes pickled."""

    files: dict[str, str]
    classes: list[str]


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
    """A pickler whose ``persistent_id`` swaps known shared objects for references and guards ownership."""

    def __init__(
        self,
        file: io.BufferedIOBase,
        refs: dict[int, tuple],
        classes: set[str],
        *,
        owner: str | None,
        forbid_patients: bool,
    ) -> None:
        """``refs`` maps ``id(obj)`` to its persistent id; ``owner`` is the unit's patient id, if a unit."""
        super().__init__(file, protocol=_PROTOCOL)
        self._refs = refs
        self._classes = classes
        self._owner = owner
        self._forbid = forbid_patients
        self._types: dict[type, int] = {}

    def persistent_id(self, obj: Any) -> tuple | None:
        """Return the reference for a shared object, collect its class, refuse records or profiles out of place."""
        t = type(obj)
        kind = self._types.get(t)
        if kind is None:
            kind = _kind_of(t)
            self._types[t] = kind
            if _is_model(t):
                self._classes.add(f"{t.__module__}:{t.__qualname__}")
        ref = self._refs.get(id(obj))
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
    classes: set[str],
    *,
    owner: str | None,
    forbid: bool,
) -> None:
    """Pickle ``obj`` with the persistent-id hook straight into the gzip file ``path`` (streamed)."""
    with path.open("wb") as raw, _gzip_writer(raw) as stream:
        _Pickler(stream, refs, classes, owner=owner, forbid_patients=forbid).dump(obj)


def _dumps(
    obj: Any,
    refs: dict[int, tuple],
    classes: set[str],
    *,
    owner: str | None,
    forbid: bool,
) -> bytes:
    """Pickle one small ``obj`` (a patient unit) and return the gzip bytes (deterministic: mtime 0)."""
    buf = io.BytesIO()
    with _gzip_writer(buf) as stream:
        _Pickler(stream, refs, classes, owner=owner, forbid_patients=forbid).dump(obj)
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


def _person_refs(population: Any) -> dict[int, tuple]:
    """Persistent ids of every population person and its visit ledger (the ledger is shared with each profile)."""
    refs: dict[int, tuple] = {}
    for pid, person in population.persons.items():
        refs[id(person)] = ("person", pid)
        refs[id(person.visit_ledger)] = ("ledger", pid)
    return refs


def _owned_objects(person: Any) -> list[Any]:
    """Every mutable object inside ``person`` in a fixed depth-first order, each once.

    A profile is built from its person and keeps some of the person's own objects (the identity timeline, the
    allergies, the home medications of the ledger, ...). Saving and loading walk the same person in the same
    order, so an object's index names it: the order must be identical at save and at load (the loader walks the
    person it loaded from the same core, and ``n`` is the position in this list). Sets are not entered (their
    order is not stable); immutable values and empty tuples are not listed.
    """
    found: list[Any] = []
    seen = {id(person)}
    stack: list[Any] = list(reversed(list(vars(person).values())))
    while stack:
        obj = stack.pop()
        if isinstance(obj, _VALUE_TYPES) or isinstance(obj, (type, types.FunctionType, types.ModuleType)):
            continue
        if id(obj) in seen:
            continue
        if isinstance(obj, (tuple, frozenset)) and not obj:
            continue
        seen.add(id(obj))
        found.append(obj)
        if isinstance(obj, dict):
            children = list(obj.values())
        elif isinstance(obj, (list, tuple)):
            children = list(obj)
        elif _is_model(type(obj)) and hasattr(obj, "__dict__"):
            children = list(vars(obj).values())
        else:
            continue
        stack.extend(reversed(children))
    return found


def _core_refs(population: Any) -> dict[int, tuple]:
    """Persistent ids of everything in the core a unit or the queue may reference: persons, ledgers, inner objects.

    The core is always loaded first, so any patient's unit may point into any person (a newborn's profile can
    share the mother's allergies). Built once per save over every person and dropped after the dumps.
    """
    refs: dict[int, tuple] = {}
    for pid, person in population.persons.items():
        for i, obj in enumerate(_owned_objects(person)):
            refs[id(obj)] = ("obj", pid, i)
    refs.update(_person_refs(population))
    return refs


def _resolver(population: Any, *, records: list | None = None, profiles: list | None = None) -> Any:
    """A ``persistent_load`` function for persons and ledgers, plus records and profiles when given."""
    persons = population.persons
    owned: dict[str, list[Any]] = {}

    def resolve(pid: Any) -> Any:
        """Return the object a persistent id stands for."""
        kind, key, *rest = pid
        if kind == "person":
            return persons[key]
        if kind == "ledger":
            return persons[key].visit_ledger
        if kind == "obj":
            if key not in owned:
                owned[key] = _owned_objects(persons[key])
            return owned[key][rest[0]]
        if kind == "record" and records is not None:
            return records[key]
        if kind == "record_patient" and records is not None:
            return records[key].patient
        if kind == "profile" and profiles is not None:
            return profiles[key]
        raise StateError(f"unknown persistent reference {pid!r}")

    return resolve


def _units(state: EngineState) -> dict[str, dict[str, list]]:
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


def save_state(state: EngineState, directory: Path) -> SaveResult:
    """Write the core, the per-patient units and the queue into ``directory`` (new or empty)."""
    if directory.exists() and any(directory.iterdir()):
        raise StateError(f"{directory}: the state directory must not exist or be empty")
    directory.mkdir(parents=True, exist_ok=True)
    classes: set[str] = set()
    refs = _core_refs(state.population)

    core = {
        "population": state.population,
        "hospital_state": state.hospital_state,
        "dispatch_state": state.dispatch_state,
        "ed_sampler_state": state.ed_sampler_state,
        "known_persons": state.known_persons,
        "n_life_events": state.n_life_events,
        "n_hospital_events": state.n_hospital_events,
    }
    _dump_file(core, directory / CORE_FILE, {}, classes, owner=None, forbid=True)
    del core

    db = sqlite3.connect(directory / PATIENT_STORE)
    try:
        db.execute("PRAGMA journal_mode=OFF")
        db.execute("CREATE TABLE units (patient_id TEXT PRIMARY KEY, data BLOB NOT NULL)")
        units = _units(state)
        for pid in list(units):
            data = _dumps(units.pop(pid), refs, classes, owner=pid, forbid=False)
            db.execute("INSERT INTO units (patient_id, data) VALUES (?, ?)", (pid, data))
        db.commit()
    finally:
        db.close()
    del units

    # The units are written: the same map takes the record and profile entries for the queue (no copy of the map).
    for i, record in enumerate(state.patient_records):
        refs[id(record)] = ("record", i)
    for i, profile in enumerate(state.patient_cache.values()):
        refs.setdefault(id(profile), ("profile", i))
    # A newborn's profile exists only as its record's patient: point to it through the record.
    for i, record in enumerate(state.patient_records):
        refs.setdefault(id(record.patient), ("record_patient", i))
    queue = {"heap": state.queue_heap, "next_seq": state.queue_next_seq}
    # A record or profile the queue holds that is not in the lists would be copied: refuse it (forbid=True).
    _dump_file(queue, directory / QUEUE_FILE, refs, classes, owner=None, forbid=True)
    del refs, queue

    files = {name: file_sha256(directory / name) for name in (CORE_FILE, PATIENT_STORE, QUEUE_FILE)}
    return SaveResult(files=files, classes=sorted(classes))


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
    resolve = _resolver(population)

    records: list[tuple] = []
    profiles: list[tuple] = []
    spans: list[tuple] = []
    perinatal: list[tuple] = []
    db = sqlite3.connect(directory / PATIENT_STORE)
    try:
        for pid, data in db.execute("SELECT patient_id, data FROM units ORDER BY patient_id"):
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

    queue = _load_file(
        directory / QUEUE_FILE,
        _resolver(population, records=record_list, profiles=[p for _, _, p in profile_rows]),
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
        patient_cache={key: profile for _, key, profile in profile_rows},
        visit_day_spans={key: value for _, key, value in span_rows},
        perinatal_emitted={pid: codes for _, pid, codes in perinatal_rows},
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
]
