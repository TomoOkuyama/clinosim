"""Tests of the partitioned state store: round trip with sharing, queue references and the refusals."""

from __future__ import annotations

import gzip
import hashlib
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from clinosim.modules.population.engine import PopulationRegistry
from clinosim.simulator._dispatch import _DispatchState
from clinosim.simulator.phases._forward_loop import EventQueue
from clinosim.simulator.state.checkpoint import StateError, verify_unit_store
from clinosim.simulator.state.store import (
    CORE_FILE,
    PATIENT_STORE,
    QUEUE_FILE,
    EngineState,
    load_state,
    save_state,
    save_state_partial,
)
from clinosim.types.patient import HomeMedication, PatientProfile
from clinosim.types.population import PersonRecord
from tests.factories.records import build_record
from tests.support.object_graph import assert_same_graph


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
    r1 = build_record(patient=profiles[("P1", 2025)])
    r2 = build_record(patient=profiles[("P1", 2025)])
    r3 = build_record(patient=profiles[("P2", 2025)])
    queue = EventQueue()
    when = datetime(2026, 1, 5, 9)
    queue.push(when, "post_discharge", (r2, when))
    queue.push(when, "life", {"person": persons["P2"]})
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
        patient_records=[r1, r2, r3],
        patient_cache=profiles,
        visit_day_spans={("P1", date(2025, 3, 1)): [(datetime(2025, 3, 1, 9), datetime(2025, 3, 1, 10))]},
        perinatal_emitted={"P2": {"a"}, "P1": {"b", "c"}},
    )


def test_round_trip_preserves_graph(tmp_path: Path) -> None:
    """Every field and every shared reference survives save and load."""
    state = _state()
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    assert_same_graph(vars(state), vars(loaded))


def test_queue_record_payload_is_the_loaded_record(tmp_path: Path) -> None:
    """The record inside a post-discharge payload is the loaded patient record, not a copy."""
    state = _state()
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    payloads = [e[-1].payload for e in loaded.queue_heap if e[-1].kind == "post_discharge"]
    assert payloads[0][0] is loaded.patient_records[1]
    life = [e[-1].payload for e in loaded.queue_heap if e[-1].kind == "life"][0]
    assert life["person"] is loaded.population.persons["P2"]


def test_cross_patient_reference_is_refused(tmp_path: Path) -> None:
    """A profile holding another patient's record cannot be saved."""
    state = _state()
    state.patient_cache[("P1", 2025)].stray = state.patient_records[2]  # type: ignore[attr-defined]
    with pytest.raises(StateError, match=r"P1.*P2"):
        save_state(state, tmp_path / "s")


def test_core_reaching_a_record_is_refused(tmp_path: Path) -> None:
    """A record on a person would put it in the core, which must hold none."""
    state = _state()
    state.population.persons["P1"].stray = state.patient_records[0]  # type: ignore[attr-defined]
    with pytest.raises(StateError, match="P1"):
        save_state(state, tmp_path / "s")


def test_unit_without_records_round_trips(tmp_path: Path) -> None:
    """A patient with only day spans and a tracker entry is saved and loaded."""
    state = _state()
    state.visit_day_spans[("P9", date(2025, 4, 1))] = []
    state.perinatal_emitted["P9"] = {"z"}
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    assert_same_graph(vars(state), vars(loaded))


def test_classes_collected(tmp_path: Path) -> None:
    """The result lists the record and profile classes."""
    result = save_state(_state(), tmp_path / "s")
    assert "clinosim.types.output:CIFPatientRecord" in result.classes
    assert "clinosim.types.patient:PatientProfile" in result.classes
    assert result.classes == sorted(result.classes)
    assert set(result.files) == {CORE_FILE, QUEUE_FILE}  # the unit store has a digest of its own
    assert result.units_digest


def test_save_is_deterministic(tmp_path: Path) -> None:
    """Saving the same state twice gives the same file hashes."""
    state = _state()
    a = save_state(state, tmp_path / "a")
    b = save_state(state, tmp_path / "b")
    assert a.files == b.files


def test_directory_must_be_empty(tmp_path: Path) -> None:
    """A non-empty directory is refused."""
    (tmp_path / "x").write_text("x")
    with pytest.raises(StateError):
        save_state(_state(), tmp_path)


