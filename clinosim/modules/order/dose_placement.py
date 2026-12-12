"""Decides the dose of an order at the moment it is placed, so the administration record only charts
it: every placement site of the daily loop calls decide_dose_at_placement. A child's order is dosed
by weight, and the renal dose of an antibiotic is decided for adults only. It draws nothing and
sets the doses in generated orders.

The dose of an order decided when it is placed (Issues #4179, #4340, #4427).

``decide_dose_at_placement`` is the one call every placement site of the daily
loop makes (the admission orders, the starts, the escalation, a complication's
orders, the antithrombotic plan), and the unknown-condition stay for its
supportive orders (Issue #4427): an order leaves its placement with the dose
that is given, and the MAR generator only charts it. A minor's medication
order is dosed by weight (``pediatric_dose.dose_orders_for_child``, Issue
#3004) and nothing else: the renal dose of an antibiotic
(``renal_placement.decide_renal_dose_at_placement``) is decided for an adult
only, as the weight-based dose is the dose a child is given. Draws nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from clinosim.modules.order.pediatric_dose import ChildDosing, dose_orders_for_child
from clinosim.modules.order.renal_placement import decide_renal_dose_at_placement
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, has_renal_dose_rule
from clinosim.types.encounter import Order, OrderType

__all__ = ["decide_dose_at_placement"]


def decide_dose_at_placement(
    order: Order,
    patient: Any,
    admission_time: datetime,
    renal_context: Callable[[], RenalDoseContext],
    *,
    child: ChildDosing | None,
    country: str,
    dose_floor: datetime | None = None,
) -> None:
    """Decide the dose of a medication ``order`` as it is placed. A minor
    (``child``): the weight-based dose, and no renal dose. An adult: the renal
    dose of an antibiotic with a renal dose rule, from ``renal_context()``
    (called only for such an order). A no-op for an order that is not a
    medication and for an order already decided (both decisions are
    idempotent)."""
    if order.order_type != OrderType.MEDICATION:
        return
    if child is not None:
        dose_orders_for_child([order], child)
        return
    if not has_renal_dose_rule(order, country):
        return
    decide_renal_dose_at_placement(order, patient, admission_time, renal_context(), dose_floor=dose_floor)
