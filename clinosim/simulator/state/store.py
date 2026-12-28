"""The saved engine state: one SQLite file whose rows are written, and read, one by one.

* ``persons`` holds a person in each row: the ``PersonRecord``, their yearly profiles, the times of their visits and
  their newborn screenings already given. What these share (the visit ledger, an onset table) is in one pickle and
  stays shared.
* ``records`` holds a patient record in each row, numbered by its place in the run's list, with the id of its person.
  A record holds the visit ledger of its person; it is left out and put back when the record is read.
* ``queue`` holds pending events by day. A resume reads the days up to its new end, and those days are then gone.
* ``core`` is one row: the hospital, the counters, the households.

So a resume reads the persons it works with and writes the rows that changed, whatever the size of the population and
the length of the history. Which rows changed is not reported by the simulation: a digest of each row taken when it is
read is compared with one taken after the forward loop.

An object that can change must be in one row only, or loading would make two of it; a save that finds one in two rows is
refused. Values (strings, dates, tuples, frozen dataclasses such as ``HomeMedication``) may be anywhere.

Each row has a SHA-256, a person also one over the rows of their records, and the checkpoint keeps the digest of them
all (:func:`clinosim.simulator.state.checkpoint.store_digest`), so a damaged, missing or foreign row is refused before
it is unpickled.
"""

from __future__ import annotations

import dataclasses
import hashlib
import pickle
import shutil
import sqlite3
import types
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta, tzinfo
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np

from clinosim.modules.newborn import mark_perinatal_baseline_emitted, perinatal_baseline_snapshot
from clinosim.simulator._dispatch import _DispatchState
from clinosim.simulator.phases._forward_loop import _KIND_ORDER, ForwardContext, QueuedEvent
from clinosim.simulator.state.checkpoint import (
    STATE_FILE,
    StateError,
    check_row,
    connect_store,
    records_digest,
    store_digest,
)
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile
from clinosim.types.population import PersonRecord

_PROTOCOL = 5
_ZLIB_LEVEL = 3

_TABLES = """
CREATE TABLE core (data BLOB NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE persons (seq INTEGER PRIMARY KEY, person_id TEXT NOT NULL UNIQUE, data BLOB NOT NULL,
                      sha256 TEXT NOT NULL, records_sha256 TEXT NOT NULL);
CREATE TABLE records (seq INTEGER PRIMARY KEY, person_id TEXT NOT NULL, data BLOB NOT NULL, sha256 TEXT NOT NULL);
CREATE INDEX records_of ON records (person_id);
CREATE TABLE queue (seq INTEGER PRIMARY KEY, day TEXT NOT NULL, data BLOB NOT NULL, sha256 TEXT NOT NULL);
CREATE INDEX queue_day ON queue (day);
CREATE TABLE classes (name TEXT PRIMARY KEY);
"""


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
    """What a save wrote: the digest of the store and the classes pickled into it."""

    digest: str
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


# --- pickling a row ---------------------------------------------------------------------------------------------------

# Immutable values: writing one twice loses nothing. The pickler visits what a tuple holds on its own, so a mutable
# object inside one is still checked.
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
    types.ModuleType,
    np.dtype,
    np.generic,
)


_MUTABLE, _VALUE, _CLASS, _FROZEN = range(4)


def _kind_of(obj: Any) -> int:
    """What ``obj`` is: something that can change, a built-in value, a class or a frozen dataclass."""
    t = type(obj)
    if issubclass(t, type):
        return _CLASS
    if dataclasses.is_dataclass(t) and t.__dataclass_params__.frozen:  # type: ignore[attr-defined]
        return _FROZEN
    if issubclass(t, _IMMUTABLE) or (callable(obj) and hasattr(obj, "__qualname__")):  # a function, pickled by name
        return _VALUE
    return _MUTABLE


def _is_model(t: type) -> bool:
    """Whether ``t`` is a dataclass or a pydantic model class of clinosim."""
    if t.__module__.partition(".")[0] != "clinosim":
        return False
    return dataclasses.is_dataclass(t) or (hasattr(t, "model_fields") and hasattr(t, "model_dump"))


