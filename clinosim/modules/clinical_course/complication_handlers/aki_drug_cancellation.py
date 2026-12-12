"""Cancels the medications that are contraindicated when an acute kidney injury develops as a
complication. It marks the affected medication orders as cancelled in the generated stay.

Contraindicated medications cancelled when an acute kidney injury develops as a complication (Issue #4183).

The complication name and the drug are literals here until a behavior-changing issue declares
them in YAML (AD-72 point 4). The orders are set to ``CANCELLED``, not stopped with a stop marker.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes.drugs import has_drug
from clinosim.fired_counters import count
from clinosim.modules.clinical_course.complication_handlers.context import (
    ComplicationActionContext,
    ComplicationActionEvent,
    ComplicationActionHandler,
)
from clinosim.types.encounter import OrderStatus, OrderType


def _applies(entry: dict[str, Any]) -> bool:
    return entry.get("name", "unknown") == "acute_kidney_injury"


def _run(event: ComplicationActionEvent, ctx: ComplicationActionContext) -> None:
    for o in ctx.orders:
        if o.order_type == OrderType.MEDICATION and o.status == OrderStatus.PLACED:
            if has_drug([o], "metformin"):
                count("complication.aki.metformin_cancelled")
                o.status = OrderStatus.CANCELLED


AKI_DRUG_CANCELLATION = ComplicationActionHandler(kind="aki_drug_cancellation", order=60, applies=_applies, run=_run)
