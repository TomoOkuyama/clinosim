"""``medication.replaced_stop_named_by_successor`` (Issue #4614).

Every key of ``STOP_REASONS`` has a class in ``order/reference_data/stop_reasons.yaml``:
``replaced`` (another order takes the stopped order's place) or ``ended``. A stopped
medication order whose ``stop_reason`` is of class ``replaced`` is named by exactly one
order of the record in its ``prior_order_id`` (exported as
``MedicationRequest.priorPrescription``): the order that replaces it, of the same drug
(a new dose) or of another (a class switch, the therapeutic anticoagulant after the
prophylaxis, the subcutaneous insulin after the infusion). The FHIR reader carries no
``stop_reason``, so the rule reads CIF only.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

from clinosim.modules.order.stop_marker import REPLACED_STOP_REASONS
from tests.invariants.cif import RecordView, is_stop_marker
from tests.invariants.registry import Invariant, Violation, register_invariant

RULE = "medication.replaced_stop_named_by_successor"


def violations(view: RecordView) -> Iterator[Violation]:
    orders = [o for o in view.record.get("orders") or [] if o.get("order_type") == "medication"]
    stopped = [
        o
        for o in orders
        if o.get("status") == "stopped" and o.get("stop_reason") in REPLACED_STOP_REASONS and not is_stop_marker(o)
    ]
    if not stopped:
        return
    named = Counter(str(o.get("prior_order_id") or "") for o in orders)
    for order in stopped:
        oid = str(order.get("order_id") or "")
        n = named[oid]
        if n != 1:
            yield Violation(
                RULE,
                str(order.get("encounter_id") or view.primary_id),
                f"order {oid} ({order.get('stop_reason')})",
                str(order.get("ordered_datetime") or ""),
                f"named by exactly 1 successor, named by {n}",
            )


register_invariant(
    Invariant(
        RULE,
        "a stopped order whose reason is replaced is named by exactly one successor's prior_order_id",
        violations,
    )
)