_LAST_DAY = "9999-12-31"


class _Rows:
    """Pickles rows, collects the classes in them and refuses a mutable object that two rows hold."""

    def __init__(self) -> None:
        """No row written yet."""
        self.classes: set[str] = set()
        self._row_of: dict[int, str] = {}
        self._alive: list[Any] = []  # keeps temporary objects the pickler made, so that no id is reused
        self._kinds: dict[type, int] = {}

    def dump(self, row: str, obj: Any) -> tuple[bytes, str]:
        """The compressed pickle of ``obj`` and its SHA-256; ``row`` names the row in a refusal."""
        buffer = _Buffer()
        pickler = pickle.Pickler(buffer, protocol=_PROTOCOL)
        pickler.dump(obj)
        self._note(row, [held for _, held in pickler.memo.copy().values()])
        data = zlib.compress(b"".join(buffer.parts), _ZLIB_LEVEL)
        return data, hashlib.sha256(data).hexdigest()

    def _note(self, row: str, held: list[Any]) -> None:
        """Record what the pickler wrote into ``row``, refusing what another row already has."""
        kinds = self._kinds
        mutable: dict[int, Any] = {}
        inside_values: set[int] = set()  # the attribute dicts of frozen dataclasses
        for obj in held:
            t = type(obj)
            kind = kinds.get(t)
            if kind is None:
                kind = kinds[t] = _kind_of(obj)
            if kind == _MUTABLE:
                mutable[id(obj)] = obj
            elif kind == _FROZEN and hasattr(obj, "__dict__"):
                inside_values.add(id(vars(obj)))
            elif kind == _CLASS and _is_model(obj):
                self.classes.add(f"{obj.__module__}:{obj.__qualname__}")
        for key in inside_values:
            mutable.pop(key, None)
        both = mutable.keys() & self._row_of.keys()
        if both:
            key = min(both)
            raise StateError(
                f"a {type(mutable[key]).__name__} is in {self._row_of[key]} and in {row}, so loading would make two of "
                "it; keep it in one of them, or make it a value that cannot change"
            )
        self._row_of.update(dict.fromkeys(mutable, row))
        self._alive.extend(mutable.values())


class _Buffer:
    """The parts a pickler wrote (it writes large objects apart, so joining once avoids copying a growing buffer)."""

    def __init__(self) -> None:
        self.parts: list[bytes] = []

    def write(self, data: Any) -> int:
        """Keep ``data``."""
        self.parts.append(bytes(data))
        return len(data)


def _loads(data: bytes) -> Any:
    """Unpickle the bytes of one row; the caller has checked their hash."""
    return pickle.loads(zlib.decompress(data))


def _digest(obj: Any) -> bytes:
    """A digest of what ``obj`` holds in memory; two are comparable only within one process."""
    return hashlib.sha256(pickle.dumps(obj, protocol=_PROTOCOL)).digest()


class _WithoutLedger:
    """While the block runs, ``record`` does not hold the visit ledger of its person (``person``)."""

    def __init__(self, record: CIFPatientRecord, person: PersonRecord) -> None:
        """The ledger is taken out only when it is the person's own."""
        self._patient = record.patient
        self._ledger = person.visit_ledger if record.patient.visit_ledger is person.visit_ledger else None

    def __enter__(self) -> None:
        if self._ledger is not None:
            self._patient.visit_ledger = None  # type: ignore[assignment]

    def __exit__(self, *exc: object) -> None:
        if self._ledger is not None:
            self._patient.visit_ledger = self._ledger


def _person_row(
    person: PersonRecord, profiles: Iterable[tuple], spans: Iterable[tuple], codes: Iterable[str]
) -> dict[str, Any]:
    """What the row of a person holds."""
    return {"person": person, "profiles": list(profiles), "day_spans": list(spans), "perinatal": sorted(codes)}


# --- reading ----------------------------------------------------------------------------------------------------------


