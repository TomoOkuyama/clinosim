"""The state store: round trip with sharing, reading and writing single rows, and the refusals (Issue #5313)."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

import pytest

from clinosim.modules.population.engine import PopulationRegistry
from clinosim.simulator._dispatch import _DispatchState
from clinosim.simulator.phases._forward_loop import EventQueue, QueuedEvent
from clinosim.simulator.record_collect import collect_record
from clinosim.simulator.state.checkpoint import STATE_FILE, StateError, verify_store
from clinosim.simulator.state.store import (
    EngineState,
    StateUnits,
    load_state,
    open_state,
    save_changes,
    save_state,
)
from clinosim.types.patient import HomeMedication, PatientProfile
from clinosim.types.population import LifeEvent, PersonRecord
from tests.factories.records import build_record
from tests.support.object_graph import assert_same_graph, state_graph


def _person(pid: str) -> PersonRecord:
    """A minimal person."""
    return PersonRecord(person_id=pid, household_id="H1", age=50, sex="F", date_of_birth=date(1975, 1, 1))


def _state() -> EngineState:
    """Two persons; three records (P1 has two); profiles sharing the person ledger; a queue, spans, a tracker."""
    persons = {pid: _person(pid) for pid in ("P1", "P2")}
    population = PopulationRegistry(persons=persons, initial_person_ids={"P1", "P2"})
    profiles = {}
    for pid in persons:
        profile = PatientProfile(patient_id=pid, age=50, sex="F")
        profile.visit_ledger = persons[pid].visit_ledger
        profiles[(pid, 2025)] = profile
    profiles[("P1", None)] = profiles[("P1", 2025)]
    records: list = []
    for pid in ("P1", "P2", "P1"):
        collect_record(records, build_record(patient=profiles[(pid, 2025)]))
    queue = EventQueue()
    when = datetime(2026, 1, 5, 9)
    queue.push(when, "post_discharge", (records[2], when))
    queue.push(datetime(2026, 1, 7), "life", LifeEvent("P2", "trauma", date(2026, 1, 7)))
    heap, seq = queue.snapshot()
    return EngineState(
        population=population,
        hospital_state={"beds": 10},
        dispatch_state=_DispatchState(),
        queue_heap=heap,
        queue_next_seq=seq,
        ed_sampler_state={"carry": 0.25, "n_slots": 3, "prefix_share": 0.5},
        known_persons={"P1", "P2"},
        n_life_events=4,
        n_hospital_events=2,
        patient_records=records,
        patient_cache=profiles,
        visit_day_spans={("P1", date(2025, 3, 1)): [(datetime(2025, 3, 1, 9), datetime(2025, 3, 1, 10))]},
        perinatal_emitted={"P2": {"a"}, "P1": {"b", "c"}},
    )


def test_round_trip_preserves_graph(tmp_path: Path) -> None:
    """Every field and every shared reference survives save and load."""
    state = _state()
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    assert_same_graph(state_graph(state), state_graph(loaded))


def test_queue_record_payload_is_the_loaded_record(tmp_path: Path) -> None:
    """The record inside a post-discharge payload is the loaded patient record, not a copy."""
    state = _state()
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    payloads = [e[-1].payload for e in loaded.queue_heap if e[-1].kind == "post_discharge"]
    assert payloads[0][0] is loaded.patient_records[2]


def test_directory_must_be_empty(tmp_path: Path) -> None:
    """A non-empty directory is refused."""
    (tmp_path / "x").write_text("x")
    with pytest.raises(StateError):
        save_state(_state(), tmp_path)


def test_corrupt_queue_sequence_is_refused(tmp_path: Path) -> None:
    """A next sequence number not above every heap sequence number is a corrupt state."""
    state = _state()
    state.queue_next_seq = 0
    save_state(state, tmp_path / "s")
    with pytest.raises(StateError, match="sequence"):
        load_state(tmp_path / "s")


def test_rng_proxy_survives_pickling() -> None:
    """The deterministic RNG proxy held by queued events unpickles (it once recursed without ``_rng``)."""
    import pickle

    from clinosim.determinism import default_rng

    rng = default_rng(7)
    copy = pickle.loads(pickle.dumps(rng))
    assert copy.random() == rng.random()


def test_profile_sharing_an_object_with_its_own_person(tmp_path: Path) -> None:
    """A profile holding an object of its own person loads as that person's object."""
    state = _state()
    person = state.population.persons["P2"]
    person.chronic_onset = {"E11": date(2019, 5, 5)}
    state.patient_cache[("P2", 2025)].chronic_onset = person.chronic_onset
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    assert loaded.patient_cache[("P2", 2025)].chronic_onset is loaded.population.persons["P2"].chronic_onset


