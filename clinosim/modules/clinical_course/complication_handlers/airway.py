"""Secures the airway (intubation) at the onset of a complication that requires it. It adds the airway
procedure and ventilator support to the generated stay.

A complication that requires intubation used to be ignored (Issue #3639); the action is now a
registered handler (Issue #4183).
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


def _applies(entry: dict[str, Any]) -> bool:
    """The complication declares an executed airway action (``complication_actions.yaml`` ``airway_actions``)."""
    return bool(airway_actions_of(entry))


def _run(event: ComplicationActionEvent, ctx: ComplicationActionContext) -> None:
    # The patient is then ventilated and in the ICU, unless already intubated or the
    # patient has declined intubation (asked only when not intubated).
    if not ctx.is_intubated and ctx.is_airway_escalation_allowed():
        count("complication.airway.secured")
        ctx.secure_airway(event.onset_datetime)


AIRWAY = ComplicationActionHandler(kind="airway", order=40, applies=_applies, run=_run)
