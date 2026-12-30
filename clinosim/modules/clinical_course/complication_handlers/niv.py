"""Starts non-invasive ventilation (mask-based breathing support) when a complication requires it. It
adds the ventilation support to the generated stay.

A complication that requires non-invasive ventilation used to be ignored (Issue #3705); the action
is now a registered handler (Issue #4183).
"""

from __future__ import annotations

from typing import Any

from clinosim.modules.clinical_course.complication_handlers.context import (
    OXYGEN_SUPPORT_NIV,
    ComplicationActionContext,
    ComplicationActionEvent,
    ComplicationActionHandler,
)
from clinosim.modules.critical_care.oxygen_course import load_oxygen_course_rules


def _applies(entry: dict[str, Any]) -> bool:
    """The complication declares the NIV start action of ``critical_care/reference_data/oxygen_course.yaml``."""
    return load_oxygen_course_rules().niv.start_action in entry.get("actions", [])


def _run(event: ComplicationActionEvent, ctx: ComplicationActionContext) -> None:
    ctx.start_oxygen_support(OXYGEN_SUPPORT_NIV, event.onset_datetime)


NIV = ComplicationActionHandler(kind="niv", order=30, applies=_applies, run=_run)
