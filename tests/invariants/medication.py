"""Medication invariants (Issue #3983; the medication-lifecycle spec, principle 2).

* ``medication.administration_before_order`` - no dose is charted before its
  order's time (spec §4, "No administration precedes its order").
* ``medication.administration_after_order_end`` - no dose is charted after the
  ``end_datetime`` of its order (spec §5: "no administrations after it").
* ``medication.administration_before_period_start`` - no dose is charted before
  the stated start of its order's period when that start is later than the order
  (``administration_start`` in CIF, the maintenance order of a loading dose; the
  ``boundsPeriod.start`` of the dosage timing in FHIR).
* ``medication.administration_after_discontinue`` - after a stop marker
  (``DISCONTINUE: <drug>``) of a drug in an encounter, no dose of an order of
  that drug written before the marker is charted at or after it; a later new
  order of the drug may be given.
* ``medication.ingredient_running_twice`` - one order per drug runs at a time in
  an encounter (spec §5, "One active order per drug"): two orders of one catalog
  drug overlap unless the later records the earlier as its ``prior_order_id``.
  An order runs from its time to its ``end_datetime``, the first stop marker of
  its drug after it, or the end of its encounter, whichever is first. One-time
  doses, cancelled orders and stop markers are not running orders.
* ``medication.stop_before_stopped_order`` - a stop marker is not dated before
  the order it names as stopped (``stops_order_id``): a marker ends only the
  orders placed before it (Issue #4195), so one dated earlier stops nothing and
  the doses of the order it names go on (Issue #4336).
* ``medication.repeat_of_running_order`` - no order repeats the running order of
  its drug (spec section 3, Issues #4083 / #4339): a later order of one drug with
  the same regimen (dose, dose unit, route, frequency; in FHIR the first
  dosage's dose or rate, route and timing) placed while the earlier still runs
  (not ended before it, no stop marker of the drug between them) changes nothing.
  An order ended at the later order's time by the supersede pass still runs
  then. One-time doses, cancelled orders, stop markers and orders without a
  stated dose are not compared.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from tests.invariants.cif import RecordView, administration_time, is_stop_marker, iso, parse_time
from tests.invariants.registry import Invariant, Violation, register_invariant


def _medication_orders(view: RecordView) -> list[dict[str, Any]]:
    return [o for o in view.record.get("orders") or [] if o.get("order_type") == "medication"]


def _stops(view: RecordView) -> dict[tuple[str, str], list[datetime]]:
    """(encounter id, drug id) -> sorted times of the stop markers of that drug."""
    stops: dict[tuple[str, str], list[datetime]] = defaultdict(list)
    for o in _medication_orders(view):
        at = parse_time(o.get("ordered_datetime"))
        if is_stop_marker(o) and o.get("drug_id") and at is not None:
            stops[(str(o.get("encounter_id") or ""), str(o["drug_id"]))].append(at)
    return {k: sorted(v) for k, v in stops.items()}


def _stop_after(stops: dict[tuple[str, str], list[datetime]], order: dict[str, Any]) -> datetime | None:
    at = parse_time(order.get("ordered_datetime"))
    key = (str(order.get("encounter_id") or ""), str(order.get("drug_id") or ""))
    return next((t for t in stops.get(key, []) if at is not None and t > at), None)


def administration_violations(view: RecordView) -> Iterator[Violation]:
    stops = _stops(view)
    for mar in view.record.get("medication_administrations") or []:
        at = administration_time(mar)
        oid = str(mar.get("order_id") or "")
        order = view.orders.get(oid)
        if at is None or order is None:
            continue
        eid = str(order.get("encounter_id") or view.primary_id)
        item = f"administration {oid}@{iso(at)}"
        ordered = parse_time(order.get("ordered_datetime"))
        if ordered is not None and at < ordered:
            yield Violation("medication.administration_before_order", eid, item, iso(at), f">= {iso(ordered)}")
        start = parse_time(order.get("administration_start"))
        if start is not None and at < start:
            yield Violation("medication.administration_before_period_start", eid, item, iso(at), f">= {iso(start)}")
        end = parse_time(order.get("end_datetime"))
        if end is not None and at > end:
            yield Violation("medication.administration_after_order_end", eid, item, iso(at), f"<= {iso(end)}")
        stop = None if is_stop_marker(order) else _stop_after(stops, order)
        if stop is not None and at >= stop:
            yield Violation("medication.administration_after_discontinue", eid, item, iso(at), f"< {iso(stop)}")


def running_twice_violations(view: RecordView) -> Iterator[Violation]:
    stops = _stops(view)
    by_drug: dict[tuple[str, str], list[tuple[datetime, datetime, dict[str, Any]]]] = defaultdict(list)
    for o in _medication_orders(view):
        start = parse_time(o.get("ordered_datetime"))
        eid = str(o.get("encounter_id") or "")
        window = view.windows.get(eid)
        if (
            start is None
            or not o.get("drug_id")
            or is_stop_marker(o)
            or o.get("single_dose")
            or o.get("status") == "cancelled"
            or window is None
        ):
            continue
        ends = [t for t in (parse_time(o.get("end_datetime")), _stop_after(stops, o), window.end) if t is not None]
        by_drug[(eid, str(o["drug_id"]))].append((start, min(ends), o))
    for (eid, drug), runs in by_drug.items():
        runs.sort(key=lambda r: (r[0], str(r[2].get("order_id"))))
        for i, (_, a_end, a) in enumerate(runs):
            for b_start, _, b in runs[i + 1 :]:
                if b_start < a_end and b.get("prior_order_id") != a.get("order_id"):
                    yield Violation(
                        "medication.ingredient_running_twice",
                        eid,
                        f"{drug} {a.get('order_id')}+{b.get('order_id')}",
                        iso(b_start),
                        f"< {iso(a_end)}",
                    )


def stop_before_stopped_order_violations(view: RecordView) -> Iterator[Violation]:
    for marker in _medication_orders(view):
        target = view.orders.get(str(marker.get("stops_order_id") or "")) if is_stop_marker(marker) else None
        at = parse_time(marker.get("ordered_datetime"))
        ordered = parse_time(target.get("ordered_datetime")) if target is not None else None
        if at is not None and ordered is not None and at < ordered:
            yield Violation(
                "medication.stop_before_stopped_order",
                str(target.get("encounter_id") or marker.get("encounter_id") or view.primary_id),
                f"stop {marker.get('order_id')}@{iso(at)}",
                iso(at),
                f">= {iso(ordered)} ({target.get('order_id')})",
            )


def _regimen(order: dict[str, Any]) -> Any:
    """The regimen an order states (the FHIR reader gives ``regimen``), None without a dose."""
    if "regimen" in order:
        return order["regimen"]
    if order.get("dose_quantity") is None:
        return None
    return [
        order.get("dose_quantity"),
        str(order.get("dose_unit") or "").lower(),
        str(order.get("route") or "").upper(),
        str(order.get("frequency") or "").upper(),
    ]


def repeat_violations(view: RecordView) -> Iterator[Violation]:
    stops = _stops(view)
    by_drug: dict[tuple[str, str], list[tuple[datetime, dict[str, Any]]]] = defaultdict(list)
    for o in _medication_orders(view):
        start = parse_time(o.get("ordered_datetime"))
        if (
            start is None
            or not o.get("drug_id")
            or is_stop_marker(o)
            or o.get("single_dose")
            or o.get("status") == "cancelled"
            or _regimen(o) is None
        ):
            continue
        by_drug[(str(o.get("encounter_id") or ""), str(o["drug_id"]))].append((start, o))
    for (eid, drug), orders in by_drug.items():
        orders.sort(key=lambda r: (r[0], str(r[1].get("order_id"))))
        for j, (b_start, b) in enumerate(orders):
            for _, a in orders[:j]:
                end = parse_time(a.get("end_datetime"))
                stop = _stop_after(stops, a)
                if (end is None or end >= b_start) and (stop is None or stop > b_start) and _regimen(a) == _regimen(b):
                    yield Violation(
                        "medication.repeat_of_running_order",
                        eid,
                        f"{drug} {a.get('order_id')}+{b.get('order_id')}",
                        iso(b_start),
                        "a new regimen or a stop before it",
                    )
                    break


def _only(rule: str, check):
    def run(view: RecordView) -> Iterator[Violation]:
        return (v for v in check(view) if v.rule == rule)

    return run


for _rule, _desc, _issue in (
    ("medication.administration_before_order", "a dose is charted before its order", ""),
    ("medication.administration_after_order_end", "a dose is charted after its order ended", ""),
    (
        "medication.administration_before_period_start",
        "a dose is charted before the stated start of its order's period",
        "",
    ),
    ("medication.administration_after_discontinue", "a dose is charted after a stop marker of its drug", "#4015"),
):
    register_invariant(Invariant(_rule, _desc, _only(_rule, administration_violations), _issue))
register_invariant(
    Invariant(
        "medication.ingredient_running_twice",
        "two orders of one drug run at once and the later does not replace the earlier",
        running_twice_violations,
    )
)
register_invariant(
    Invariant(
        "medication.stop_before_stopped_order",
        "a stop marker is dated before the order it names as stopped",
        stop_before_stopped_order_violations,
    )
)
register_invariant(
    Invariant(
        "medication.repeat_of_running_order",
        "an order repeats the regimen of the running order of its drug",
        repeat_violations,
    )
)
