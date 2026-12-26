"""Which patients a resume recomputes (Issue #5192)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

from clinosim.simulator.state.affected import (
    NEXT_CHANGE_DATE,
    NO_NEXT_CHANGE_DATE,
    STATE_CHANGED,
    affected_patients,
    patient_fingerprints,
    touched_patients,
)
from clinosim.simulator.state.ledger import create_ledger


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


def _touched(change) -> set[str]:
    ctx = _context()
    before = patient_fingerprints(ctx)
    change(ctx)
    return touched_patients(before, patient_fingerprints(ctx))


def test_nothing_changed() -> None:
    assert _touched(lambda ctx: None) == set()


def test_every_kind_of_change_marks_its_patient_only() -> None:
    assert _touched(lambda ctx: ctx.patient_records[0].notes.append("merged disease")) == {"A"}
    assert _touched(lambda ctx: ctx.population.persons["B"].history.append("aged")) == {"B"}
    assert _touched(lambda ctx: ctx.visit_day_spans[("A", date(2025, 1, 1))].append((10, 11))) == {"A"}
    # A person without a record (a community death), and a new person.
    assert _touched(lambda ctx: ctx.population.persons["C"].history.append("died")) == {"C"}
    assert _touched(lambda ctx: ctx.population.persons.update(D=SimpleNamespace())) == {"D"}


def test_affected_patients_by_reason(tmp_path: Path) -> None:
    with create_ledger(tmp_path) as ledger:
        ledger.set_contribution("changed", {}, "2025-12-01")
        ledger.set_contribution("due", {}, "2025-03-31")
        ledger.set_contribution("later", {}, "2025-04-01")
        ledger.set_contribution("never", {}, "")
        ledger.set_contribution("undated", {}, None)
    records = ["changed", "due", "later", "never", "undated", "unknown"]

    affected = affected_patients({"changed", "no-record"}, records, tmp_path, date(2025, 3, 31))

    assert affected.total == len(records)
    assert affected.reasons == {
        STATE_CHANGED: {"changed"},
        NEXT_CHANGE_DATE: {"due"},
        NO_NEXT_CHANGE_DATE: {"undated", "unknown"},
    }
    assert affected.patients == {"changed", "due", "undated", "unknown"}
