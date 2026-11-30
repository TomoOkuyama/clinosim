"""The renal dose of an antibiotic decided when the order is placed (Issue #4179).

``decide_renal_dose_at_placement`` is the one call every placement site makes
(the daily loop's admission orders and starts, a complication's antibiotic, the
unknown-condition stay): the order's renal dose (``renal_antibiotic_dose``) is
decided for its first dose from what is known then, and for a drug whose label
fixes the first dose (``first_dose_unchanged``, e.g. US vancomycin, Issue
#3961) the written first dose is recorded on the order (``renal_first_dose``,
``renal_first_dose_name``). The MAR generator only charts the order. Draws
nothing.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any

from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalDoseContext,
    apply_renal_dose_at_placement,
    has_renal_dose_rule,
    keeps_first_dose,
)
from clinosim.types.encounter import Order, OrderStatus, OrderType

__all__ = ["decide_renal_dose_at_placement"]


def decide_renal_dose_at_placement(
    order: Order,
    patient: Any,
    admission_time: datetime,
    context: RenalDoseContext,
    *,
    dose_floor: datetime | None = None,
) -> None:
    """Decide the renal dose of a medication ``order`` as it is placed: for
    its first dose (``mar.earliest_dose_time``: the order time, not before
    ``dose_floor``), from the latest creatinine resulted by then, else the
    patient's home creatinine (``context.home_creatinine``). A drug whose
    label fixes the first dose keeps the written dose as its first dose: the
    dose given and the written name are recorded on the order, which states
    the adjusted regimen. A no-op for an order the MAR does not give as
    scheduled (not placed, a stop marker, a PRN order given on demand), an
    order without a renal dose rule and an order already decided. The caller
    leaves out a minor, dosed by weight instead (``pediatric_dose``)."""
    from clinosim.modules.order.engine import enrich_medication_order
    from clinosim.modules.order.mar import earliest_dose_time
    from clinosim.modules.order.mar_schedule import given_dose_text, is_triggered_prn
    from clinosim.modules.order.stop_marker import is_stop_marker

    if order.order_type != OrderType.MEDICATION or order.status != OrderStatus.PLACED or is_stop_marker(order):
        return
    if not has_renal_dose_rule(order, context.country):
        return
    enrich_medication_order(order)
    if is_triggered_prn(order):
        return
    written = replace(order)
    first_dose_at = earliest_dose_time(order, admission_time, dose_floor)
    if not apply_renal_dose_at_placement(order, patient, admission_time, first_dose_at, context):
        return
    if order.renal_dose_adjusted and keeps_first_dose(order, context.country):
        order.renal_first_dose = given_dose_text(written, patient)
        order.renal_first_dose_name = written.display_name