def test_one_unit_per_patient(tmp_path: Path) -> None:
    """The store holds one gzip row per patient id."""
    save_state(_state(), tmp_path / "s")
    rows = sqlite3.connect(tmp_path / "s" / PATIENT_STORE).execute("SELECT patient_id, data FROM units").fetchall()
    assert sorted(r[0] for r in rows) == ["P1", "P2"]
    assert gzip.decompress(rows[0][1])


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


def test_queued_person_inner_object_is_the_loaded_one(tmp_path: Path) -> None:
    """A queued payload holding an object inside a person loads as that person's own object, not a copy."""
    state = _state()
    person = state.population.persons["P2"]
    person.chronic_onset = {"I10": date(2020, 1, 1)}
    person.state_periods = [{"kind": "x"}]  # type: ignore[attr-defined]
    when = datetime(2026, 2, 1, 9)
    queue = EventQueue()
    queue.push(when, "life", {"onset": person.chronic_onset, "period": person.state_periods[0]})  # type: ignore[attr-defined]
    state.queue_heap, state.queue_next_seq = queue.snapshot()
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    new = loaded.population.persons["P2"]
    payload = loaded.queue_heap[0][-1].payload
    assert payload["onset"] is new.chronic_onset
    assert payload["period"] is new.state_periods[0]  # type: ignore[attr-defined]
    assert_same_graph(vars(state), vars(loaded))


def test_unit_reaching_another_persons_inner_object_loads_as_that_object(tmp_path: Path) -> None:
    """A profile of B holding an object inside person A loads as A's own object (a newborn sharing the mother's)."""
    state = _state()
    mother = state.population.persons["P1"]
    mother.chronic_onset = {"I10": date(2020, 1, 1)}
    state.patient_cache[("P2", 2025)].chronic_onset = mother.chronic_onset
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    assert loaded.patient_cache[("P2", 2025)].chronic_onset is loaded.population.persons["P1"].chronic_onset
    assert_same_graph(vars(state), vars(loaded))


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


def test_queued_newborn_style_profile_is_the_loaded_record_patient(tmp_path: Path) -> None:
    """A queued profile that exists only as a record's patient loads as that loaded record's patient."""
    state = _state()
    newborn = PatientProfile(patient_id="P5", age=0, sex="M")
    record = build_record(patient=newborn)
    state.patient_records.append(record)
    when = datetime(2026, 2, 1, 9)
    queue = EventQueue()
    queue.push(when, "life", {"profile": newborn})
    state.queue_heap, state.queue_next_seq = queue.snapshot()
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    assert loaded.queue_heap[0][-1].payload["profile"] is loaded.patient_records[3].patient
    assert_same_graph(vars(state), vars(loaded))


def _shared_state() -> EngineState:
    """``_state`` with P1's profile sharing containers and elements with its person, as activation leaves them."""
    state = _state()
    person = state.population.persons["P1"]
    profile = state.patient_cache[("P1", 2025)]
    person.current_medications = [HomeMedication(drug_name="a"), HomeMedication(drug_name="b")]
    person.allergies = [HomeMedication(drug_name="allergy")]  # type: ignore[list-item]
    person.held_medications = [HomeMedication(drug_name="held")]  # type: ignore[list-item]
    person.state_periods = [HomeMedication(drug_name="period")]  # type: ignore[list-item]
    person.chronic_onset = {"I10": date(2020, 1, 1)}
    person.longitudinal_history = [HomeMedication(drug_name="year")]  # type: ignore[list-item]
    person.identity = HomeMedication(drug_name="identity")  # type: ignore[assignment]
    person.visit_ledger.medication_timeline = [(date(2025, 1, 1), (person.current_medications[1],))]
    profile.current_medications = list(person.current_medications)
    profile.allergies = list(person.allergies)
    profile.held_medications = list(person.held_medications)
    profile.state_periods = list(person.state_periods)
    profile.chronic_onset = person.chronic_onset
    profile.longitudinal_history = person.longitudinal_history
    profile.identity = person.identity
    return state


def _blobs(directory: Path) -> dict[str, bytes]:
    """The stored unit of every patient."""
    with sqlite3.connect(directory / PATIENT_STORE) as db:
        return dict(db.execute("SELECT patient_id, data FROM units").fetchall())