class SavedPersons(dict[str, PersonRecord]):
    """The persons of a saved population, each read from the store when it is asked for.

    A person not read yet is held as ``None`` and never handed out: reading one key reads that person, going through
    the values reads them all. The keys, their order and ``len`` need no reading.
    """

    def __init__(self, units: StateUnits, person_ids: Iterable[str]) -> None:
        """Hold ``person_ids``, none of them read."""
        super().__init__(dict.fromkeys(person_ids))  # type: ignore[arg-type]
        self._units = units

    def __getitem__(self, person_id: str) -> PersonRecord:
        person = super().__getitem__(person_id)
        return self._units.read_person(person_id) if person is None else person

    def __iter__(self) -> Iterator[str]:  # so that dict(persons) reads the persons instead of copying the slots
        return super().__iter__()

    def get(self, person_id: str, default: Any = None) -> Any:
        """The person, or ``default``."""
        return self[person_id] if person_id in self else default

    def values(self) -> Any:
        """Every person."""
        self._units.read_persons()
        return super().values()

    def items(self) -> Any:
        """Every id with its person."""
        self._units.read_persons()
        return super().items()

    def held(self) -> Iterator[tuple[str, PersonRecord]]:
        """The persons read or added so far."""
        return ((pid, person) for pid, person in super().items() if person is not None)


@dataclass
class Changes:
    """What the forward loop changed in an opened state."""

    persons: set[str] = field(default_factory=set)
    records: dict[int, CIFPatientRecord] = field(default_factory=dict)  # by number, new ones included

    @property
    def patients(self) -> set[str]:
        """Everyone with a changed person row or a changed or new record."""
        return self.persons | {record.patient.patient_id for record in self.records.values()}


