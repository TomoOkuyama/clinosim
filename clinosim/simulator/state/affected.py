"""Which patients a resume has to recompute.

A patient is affected when

* anything the state holds about them changed while the forward loop ran (their person, records, profiles, visit day
  spans or newborn tracker entry), or
* their next change date (:mod:`clinosim.next_change`), stored with the run before, is on or before the new end date,
  or
* the ledger holds no next change date for them: a patient it does not know, or one whose dates were not collected.

The first rule compares digests taken before and after the loop: of every person, and of the records, profiles, day
spans and tracker entry of each patient whose unit was read, at the time it was read. A unit left in the store cannot
have been changed; its output can still change through objects it shares with a person, so a changed person marks
every patient whose unit refers to them. No step of the simulation has to keep a list of what it changes. An object
that only looks different (rebuilt with equal content) costs a recompute and nothing else.
"""

from __future__ import annotations

import hashlib
import pickle
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from clinosim.modules.newborn import perinatal_baseline_snapshot
from clinosim.simulator.state.checkpoint import StateError
from clinosim.simulator.state.ledger import open_ledger
from clinosim.simulator.state.store import StateUnits, content_digest

# Why a patient is recomputed; a patient counts under the first of these that applies.
STATE_CHANGED = "state_changed"
NEXT_CHANGE_DATE = "next_change_date"
NO_NEXT_CHANGE_DATE = "no_next_change_date"
REASONS = (STATE_CHANGED, NEXT_CHANGE_DATE, NO_NEXT_CHANGE_DATE)


def person_digests(population: Any) -> dict[str, bytes]:
    """A digest of every person. Two digests are comparable only within one process."""
    return {
        pid: hashlib.sha256(pickle.dumps(person, protocol=5)).digest() for pid, person in population.persons.items()
    }


def touched_patients(before: dict[str, bytes], ctx: Any, units: StateUnits) -> set[str]:
    """The patients whose state the forward loop changed; ``before`` is :func:`person_digests` taken before it.

    Raises :class:`StateError` if a unit was changed that the loop had not asked for (only detectable when it was read,
    as a full recompute reads them all): the partial save would lose that change.
    """
    after = person_digests(ctx.population)
    changed_persons = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
    parts: dict[str, tuple[list, list, list, list]] = {}

    def of(patient_id: str) -> tuple[list, list, list, list]:
        return parts.setdefault(patient_id, ([], [], [], []))

    for record in ctx.patient_records:
        of(record.patient.patient_id)[0].append(record)
    for key, profile in ctx.patient_cache.items():
        of(key[0])[1].append((key, profile))
    for span_key, spans in ctx.visit_day_spans.items():
        of(span_key[0])[2].append((span_key, spans))
    for patient_id, codes in perinatal_baseline_snapshot().items():
        of(patient_id)[3].extend(sorted(codes))

    touched = set(changed_persons)
    for patient_id, content in parts.items():
        saved = units.digests.get(patient_id)
        if saved is None:
            touched.add(patient_id)  # a new patient
        elif patient_id in units.requested and content_digest(content) != saved:
            touched.add(patient_id)
    for person in changed_persons:
        touched |= units.linked.get(person, set())
    for patient_id in units.loaded - units.requested - touched:
        if content_digest(parts.get(patient_id, ([], [], [], []))) != units.digests[patient_id]:
            raise StateError(
                f"the resumed days changed the data of patient {patient_id} without reading it first; "
                "this is a defect in clinosim"
            )
    return touched


@dataclass
class Affected:
    """The patients with records that a resume has to recompute, by the reason."""

    reasons: dict[str, set[str]]
    total: int  # patients with records

    @property
    def patients(self) -> set[str]:
        """Every affected patient."""
        return set().union(*self.reasons.values())


def affected_patients(
    touched: Collection[str], record_patients: Collection[str], previous: Path, end: date
) -> Affected:
    """The affected patients of a resume to ``end``.

    ``touched`` are the patients the forward loop changed, ``record_patients`` those with a record among the ones read
    or added (every other patient with a record is in the ledger) and ``previous`` the state directory holding the
    ledger of the run before.
    """
    patients = set(record_patients)
    with open_ledger(previous) as ledger:
        due, dated, known = ledger.next_changes(end)
    patients |= known
    reasons = {STATE_CHANGED: patients & set(touched)}
    reasons[NEXT_CHANGE_DATE] = (patients & due) - reasons[STATE_CHANGED]
    reasons[NO_NEXT_CHANGE_DATE] = patients - dated - reasons[STATE_CHANGED] - reasons[NEXT_CHANGE_DATE]
    return Affected(reasons=reasons, total=len(patients))