def test_core_saved_after_lists_grow_keeps_identity_for_untouched_units(tmp_path: Path) -> None:
    """A unit that is not rewritten still resolves to the same objects after the person's lists changed."""
    save_state(_shared_state(), tmp_path / "a")
    state = load_state(tmp_path / "a")
    person = state.population.persons["P1"]
    person.current_medications.insert(0, HomeMedication(drug_name="new"))
    person.allergies.insert(0, HomeMedication(drug_name="new allergy"))
    person.held_medications.insert(0, HomeMedication(drug_name="new held"))
    person.state_periods.insert(0, HomeMedication(drug_name="new period"))
    person.longitudinal_history.append(HomeMedication(drug_name="next year"))
    person.chronic_onset["E11"] = date(2026, 1, 1)
    person.visit_ledger.medication_timeline.insert(0, (date(2024, 1, 1), ()))

    save_state_partial(state, tmp_path / "a", tmp_path / "b", [])
    assert _blobs(tmp_path / "a") == _blobs(tmp_path / "b")
    loaded = load_state(tmp_path / "b")

    person = loaded.population.persons["P1"]
    profile = loaded.patient_cache[("P1", 2025)]
    assert profile.visit_ledger is person.visit_ledger
    assert profile.identity is person.identity
    assert profile.chronic_onset is person.chronic_onset
    assert profile.longitudinal_history is person.longitudinal_history
    assert [m is n for m, n in zip(profile.current_medications, person.current_medications[1:], strict=True)] == [
        True,
        True,
    ]
    assert profile.allergies[0] is person.allergies[1]
    assert profile.held_medications[0] is person.held_medications[1]
    assert profile.state_periods[0] is person.state_periods[1]
    assert person.visit_ledger.medication_timeline[1][1][0] is profile.current_medications[1]
    assert_same_graph(vars(state), vars(loaded))


def test_object_dropped_from_the_person_stays_one_object(tmp_path: Path) -> None:
    """A list the person replaced is still the unit's list, shared by every unit that held it."""
    state = _shared_state()
    history = state.population.persons["P1"].longitudinal_history
    state.patient_cache[("P2", 2025)].longitudinal_history = history
    save_state(state, tmp_path / "a")
    state = load_state(tmp_path / "a")
    state.population.persons["P1"].longitudinal_history = []

    save_state_partial(state, tmp_path / "a", tmp_path / "b", [])
    loaded = load_state(tmp_path / "b")
    one = loaded.patient_cache[("P1", 2025)].longitudinal_history
    assert one is loaded.patient_cache[("P2", 2025)].longitudinal_history
    assert one[0].drug_name == "year"
    assert_same_graph(vars(state), vars(loaded))

    save_state(loaded, tmp_path / "c")  # a full save of the loaded state still names the detached list
    again = load_state(tmp_path / "c")
    assert_same_graph(vars(loaded), vars(again))
    one = again.patient_cache[("P1", 2025)].longitudinal_history
    assert one is again.patient_cache[("P2", 2025)].longitudinal_history


@pytest.mark.parametrize("where", ["another unit", "the core", "the queue"])
def test_shared_object_without_a_name_is_refused(tmp_path: Path, where: str) -> None:
    """An object two files reach, with no stable name, fails the save instead of being copied."""
    state = _state()
    shared: list[str] = ["x"]
    state.patient_cache[("P1", 2025)].new_field = shared  # type: ignore[attr-defined]
    if where == "another unit":
        state.patient_cache[("P2", 2025)].new_field = shared  # type: ignore[attr-defined]
    elif where == "the core":
        state.hospital_state["new_field"] = shared
    else:
        queue = EventQueue()
        queue.push(datetime(2026, 1, 5, 9), "life", {"new_field": shared})
        state.queue_heap, state.queue_next_seq = queue.snapshot()
    with pytest.raises(StateError, match="no stable name"):
        save_state(state, tmp_path / "s")


def test_shared_immutable_values_are_allowed(tmp_path: Path) -> None:
    """Strings, dates and tuples may be written twice."""
    state = _state()
    shared = ("a", date(2025, 1, 1))
    state.patient_cache[("P1", 2025)].new_field = shared  # type: ignore[attr-defined]
    state.patient_cache[("P2", 2025)].new_field = shared  # type: ignore[attr-defined]
    save_state(state, tmp_path / "s")


def test_queue_refers_to_records_by_record_key(tmp_path: Path) -> None:
    """Records of one patient that share an encounter id are still told apart."""
    state = _state()
    assert state.patient_records[0].encounters == state.patient_records[1].encounters  # no id tells them apart
    save_state(state, tmp_path / "s")
    loaded = load_state(tmp_path / "s")
    payload = [e[-1].payload for e in loaded.queue_heap if e[-1].kind == "post_discharge"][0]
    assert payload[0] is loaded.patient_records[1]