class StateUnits:
    """An opened state: reads persons and records into the state's lists when they are asked for.

    ``requested`` are the patients the forward loop asked for with :meth:`request`: the only ones whose existing records
    it may change.
    """

    def __init__(self, directory: Path) -> None:
        """Open the store in ``directory`` and read its core row; no person, record or event yet."""
        self.directory = directory
        self._db = connect_store(directory / STATE_FILE)
        self.digest = store_digest(self._db)
        self._persons: dict[str, tuple[int, str, str]] = {
            pid: (seq, sha, records)
            for seq, pid, sha, records in self._db.execute(
                "SELECT seq, person_id, sha256, records_sha256 FROM persons ORDER BY seq"
            )
        }
        self.n_records: int = self._db.execute("SELECT COALESCE(MAX(seq) + 1, 0) FROM records").fetchone()[0]
        self.numbers: dict[int, int] = {}  # id of a record read from the store -> its number
        self._records: dict[int, CIFPatientRecord] = {}  # the same records by number
        self.queue_through = ""  # the events up to this day are read
        self.loaded: set[str] = set()  # whose records are read
        self.requested: set[str] = set()
        self._person_digests: dict[str, bytes] = {}
        self._record_digests: dict[int, bytes] = {}
        self._all_persons = False

        data, sha = self._db.execute("SELECT data, sha256 FROM core").fetchone()
        check_row("the core", data, sha)
        core = _loads(data)
        self.persons = SavedPersons(self, self._persons)
        population = core["population"]
        population.persons = self.persons
        population.initial_person_ids = set(core["initial_person_ids"])
        self.state = EngineState(
            population=population,
            hospital_state=core["hospital_state"],
            dispatch_state=core["dispatch_state"],
            queue_heap=[],
            queue_next_seq=core["queue_next_seq"],
            ed_sampler_state=core["ed_sampler_state"],
            known_persons=set(self._persons),
            n_life_events=core["n_life_events"],
            n_hospital_events=core["n_hospital_events"],
            patient_records=[],
            patient_cache={},
            visit_day_spans={},
            perinatal_emitted={},
        )

    def patients(self) -> set[str]:
        """Everyone with a record in the store."""
        return {pid for (pid,) in self._db.execute("SELECT DISTINCT person_id FROM records")}

    def read_person(self, person_id: str) -> PersonRecord:
        """Read the row of ``person_id`` into the state."""
        (data,) = self._db.execute("SELECT data FROM persons WHERE seq = ?", (self._persons[person_id][0],)).fetchone()
        return self._keep_person(person_id, data)

    def read_persons(self) -> None:
        """Read every person not read yet."""
        if self._all_persons:
            return
        for pid, data in self._db.execute("SELECT person_id, data FROM persons ORDER BY seq"):
            if pid not in self._person_digests:
                self._keep_person(pid, data)
        self._all_persons = True

    def _keep_person(self, person_id: str, data: bytes) -> PersonRecord:
        """Put what a person row holds into the state."""
        check_row(f"person {person_id}", data, self._persons[person_id][1])
        row = _loads(data)
        state = self.state
        dict.__setitem__(self.persons, person_id, row["person"])
        for year, profile in row["profiles"]:
            state.patient_cache[(person_id, year)] = profile
        for day, spans in row["day_spans"]:
            state.visit_day_spans[(person_id, day)] = spans
        if row["perinatal"]:
            state.perinatal_emitted[person_id] = set(row["perinatal"])
            for code in row["perinatal"]:
                mark_perinatal_baseline_emitted(person_id, code)
        person: PersonRecord = row["person"]
        self._person_digests[person_id] = _digest(
            _person_row(person, row["profiles"], row["day_spans"], row["perinatal"])
        )
        return person

    def request(self, patient_id: str) -> None:
        """The run is about to work with ``patient_id``: read them and remember that they were asked for."""
        self.requested.add(patient_id)
        self.load(patient_id)

    def load(self, patient_id: str) -> None:
        """Read the person and the records of ``patient_id`` into the state's lists, once."""
        if patient_id in self.loaded or patient_id not in self._persons:
            return
        self.loaded.add(patient_id)
        person = self.persons[patient_id]
        rows = self._db.execute(
            "SELECT seq, data, sha256 FROM records WHERE person_id = ? ORDER BY seq", (patient_id,)
        ).fetchall()
        if records_digest((seq, sha) for seq, _, sha in rows) != self._persons[patient_id][2]:
            raise StateError(f"file {STATE_FILE}: the records of patient {patient_id} are not the ones saved")
        for seq, data, sha in rows:
            check_row(f"record {seq} of patient {patient_id}", data, sha)
            record: CIFPatientRecord = _loads(data)
            self._record_digests[seq] = _digest(record)
            if record.patient.visit_ledger is None:
                record.patient.visit_ledger = person.visit_ledger
            self.numbers[id(record)] = seq
            self._records[seq] = record
            self.state.patient_records.append(record)

    def load_all(self) -> None:
        """Read every person and record, in the saved order."""
        self.read_persons()
        for patient_id in self._persons:
            self.load(patient_id)
        self.order()

    def order(self) -> None:
        """Put the records in the order of the run's list: the saved ones by number, then the new ones."""
        self.state.patient_records.sort(key=lambda record: self.numbers.get(id(record), self.n_records))

    def read_queue(self, through: date | None) -> None:
        """Read the events up to ``through`` (all when ``None``) and the records they refer to."""
        state = self.state
        self.queue_through = _LAST_DAY if through is None else through.isoformat()
        rows = self._db.execute(
            "SELECT seq, day, data, sha256 FROM queue WHERE day <= ? ORDER BY seq", (self.queue_through,)
        )
        for row, day, data, sha in rows.fetchall():
            check_row(f"queue row {row} ({day})", data, sha)
            for seq, kind, when, payload in _loads(data):
                if kind == "post_discharge":
                    payload = (self._queued_record(payload[0]), *payload[1:])
                state.queue_heap.append(
                    (when.date(), _KIND_ORDER[kind], when, seq, QueuedEvent(when, kind, payload)),
                )
        state.queue_heap.sort(key=lambda entry: entry[:4])
        newest = max((entry[3] for entry in state.queue_heap), default=-1)
        if state.queue_next_seq <= newest:
            raise StateError(
                f"the saved event queue is corrupt: next sequence number {state.queue_next_seq} is not above "
                f"the largest in the queue ({newest})"
            )

    def _queued_record(self, number: int) -> CIFPatientRecord:
        """The record an event names, with everything else of its patient."""
        row = self._db.execute("SELECT person_id FROM records WHERE seq = ?", (number,)).fetchone()
        if row is None:
            raise StateError(f"file {STATE_FILE}: a queued event names record {number}, which is not saved")
        self.load(row[0])
        return self._records[number]

    def changes(self) -> Changes:
        """What differs from the store now.

        Raises :class:`StateError` when the loop changed a record of a patient it had not asked for: a resume that
        reads only the patients asked for would not have had that record.
        """
        state = self.state
        out = Changes()
        held = dict(self.persons.held())
        for pid, row in _person_rows(state, held).items():
            if self._person_digests.get(pid) != _digest(row):
                out.persons.add(pid)
        number = self.n_records
        for record in state.patient_records:
            seq = self.numbers.get(id(record))
            if seq is None:
                out.records[number] = record
                number += 1
                continue
            pid = record.patient.patient_id
            with _WithoutLedger(record, held[pid]):
                changed = _digest(record) != self._record_digests[seq]
            if changed:
                if pid not in self.requested:
                    raise StateError(
                        f"the resumed days changed the data of patient {pid} without reading it first; "
                        "this is a defect in clinosim"
                    )
                out.records[seq] = record
        return out