def test_queue_refuses_a_record_not_in_the_state(tmp_path: Path) -> None:
    """A queued record that is not in patient_records would be copied, so it is refused."""
    state = _state()
    stray = build_record("P7")
    queue = EventQueue()
    when = datetime(2026, 1, 5, 9)
    queue.push(when, "post_discharge", (stray, when))
    state.queue_heap, state.queue_next_seq = queue.snapshot()
    with pytest.raises(StateError, match="P7"):
        save_state(state, tmp_path / "s")


def _rows(directory: Path, table: str) -> dict[str, str]:
    """The hash of every person, record or queue row, by its id."""
    key = {"persons": "person_id", "records": "seq", "queue": "day || '#' || seq"}[table]
    with sqlite3.connect(directory / STATE_FILE) as db:
        return dict(db.execute(f"SELECT {key}, sha256 FROM {table}").fetchall())


def _continue(
    source: Path, target: Path, change: Callable[[StateUnits], None], through: date | None = None
) -> set[str]:
    """Open ``source``, let ``change`` work on it, save what changed into ``target``; returns the changed patients."""
    units = open_state(source, through=through)
    change(units)
    changes = units.changes()
    units.state.known_persons = set(units.state.population.persons)
    result = save_changes(units.state, units, changes, target)
    verify_store(target / STATE_FILE, result.digest)
    return changes.patients


def test_a_row_per_person_and_record(tmp_path: Path) -> None:
    result = save_state(_state(), tmp_path / "s")
    assert list(_rows(tmp_path / "s", "persons")) == ["P1", "P2"]
    assert list(_rows(tmp_path / "s", "records")) == [0, 1, 2]
    assert [day[:10] for day in _rows(tmp_path / "s", "queue")] == ["2026-01-05", "2026-01-07"]
    assert "clinosim.types.output:CIFPatientRecord" in result.classes
    assert "clinosim.types.patient:PatientProfile" in result.classes
    assert result.classes == sorted(result.classes)
    assert result.digest == save_state(_state(), tmp_path / "again").digest


def test_a_saved_record_leaves_the_state_as_it_was(tmp_path: Path) -> None:
    """The visit ledger is taken out of a record only while it is written."""
    state = _state()
    save_state(state, tmp_path / "s")
    ledger = state.population.persons["P1"].visit_ledger
    assert state.patient_records[0].patient.visit_ledger is ledger


def test_opening_reads_only_what_is_asked_for(tmp_path: Path) -> None:
    save_state(_state(), tmp_path / "s")
    units = open_state(tmp_path / "s", through=date(2026, 1, 4))
    persons = units.state.population.persons
    assert (list(persons), len(persons), "P2" in persons) == (["P1", "P2"], 2, True)
    assert units.state.patient_records == [] and units.state.queue_heap == [] and dict(persons.held()) == {}

    assert persons.get("P9") is None
    assert persons["P2"].person_id == "P2"
    assert list(units.state.patient_cache) == [("P2", 2025)] and units.state.patient_records == []
    units.request("P2")
    assert [r.patient.patient_id for r in units.state.patient_records] == ["P2"]
    assert units.state.patient_records[0].patient.visit_ledger is persons["P2"].visit_ledger
    assert [p.person_id for p in persons.values()] == ["P1", "P2"]
    assert dict(persons)["P1"] is persons["P1"]


