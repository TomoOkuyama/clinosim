"""``medication.renal_change_after_class_switch`` (Issue #4651).

A renal dose change names the running order it stops (``stops_order_id`` of a marker with the stop
reason ``renal_dose_change``). When a class switch had already replaced that order (the supersede
pass ends it as ``superseded``, or ``superseded_with_another``), the change brought the replaced
drug back beside its replacement: the daily renal review reads the orders as they stand in the day
loop and must not review a drug a switch has replaced. The marker of a review before the switch
leaves the order ended by the marker (reason ``renal_dose_change``), so it is not reported. CIF
only: the FHIR reader carries no ``stop_reason``.
"""

from __future__ import annotations

from collections.abc import Iterator

from clinosim.modules.order.stop_marker import (
    STOP_REASON_RENAL_DOSE_CHANGE,
    STOP_REASON_SUPERSEDED,
    STOP_REASON_SUPERSEDED_WITH_ANOTHER,
)
from tests.invariants.cif import RecordView, is_stop_marker
from tests.invariants.registry import Invariant, Violation, register_invariant

RULE = "medication.renal_change_after_class_switch"

_SWITCH_REASONS = frozenset({STOP_REASON_SUPERSEDED, STOP_REASON_SUPERSEDED_WITH_ANOTHER})


def violations(view: RecordView) -> Iterator[Violation]:
    orders = [o for o in view.record.get("orders") or [] if o.get("order_type") == "medication"]
    by_id = {str(o.get("order_id") or ""): o for o in orders}
    for marker in orders:
        if marker.get("stop_reason") != STOP_REASON_RENAL_DOSE_CHANGE or not is_stop_marker(marker):
            continue
        stopped = by_id.get(str(marker.get("stops_order_id") or ""))
        if stopped is None or stopped.get("stop_reason") not in _SWITCH_REASONS:
            continue
        yield Violation(
            RULE,
            str(marker.get("encounter_id") or view.primary_id),
            f"order {stopped.get('order_id')} ({stopped.get('stop_reason')})",
            str(marker.get("ordered_datetime") or ""),
            "a renal dose change stops an order a class switch had already replaced",
        )


register_invariant(
    Invariant(
        RULE,
        "a renal dose change does not stop an order that a class switch already replaced",
        violations,
    )
)