def test_partial_save_rewrites_only_the_given_units(tmp_path: Path) -> None:
    """The listed unit takes the change, the others keep their bytes."""
    save_state(_shared_state(), tmp_path / "a")
    state = load_state(tmp_path / "a")
    record = build_record(patient=state.patient_cache[("P2", 2025)])
    state.patient_records.append(record)
    result = save_state_partial(state, tmp_path / "a", tmp_path / "b", ["P2"])
    before, after = _blobs(tmp_path / "a"), _blobs(tmp_path / "b")
    assert after["P1"] == before["P1"] and after["P2"] != before["P2"]
    assert_same_graph(vars(state), vars(load_state(tmp_path / "b")))
    assert result.units_digest != save_state(load_state(tmp_path / "a"), tmp_path / "c").units_digest
    assert "clinosim.types.patient:PatientProfile" in result.classes


def test_partial_save_adds_a_new_patient(tmp_path: Path) -> None:
    """A patient with no unit yet is written when listed."""
    save_state(_state(), tmp_path / "a")
    state = load_state(tmp_path / "a")
    state.visit_day_spans[("P9", date(2025, 4, 1))] = []
    save_state_partial(state, tmp_path / "a", tmp_path / "b", ["P9"])
    assert sorted(_blobs(tmp_path / "b")) == ["P1", "P2", "P9"]
    assert_same_graph(vars(state), vars(load_state(tmp_path / "b")))


def test_partial_save_refuses_a_changed_unit_that_is_not_listed(tmp_path: Path) -> None:
    """A new record of a patient that is not listed would be lost."""
    save_state(_state(), tmp_path / "a")
    state = load_state(tmp_path / "a")
    state.patient_records.append(build_record(patient=state.patient_cache[("P2", 2025)]))
    with pytest.raises(StateError, match="P2"):
        save_state_partial(state, tmp_path / "a", tmp_path / "b", ["P1"])


def test_partial_save_refuses_a_state_from_elsewhere(tmp_path: Path) -> None:
    """The unchanged units can only be kept for a state loaded from (or saved to) the source."""
    save_state(_state(), tmp_path / "a")
    with pytest.raises(StateError, match="was not loaded from"):
        save_state_partial(_state(), tmp_path / "a", tmp_path / "b", ["P1"])


def test_killed_partial_save_leaves_the_previous_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A save that dies between two units changes nothing in the source."""
    import clinosim.simulator.state.store as store

    save_state(_shared_state(), tmp_path / "a")
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (tmp_path / "a").iterdir()}
    state = load_state(tmp_path / "a")
    real, calls = store._dumps, []

    def killed(*args: object, **kwargs: object) -> object:
        """Die on the second unit."""
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(store, "_dumps", killed)
    with pytest.raises(KeyboardInterrupt):
        save_state_partial(state, tmp_path / "a", tmp_path / "b", ["P1", "P2"])
    monkeypatch.undo()
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (tmp_path / "a").iterdir()} == files
    load_state(tmp_path / "a")


def test_damaged_unit_is_refused_by_name(tmp_path: Path) -> None:
    """Each unit has its own hash."""
    result = save_state(_state(), tmp_path / "s")
    verify_unit_store(tmp_path / "s" / PATIENT_STORE, result.units_digest)
    with sqlite3.connect(tmp_path / "s" / PATIENT_STORE) as db:
        db.execute("UPDATE units SET data = X'00' WHERE patient_id = 'P2'")
    with pytest.raises(StateError, match="patient P2"):
        verify_unit_store(tmp_path / "s" / PATIENT_STORE, result.units_digest)
    with pytest.raises(StateError, match="patient P2"):
        load_state(tmp_path / "s")


def test_missing_unit_is_refused(tmp_path: Path) -> None:
    """The digest covers the set of units."""
    result = save_state(_state(), tmp_path / "s")
    with sqlite3.connect(tmp_path / "s" / PATIENT_STORE) as db:
        db.execute("DELETE FROM units WHERE patient_id = 'P2'")
    with pytest.raises(StateError, match="unit index"):
        verify_unit_store(tmp_path / "s" / PATIENT_STORE, result.units_digest)
