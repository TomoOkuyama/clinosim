"""Which patients a resume has to recompute.

A patient is affected when

* anything the state holds about them changed while the forward loop ran (:meth:`.store.StateUnits.changes`), or
* their next change date (:mod:`clinosim.next_change`), stored with the run before, is on or before the new end date,
  or
* the ledger holds no next change date for them: a patient it does not know, or one whose dates were not collected.

No step of the simulation has to keep a list of what it changes. An object that only looks different (rebuilt with
equal content) costs a recompute and nothing else.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from clinosim.simulator.state.ledger import open_ledger

# Why a patient is recomputed; a patient counts under the first of these that applies.
STATE_CHANGED = "state_changed"
NEXT_CHANGE_DATE = "next_change_date"
NO_NEXT_CHANGE_DATE = "no_next_change_date"
REASONS = (STATE_CHANGED, NEXT_CHANGE_DATE, NO_NEXT_CHANGE_DATE)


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
