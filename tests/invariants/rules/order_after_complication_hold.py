"""``medication.order_after_complication_hold`` (Issue #4385).

A complication's hold or stop marker (a stop marker whose ``stop_reason`` is
``complication_hold`` or ``complication_stop``) holds, for the rest of its
encounter, each class of the drug it stops that a stop action of that reason
lists (``complication_actions.yaml`` ``stop_actions``: the anticoagulant of a
bleed's ``hold_anticoagulation``, the antibiotic of a C. difficile colitis's
``stop_offending_antibiotic``). No medication order of a drug of a held class,
other than one of the action's ``spared_classes``, is dated after the marker in
the same encounter unless a rule names the restart. The only such rule is a
complication's own treatment (its treatment action, ordered with its
``blocked_by`` check; ``COMPTX`` in the order id). The FHIR reader carries no
``stop_reason``, so the rule reads CIF only.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from clinosim.codes.drugs import drug_classes
from clinosim.modules._shared import COMPLICATION_TREATMENT_ORDER_ID_MARKER
from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules
from tests.invariants.cif import RecordView, is_stop_marker, iso, parse_time
from tests.invariants.registry import Invariant, Violation, register_invariant

RULE = "medication.order_after_complication_hold"
_REASONS = ("complication_hold", "complication_stop")


def _held(marker: dict[str, Any]) -> tuple[set[str], set[str]]:
    """(held classes, spared classes) of a complication's stop marker; empty for another order."""
    if not is_stop_marker(marker) or marker.get("stop_reason") not in _REASONS:
        return set(), set()
    classes = set(drug_classes(str(marker.get("drug_id") or "")))
    for spec in load_complication_action_rules().stop_actions.values():
        if spec.stop_reason == marker.get("stop_reason") and set(spec.classes) & classes:
            return set(spec.classes) & classes, set(spec.spared_classes)
    return set(), set()


def violations(view: RecordView) -> Iterator[Violation]:
    orders = [o for o in view.record.get("orders") or [] if o.get("order_type") == "medication"]
    holds = [(m, parse_time(m.get("ordered_datetime")), *_held(m)) for m in orders]
    holds = [h for h in holds if h[1] is not None and h[2]]
    if not holds:
        return
    for order in orders:
        at = parse_time(order.get("ordered_datetime"))
        oid = str(order.get("order_id") or "")
        if (
            at is None
            or is_stop_marker(order)
            or order.get("status") == "cancelled"
            or COMPLICATION_TREATMENT_ORDER_ID_MARKER in oid
        ):
            continue
        classes = set(drug_classes(str(order.get("drug_id") or "")))
        eid = str(order.get("encounter_id") or "")
        for marker, marker_at, held, spared in holds:
            if (
                str(marker.get("encounter_id") or "") == eid
                and marker_at is not None
                and at > marker_at
                and classes & held
                and not classes & spared
            ):
                yield Violation(
                    RULE,
                    eid or view.primary_id,
                    f"order {oid}@{iso(at)}",
                    iso(at),
                    f"< {iso(marker_at)} ({marker.get('order_id')})",
                )
                break


register_invariant(
    Invariant(
        RULE,
        "an order of a drug class a complication held is placed after the hold in the same encounter",
        violations,
    )
)