def _person_rows(state: EngineState, persons: dict[str, PersonRecord]) -> dict[str, dict[str, Any]]:
    """The row of each of ``persons``; a profile, visit time or screening of anyone else is refused."""
    parts: dict[str, tuple[list, list, set]] = {pid: ([], [], set()) for pid in persons}
    try:
        for (pid, year), profile in state.patient_cache.items():
            parts[pid][0].append((year, profile))
        for (pid, day), spans in state.visit_day_spans.items():
            parts[pid][1].append((day, spans))
        for pid, codes in state.perinatal_emitted.items():
            parts[pid][2].update(codes)
    except KeyError as exc:
        raise StateError(f"the state holds data of {exc}, who is not in the population or was not read") from None
    return {pid: _person_row(person, *parts[pid]) for pid, person in persons.items()}


def open_state(directory: Path, *, through: date | None = None) -> StateUnits:
    """Open a saved state (the caller verified the digest) with the events up to ``through`` (all when ``None``);
    persons and records stay in the store until they are asked for."""
    units = StateUnits(directory)
    units.read_queue(through)
    return units


def load_state(directory: Path) -> EngineState:
    """Read the whole state back."""
    units = open_state(directory)
    units.load_all()
    return units.state


# --- writing ----------------------------------------------------------------------------------------------------------


def save_state(state: EngineState, directory: Path) -> SaveResult:
    """Write the whole of ``state`` into ``directory`` (new or empty)."""
    _check_empty(directory)
    db = sqlite3.connect(directory / STATE_FILE)
    try:
        db.execute("PRAGMA journal_mode=OFF")
        db.executescript(_TABLES)
        persons = dict(state.population.persons.items())
        everything = Changes(persons=set(persons), records=dict(enumerate(state.patient_records)))
        return _write(db, state, persons, everything, {}, _LAST_DAY)
    finally:
        db.close()


def save_changes(state: EngineState, units: StateUnits, changes: Changes, directory: Path) -> SaveResult:
    """Write ``state``, continued from the opened ``units``, into ``directory`` (new or empty): the store it was read
    from with the rows of ``changes``, the events and the core replaced.

    The store read from is not changed, and ``directory`` is a state only once its checkpoint is written, so a killed
    save leaves the previous state as it was.
    """
    _check_empty(directory)
    shutil.copyfile(units.directory / STATE_FILE, directory / STATE_FILE)
    db = sqlite3.connect(directory / STATE_FILE)
    try:
        db.execute("PRAGMA journal_mode=OFF")
        if store_digest(db) != units.digest:
            raise StateError(f"{units.directory}: the state changed after it was read")
        return _write(db, state, dict(units.persons.held()), changes, units.numbers, units.queue_through)
    finally:
        db.close()


