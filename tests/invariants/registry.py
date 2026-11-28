"""The registry of record invariants (Issue #3983).

An invariant is a pure function ``check(view: RecordView) -> Iterable[Violation]``
over one structural CIF record, registered under a rule id. The families of
this package register theirs when the package is imported (``temporal``,
``medication``, ``labs``); a domain adds "my rule holds for every patient" by
writing its check in a module of this package and calling
``register_invariant`` there, then importing the module in
``tests/invariants/__init__.py``. A new rule enters the shrink-only baseline
at its current count (``python -m tests.invariants --write``) and may only go
down from there.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from tests.invariants.cif import RecordView


@dataclass(frozen=True)
class Violation:
    """One offending item: the rule, the encounter, the item (class and id),
    its time and the bound it breaks (a window or the time it must follow)."""

    rule: str
    encounter_id: str
    item: str
    time: str
    bound: str

    @property
    def key_text(self) -> str:
        """The item without its time (``administration <order>@<time>`` -> ``administration <order>``):
        the text of the ratchet content key, so a shifted time does not rename an entry."""
        return self.item.split("@")[0]


@dataclass(frozen=True)
class Invariant:
    rule: str
    description: str
    check: Callable[[RecordView], Iterable[Violation]]
    issue: str = ""
    """The open issue that covers today's violations of the rule, if any (``#N``)."""


INVARIANTS: dict[str, Invariant] = {}


def register_invariant(invariant: Invariant) -> None:
    if invariant.rule in INVARIANTS:
        raise ValueError(f"invariant {invariant.rule!r} is already registered")
    INVARIANTS[invariant.rule] = invariant


def rule_ids() -> tuple[str, ...]:
    return tuple(sorted(INVARIANTS))


def check_record(view: RecordView) -> list[Violation]:
    """Every violation of every registered invariant in one record."""
    return [v for rule in rule_ids() for v in INVARIANTS[rule].check(view)]
