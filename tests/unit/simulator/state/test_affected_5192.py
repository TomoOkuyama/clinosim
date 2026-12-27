"""Which patients a resume recomputes (Issue #5192)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from clinosim.simulator.state.affected import (
    NEXT_CHANGE_DATE,
    NO_NEXT_CHANGE_DATE,
    STATE_CHANGED,
    affected_patients,
    person_digests,
    touched_patients,
)
from clinosim.simulator.state.checkpoint import StateError
from clinosim.simulator.state.ledger import create_ledger
from clinosim.simulator.state.store import content_digest


def _holding(patient: SimpleNamespace, notes: list[str]) -> SimpleNamespace:
    return SimpleNamespace(patient=patient, notes=notes)


def _context() -> SimpleNamespace:
    persons = {pid: SimpleNamespace(person_id=pid, history=[]) for pid in ("A", "B", "C")}
    profiles = {pid: SimpleNamespace(patient_id=pid, history=persons[pid].history) for pid in ("A", "B")}
    return SimpleNamespace(
        population=SimpleNamespace(persons=persons),
        patient_records=[_holding(profiles["A"], ["first"]), _holding(profiles["B"], ["first"])],
        patient_cache={(pid, 2025): profile for pid, profile in profiles.items()},
        visit_day_spans={("A", date(2025, 1, 1)): [(8, 9)]},
    )


def _units(ctx: SimpleNamespace) -> SimpleNamespace:
    """What a resume knows of the units it read: every unit of ``ctx``, asked for, none linked to another person."""
    parts = {"A": ([], [], [], []), "B": ([], [], [], [])}
    for record in ctx.patient_records:
        parts[record.patient.patient_id][0].append(record)
    for key, profile in ctx.patient_cache.items():
        parts[key[0]][1].append((key, profile))
    for key, spans in ctx.visit_day_spans.items():
        parts[key[0]][2].append((key, spans))
    digests = {pid: content_digest(part) for pid, part in parts.items()}
    return SimpleNamespace(digests=digests, requested=set(digests), loaded=set(digests), linked={})


def _touched(change) -> set[str]:
    ctx = _context()
    before, units = person_digests(ctx.population), _units(ctx)
    change(ctx)
    return touched_patients(before, ctx, units)


def test_nothing_changed() -> None:
    assert _touched(lambda ctx: None) == set()


def test_every_kind_of_change_marks_its_patient_only() -> None:
    assert _touched(lambda ctx: ctx.patient_records[0].notes.append("merged disease")) == {"A"}
    assert _touched(lambda ctx: ctx.population.persons["B"].history.append("aged")) == {"B"}
    assert _touched(lambda ctx: ctx.visit_day_spans[("A", date(2025, 1, 1))].append((10, 11))) == {"A"}
    # A person without a record (a community death), and a new person.
    assert _touched(lambda ctx: ctx.population.persons["C"].history.append("died")) == {"C"}
    assert _touched(lambda ctx: ctx.population.persons.update(D=SimpleNamespace())) == {"D"}


def test_a_changed_person_marks_the_units_that_refer_to_them() -> None:
    ctx = _context()
    before, units = person_digests(ctx.population), _units(ctx)
    units.linked = {"C": {"B"}}
    ctx.population.persons["C"].history.append("died")
    assert touched_patients(before, ctx, units) == {"B", "C"}


def test_a_change_to_a_unit_that_was_not_asked_for_is_refused() -> None:
    ctx = _context()
    before, units = person_digests(ctx.population), _units(ctx)
    units.requested = {"A"}
    ctx.patient_records[1].notes.append("changed without reading")
    with pytest.raises(StateError, match="patient B"):
        touched_patients(before, ctx, units)


def test_affected_patients_by_reason(tmp_path: Path) -> None:
    with create_ledger(tmp_path) as ledger:
        ledger.set_patient_next_change("changed", "2025-12-01", "")
        ledger.set_patient_next_change("due", "2025-03-31", "")
        ledger.set_patient_next_change("later", "2025-04-01", "")
        ledger.set_patient_next_change("never", "", "")
        ledger.set_patient_next_change("undated", None, None)
    # Only the records read or added are passed in; the others are known from the ledger.
    records = ["changed", "unknown"]

    affected = affected_patients({"changed", "no-record"}, records, tmp_path, date(2025, 3, 31))

    assert affected.total == 6
    assert affected.reasons == {
        STATE_CHANGED: {"changed"},
        NEXT_CHANGE_DATE: {"due"},
        NO_NEXT_CHANGE_DATE: {"undated", "unknown"},
    }
    assert affected.patients == {"changed", "due", "undated", "unknown"}