def test_a_queued_follow_up_brings_the_records_of_its_patient(tmp_path: Path) -> None:
    save_state(_state(), tmp_path / "s")
    units = open_state(tmp_path / "s", through=date(2026, 1, 5))
    (entry,) = units.state.queue_heap
    assert entry[-1].payload[0] is units.state.patient_records[1]
    assert units.loaded == {"P1"}


def test_nothing_changed_writes_no_person_and_no_record(tmp_path: Path) -> None:
    save_state(_state(), tmp_path / "a")

    def look(units: StateUnits) -> None:
        units.request("P1")
        list(units.state.population.persons.values())

    assert _continue(tmp_path / "a", tmp_path / "b", look, date(2026, 1, 1)) == set()
    for table in ("persons", "records", "queue"):
        assert _rows(tmp_path / "a", table) == _rows(tmp_path / "b", table)


@pytest.mark.parametrize(
    ("change", "patients", "persons", "records"),
    [
        (lambda s: s.population.persons["P2"].chronic_conditions.append("I10"), {"P2"}, {"P2"}, set()),
        (lambda s: s.visit_day_spans[("P1", date(2025, 3, 1))].append((1, 2)), {"P1"}, {"P1"}, set()),
        (
            lambda s: s.patient_cache[("P1", 2025)].current_medications.append(HomeMedication("x")),
            {"P1"},
            {"P1"},
            set(),
        ),
        (lambda s: s.patient_records[0].complications_occurred.append({"name": "x"}), {"P1"}, set(), {0}),
    ],
)
def test_only_the_changed_rows_are_written(
    tmp_path: Path, change: Callable, patients: set, persons: set, records: set
) -> None:
    """Each part of the state, changed alone, marks its patient and rewrites its own row."""
    a, b = tmp_path / "a", tmp_path / "b"
    save_state(_state(), a)
    states = []

    def work(units: StateUnits) -> None:
        for pid in ("P1", "P2"):
            units.request(pid)
        units.order()
        change(units.state)
        states.append(units.state)

    assert _continue(a, b, work) == patients
    for table, changed in (("persons", persons), ("records", records)):
        old, new = _rows(a, table), _rows(b, table)
        assert {key for key in new if new[key] != old[key]} == changed
    assert_same_graph(state_graph(states[0]), state_graph(load_state(b)))


