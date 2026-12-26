"""Which patients a resume has to recompute.

A patient is affected when

* anything the state holds about them changed while the forward loop ran (their person, records, profiles, visit day
  spans or newborn tracker entry), or
* their next change date (:mod:`clinosim.next_change`), stored with the run before, is on or before the new end date,
  or
* the ledger holds no next change date for them: a patient it does not know, or one whose dates were not collected.

The first rule compares a digest of each patient's objects before and after the loop. This is the one place that
marks a patient as touched: no step of the simulation has to keep a list, and a step added later is covered as long as
what it changes is in the state. An object that only looks different (rebuilt with equal content) costs a recompute and
nothing else.
"""

from __future__ import annotations

import hashlib
import pickle
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from clinosim.modules.newborn import perinatal_baseline_snapshot
from clinosim.simulator.state.ledger import open_ledger

# Why a patient is recomputed; a patient counts under the first of these that applies.
STATE_CHANGED = "state_changed"
NEXT_CHANGE_DATE = "next_change_date"
NO_NEXT_CHANGE_DATE = "no_next_change_date"
REASONS = (STATE_CHANGED, NEXT_CHANGE_DATE, NO_NEXT_CHANGE_DATE)


@dataclass
class Fingerprints:
    """A digest per patient of everything the state holds about them, and the patients that have a saved unit."""

    digests: dict[str, bytes] = field(default_factory=dict)
    units: set[str] = field(default_factory=set)


def patient_fingerprints(ctx: Any) -> Fingerprints:
    """Digest of every patient of the forward context ``ctx``: person, records, profiles, day spans, tracker entry.

    The objects of one patient are serialised together, so it also sees a change of which objects they share. Two
    digests are comparable only within one process, between objects that were not reloaded in between.
    """
    parts: dict[str, tuple[list, list, list]] = {}

    def of(patient_id: str) -> tuple[list, list, list]:
        return parts.setdefault(patient_id, ([], [], []))

    for record in ctx.patient_records:
        of(record.patient.patient_id)[0].append(record)
    for key, profile in ctx.patient_cache.items():
        of(key[0])[1].append((key, profile))
    for span_key, spans in ctx.visit_day_spans.items():
        of(span_key[0])[2].append((span_key, spans))
    tracker = perinatal_baseline_snapshot()
    out = Fingerprints(units=set(parts) | set(tracker))
    persons = ctx.population.persons
    for patient_id in persons.keys() | out.units:
        records, profiles, spans = parts.get(patient_id, ([], [], []))
        content = (persons.get(patient_id), records, profiles, spans, sorted(tracker.get(patient_id, ())))
        out.digests[patient_id] = hashlib.sha256(pickle.dumps(content, protocol=5)).digest()
    return out


def touched_patients(before: Fingerprints, after: Fingerprints) -> set[str]:
    """The patients that are new, gone or different in ``after``."""
    keys = before.digests.keys() | after.digests.keys()
    return {p for p in keys if before.digests.get(p) != after.digests.get(p)}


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

    ``touched`` are the patients the forward loop changed, ``record_patients`` those that have a record now and
    ``previous`` the state directory holding the ledger of the run before.
    """
    patients = set(record_patients)
    with open_ledger(previous) as ledger:
        due, dated = ledger.next_changes(end)
    reasons = {STATE_CHANGED: patients & set(touched)}
    reasons[NEXT_CHANGE_DATE] = (patients & due) - reasons[STATE_CHANGED]
    reasons[NO_NEXT_CHANGE_DATE] = patients - dated - reasons[STATE_CHANGED] - reasons[NEXT_CHANGE_DATE]
    return Affected(reasons=reasons, total=len(patients))
