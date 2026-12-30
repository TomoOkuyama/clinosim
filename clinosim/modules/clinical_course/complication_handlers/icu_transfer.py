"""Transfers the patient to the intensive care unit when a complication requires it. It adds the ICU
transfer to the generated stay.

The ICU transfer of a complication is now a registered handler (Issues #3555, #4183).
"""

from __future__ import annotations

from typing import Any

from clinosim.fired_counters import count
from clinosim.modules.clinical_course.complication_actions import airway_actions_of
from clinosim.modules.clinical_course.complication_handlers.context import (
    ComplicationActionContext,
    ComplicationActionEvent,
    ComplicationActionHandler,
)

_ICU_TRANSFER_ACTION = "icu_transfer"


def _declares_icu_transfer(entry: dict[str, Any]) -> bool:
    return _ICU_TRANSFER_ACTION in entry.get("actions", [])


def _applies(entry: dict[str, Any]) -> bool:
    """The complication declares an ICU transfer, or an airway action (the intubated patient goes to the ICU)."""
    return _declares_icu_transfer(entry) or bool(airway_actions_of(entry))


def _run(event: ComplicationActionEvent, ctx: ComplicationActionContext) -> None:
    # An airway complication transfers only an intubated patient: intubated before, or by the
    # airway handler of the same complication, which runs first.
    if _declares_icu_transfer(event.entry) or ctx.is_intubated:
        count("complication.icu_transfer")
        ctx.trigger_icu(event.day)


ICU_TRANSFER = ComplicationActionHandler(kind="icu_transfer", order=50, applies=_applies, run=_run)