def test_new_persons_records_and_events_are_added(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    save_state(_state(), a)

    def work(units: StateUnits) -> None:
        state = units.state
        state.population.persons["P9"] = _person("P9")
        collect_record(state.patient_records, build_record(patient=PatientProfile(patient_id="P9", age=0, sex="F")))
        units.request("P2")
        collect_record(state.patient_records, build_record(patient=state.patient_cache[("P2", 2025)]))
        entry = (date(2026, 1, 7), 0, datetime(2026, 1, 7), state.queue_next_seq)
        state.queue_heap.append((*entry, QueuedEvent(entry[2], "life", LifeEvent("P9", "trauma", entry[0]))))
        state.queue_next_seq += 1

    assert _continue(a, b, work, date(2026, 1, 1)) == {"P9", "P2"}
    loaded = load_state(b)
    assert list(loaded.population.persons) == ["P1", "P2", "P9"]
    assert [r.patient.patient_id for r in loaded.patient_records] == ["P1", "P2", "P1", "P9", "P2"]
    assert [e[-1].payload.person_id for e in loaded.queue_heap if e[-1].kind == "life"] == ["P2", "P9"]
    assert _rows(b, "queue").keys() > _rows(a, "queue").keys()  # the day kept its row and got a second one


def test_events_read_and_done_are_gone(tmp_path: Path) -> None:
    save_state(_state(), tmp_path / "a")
    _continue(tmp_path / "a", tmp_path / "b", lambda units: units.state.queue_heap.clear(), date(2026, 1, 5))
    assert [day[:10] for day in _rows(tmp_path / "b", "queue")] == ["2026-01-07"]


def test_a_record_changed_without_being_asked_for_is_refused(tmp_path: Path) -> None:
    save_state(_state(), tmp_path / "s")
    units = open_state(tmp_path / "s")
    units.load_all()
    units.requested = {"P1"}
    units.state.patient_records[1].complications_occurred.append({"name": "x"})
    with pytest.raises(StateError, match="patient P2 without reading"):
        units.changes()


@pytest.mark.parametrize("where", ["another person", "a record", "the core", "the queue"])
def test_an_object_in_two_rows_is_refused(tmp_path: Path, where: str) -> None:
    """Loading would make two of it."""
    state = _state()
    shared: list[str] = ["x"]
    state.patient_cache[("P1", 2025)].new_field = shared  # type: ignore[attr-defined]
    if where == "another person":
        state.population.persons["P2"].new_field = shared  # type: ignore[attr-defined]
    elif where == "a record":
        state.patient_records[1].new_field = shared  # type: ignore[attr-defined]
    elif where == "the core":
        state.hospital_state["new_field"] = shared
    else:
        event = QueuedEvent(datetime(2026, 1, 6), "life", shared)
        state.queue_heap.append((date(2026, 1, 6), 0, event.due_datetime, 9, event))
        state.queue_next_seq = 10
    with pytest.raises(StateError, match="make two of"):
        save_state(state, tmp_path / "s")


def test_values_may_be_in_several_rows(tmp_path: Path) -> None:
    """A tuple, a home medication and the event that a stay and the visit before it both name."""
    state = _state()
    med = HomeMedication(drug_name="Amlodipine")
    for pid in ("P1", "P2"):
        state.population.persons[pid].current_medications = [med]
        state.patient_cache[(pid, 2025)].new_field = ("a", med)  # type: ignore[attr-defined]
    save_state(state, tmp_path / "s")
    assert load_state(tmp_path / "s").population.persons["P2"].current_medications == [med]


def test_data_of_someone_outside_the_population_is_refused(tmp_path: Path) -> None:
    state = _state()
    state.visit_day_spans[("P9", date(2025, 4, 1))] = []
    with pytest.raises(StateError, match="P9"):
        save_state(state, tmp_path / "s")


def test_a_killed_save_leaves_the_previous_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import clinosim.simulator.state.store as store

    source = tmp_path / "a"
    save_state(_state(), source)
    before = hashlib.sha256((source / STATE_FILE).read_bytes()).hexdigest()
    real = store._Rows.dump

    def killed(rows: object, row: str, obj: object) -> object:
        if row == "the core":
            raise KeyboardInterrupt
        return real(rows, row, obj)  # type: ignore[arg-type]

    monkeypatch.setattr(store._Rows, "dump", killed)
    with pytest.raises(KeyboardInterrupt):
        _continue(source, tmp_path / "b", lambda units: units.request("P1"))
    assert hashlib.sha256((source / STATE_FILE).read_bytes()).hexdigest() == before


@pytest.mark.parametrize(
    ("damage", "names"),
    [
        ("UPDATE persons SET data = X'00' WHERE person_id = 'P2'", "person P2"),
        ("UPDATE records SET data = X'00' WHERE seq = 1", "record 1 of patient P2"),
        ("UPDATE queue SET data = X'00'", "queue row 1"),
        ("UPDATE core SET data = X'00'", "the core"),
        ("DELETE FROM records WHERE seq = 1", "records of patient P2"),
        ("UPDATE records SET person_id = 'P1' WHERE seq = 1", "records of patient P1"),
        ("DELETE FROM persons WHERE person_id = 'P2'", "saved digest"),
        ("UPDATE persons SET sha256 = 'x' WHERE person_id = 'P2'", "saved digest"),
    ],
)
def test_a_damaged_missing_or_moved_row_is_refused(tmp_path: Path, damage: str, names: str) -> None:
    result = save_state(_state(), tmp_path / "s")
    verify_store(tmp_path / "s" / STATE_FILE, result.digest)
    with sqlite3.connect(tmp_path / "s" / STATE_FILE) as db:
        db.execute(damage)
    with pytest.raises(StateError, match=names):
        verify_store(tmp_path / "s" / STATE_FILE, result.digest)
    if "digest" not in names:  # the digest does not read the rows; loading them does
        with pytest.raises(StateError, match=names):
            load_state(tmp_path / "s")