def _write(
    db: sqlite3.Connection,
    state: EngineState,
    persons: dict[str, PersonRecord],
    changes: Changes,
    saved_numbers: dict[int, int],
    queue_through: str,
) -> SaveResult:
    """Write the changed persons and records, the pending events in memory and the core, in one transaction.

    ``persons`` are the persons in memory, ``saved_numbers`` the numbers of the records read from the store, and
    ``queue_through`` the day up to which its events were read: those days are replaced, the later ones stay.
    """
    if state.known_persons != set(state.population.persons):
        raise StateError("the population holds a person who is not enrolled in the calendar")
    rows = _Rows()
    numbers = {**saved_numbers, **{id(record): seq for seq, record in changes.records.items()}}
    for seq, record in sorted(changes.records.items()):
        pid = record.patient.patient_id
        if pid not in persons:
            raise StateError(f"record {seq} is of {pid}, who is not in the population or was not read")
        with _WithoutLedger(record, persons[pid]):
            data, sha = rows.dump(f"record {seq} of patient {pid}", record)
        db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?)", (seq, pid, data, sha))

    saved = {pid: seq for pid, seq in db.execute("SELECT person_id, seq FROM persons")}
    contents = _person_rows(state, persons)
    with_records = {record.patient.patient_id for record in changes.records.values()}
    for pid in state.population.persons:  # new persons are numbered in the order of the population
        if pid in changes.persons or pid not in saved:
            data, sha = rows.dump(f"person {pid}", contents[pid])
            db.execute(
                "INSERT INTO persons VALUES (?, ?, ?, ?, '') ON CONFLICT (seq) DO UPDATE SET data = excluded.data, "
                "sha256 = excluded.sha256",
                (saved.setdefault(pid, len(saved)), pid, data, sha),
            )
            with_records.add(pid)
    for pid in sorted(with_records):
        found = db.execute("SELECT seq, sha256 FROM records WHERE person_id = ? ORDER BY seq", (pid,))
        db.execute("UPDATE persons SET records_sha256 = ? WHERE person_id = ?", (records_digest(found), pid))

    db.execute("DELETE FROM queue WHERE day <= ?", (queue_through,))
    for day, events in _events_by_day(state.queue_heap, numbers).items():
        data, sha = rows.dump(f"the queue on {day}", events)
        db.execute("INSERT INTO queue (day, data, sha256) VALUES (?, ?, ?)", (day, data, sha))
    population = dataclasses.replace(state.population, persons={}, initial_person_ids=set())
    core = {
        "population": population,
        "initial_person_ids": sorted(state.population.initial_person_ids),
        "hospital_state": state.hospital_state,
        "dispatch_state": state.dispatch_state,
        "ed_sampler_state": state.ed_sampler_state,
        "queue_next_seq": state.queue_next_seq,
        "n_life_events": state.n_life_events,
        "n_hospital_events": state.n_hospital_events,
    }
    db.execute("DELETE FROM core")
    db.execute("INSERT INTO core VALUES (?, ?)", rows.dump("the core", core))
    db.executemany("INSERT OR IGNORE INTO classes VALUES (?)", [(name,) for name in sorted(rows.classes)])
    db.commit()
    return SaveResult(
        digest=store_digest(db), classes=[name for (name,) in db.execute("SELECT name FROM classes ORDER BY name")]
    )


def _events_by_day(heap: list[tuple], numbers: dict[int, int]) -> dict[str, list[tuple]]:
    """The events as (sequence number, kind, time, payload) by day; the record of a follow-up is given by number."""
    days: dict[str, list[tuple]] = {}
    for day, _, when, seq, event in sorted(heap, key=lambda entry: entry[:4]):
        payload = event.payload
        if event.kind == "post_discharge":
            record = payload[0]
            if id(record) not in numbers:
                raise StateError(
                    f"a queued event holds a record of patient {record.patient.patient_id} that is not in the state"
                )
            payload = (numbers[id(record)], *payload[1:])
        days.setdefault(day.isoformat(), []).append((seq, event.kind, when, payload))
    return days


def _check_empty(directory: Path) -> None:
    """Make ``directory``, refusing one that already holds something."""
    if directory.exists() and any(directory.iterdir()):
        raise StateError(f"{directory}: the state directory must not exist or be empty")
    directory.mkdir(parents=True, exist_ok=True)


__all__ = [
    "Changes",
    "EngineState",
    "SaveResult",
    "SavedPersons",
    "StateUnits",
    "capture_state",
    "load_state",
    "open_state",
    "save_changes",
    "save_state",
]
