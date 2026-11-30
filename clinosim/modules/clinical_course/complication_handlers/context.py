"""The contract between the complication action handlers and the stay (Issue #4183, AD-72).

A handler is a ``ComplicationActionHandler``: a kind, an ``order`` and two functions,
``applies(entry)`` over the triggered complication entry and ``run(event, ctx)``. The
handlers do not import the simulator; the simulator passes a ``ComplicationActionContext``
that exposes exactly the capabilities the handlers use, implemented over the stay it runs.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from clinosim.seeding import text_seed
from clinosim.types.encounter import Order

OXYGEN_SUPPORT_NIV = "niv"
"""The ``kind`` of ``ComplicationActionContext.start_oxygen_support`` that starts non-invasive ventilation."""


@dataclass(frozen=True)
class ComplicationActionEvent:
    """One triggered complication on one hospital day."""

    entry: dict[str, Any]
    """The complication entry of the disease protocol, the plain dict as authored."""
    onset: datetime
    """The onset time of the complication (noon of its hospital day)."""
    day: int
    """The hospital day of the onset (0 = the admission day)."""


class ComplicationActionContext(Protocol):
    """What a handler may read and do on the stay; the simulator implements it.

    The orders are the stay's live list: a second complication of the same day sees what
    the first one changed.
    """

    @property
    def orders(self) -> list[Order]:
        """The stay's orders so far (live)."""
        ...

    @property
    def intubated(self) -> bool:
        """Whether the patient is intubated now (also by a handler run earlier for this complication)."""
        ...

    def airway_escalation_allowed(self) -> bool:
        """Whether the airway may be secured (the patient has not decided against intubation)."""
        ...

    def start_oxygen_support(self, kind: str, at: datetime) -> None:
        """Start the oxygen support ``kind`` (``OXYGEN_SUPPORT_NIV``) from ``at``."""
        ...

    def secure_airway(self, at: datetime) -> None:
        """Intubate and ventilate from ``at``."""
        ...

    def trigger_icu(self, day: int) -> None:
        """Mark ``day`` as a day an ICU-transfer complication began; the first such day is the transfer day."""
        ...


@dataclass(frozen=True)
class ComplicationActionHandler:
    """One kind of complication action, run for a triggered complication when ``applies(entry)``."""

    kind: str
    order: int
    applies: Callable[[dict[str, Any]], bool]
    run: Callable[[ComplicationActionEvent, ComplicationActionContext], None]


def complication_action_seed(kind: str, encounter_id: str, day: int, complication: str) -> int:
    """The named digest seed of a complication action kind's randomness (AD-72 point 3).

    A handler that draws builds its generator from this seed (``determinism.default_rng``), never
    from the stay's RNG; the salt names the kind, so a new kind adds no entry to ``seeding.py``.
    """
    return text_seed(f"complication-action:{kind}:{encounter_id}:{day}:{complication}")
