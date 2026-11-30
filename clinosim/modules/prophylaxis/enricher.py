"""POST_ENCOUNTER enricher: emit DVT prophylaxis order for IMP encounters ≥ 48 h.

Order 75 — after ``device`` (70), before ``hai`` (80). Runs per-record.

Determinism: no RNG. Skip decision is a pure function of state; the emitted
Order is deterministic given the encounter admission_datetime.

Issue #2607: the order's administrations (at the regimen's
``administration_hours`` every day until discharge, or until the order that
replaces it, by a nurse of the encounter's ward) are added with it.
Issue #3449: the regimen follows ``ctx.config.country`` and the renal function.
Issue #4299: a bleed hold of the planned prophylaxis, written during the stay's
loop before this order exists, is given the order it stops.

RNG-preservation: this enricher draws from no RNG at all — neither the
master RNG nor a sub-RNG (``ENRICHER_SEED_OFFSETS["prophylaxis"]`` is
reserved but unused).
"""

from __future__ import annotations

import logging
from typing import Any

from clinosim.modules.prophylaxis.engine import build_dvt_prophylaxis_orders

logger = logging.getLogger(__name__)


def enrich_prophylaxis(ctx: Any) -> None:
    """POST_ENCOUNTER enricher entrypoint.

    Walks ``ctx.records`` and, for each IMP record with LOS ≥ 48 h that
    is not on therapeutic anticoagulation and does not carry a
    bleeding / delivery / active-DVT contraindication, appends a
    DVT prophylaxis Order to ``record.orders``.
    """
    records = getattr(ctx, "records", None) or []
    country = str(getattr(getattr(ctx, "config", None), "country", "") or "")
    for record in records:
        try:
            new_orders = build_dvt_prophylaxis_orders(record=record, country=country)
        except Exception:  # pragma: no cover — defensive
            logger.exception("prophylaxis enricher failed on record; continuing")
            continue
        if not new_orders:
            continue
        existing = getattr(record, "orders", None)
        if existing is None:
            record.orders = list(new_orders)
        else:
            existing.extend(new_orders)
        _name_stopped_prophylaxis(record.orders, new_orders)
        _administer(record, new_orders, getattr(ctx, "roster", None), country)


def _name_stopped_prophylaxis(orders: list[Any], placed: list[Any]) -> None:
    """Give every stop marker of the prophylaxis drug that names no order the
    prophylaxis order it ends (Issue #4299).

    A bleeding complication holds the planned prophylaxis during the stay's
    loop, before ``placed`` exists, so its marker is written with an empty
    ``stops_order_id``. The order it ends is the last order of the drug's
    course running at the marker's time, read in time order over the orders
    placed strictly before the marker
    (``medication_course.medication_courses_in_time_order``, the course the
    post-encounter stop flip ends); only an order of ``placed`` is named.
    A marker placed before the prophylaxis order (an admission hold) names
    none. Draws nothing.
    """
    from clinosim.codes.drugs import drug_key
    from clinosim.fired_counters import count
    from clinosim.modules.order.medication_course import medication_courses_in_time_order
    from clinosim.modules.order.stop_marker import is_stop_marker, stopped_drug

    keys = {drug_key(o.drug_id or o.display_name) for o in placed}
    placed_ids = {id(o) for o in placed}
    for marker in orders:
        if not is_stop_marker(marker) or marker.stops_order_id:
            continue
        key = drug_key(stopped_drug(marker))
        if key not in keys:
            continue
        before = [o for o in orders if o.ordered_datetime < marker.ordered_datetime]
        course = next(
            (c for c in medication_courses_in_time_order(before) if c.stop is None and c.drug_id == key), None
        )
        ended = course.orders[-1] if course is not None and id(course.orders[-1]) in placed_ids else None
        count("prophylaxis.hold_marker.named_order", when=ended is not None)
        count("prophylaxis.hold_marker.no_order", when=ended is None)
        if ended is not None:
            marker.stops_order_id = ended.order_id


def _administer(record: Any, orders: list[Any], roster: Any, country: str) -> None:
    """Give the prophylaxis at the regimen's times from each order until the
    order that replaces it, or discharge (Issues #2607, #3449)."""
    from clinosim.modules.order.placed_order_mar import administrations_for, daily_times, stable_nurse
    from clinosim.modules.prophylaxis.engine import dvt_regimen

    enc = (getattr(record, "encounters", None) or [None])[0]
    discharge = getattr(enc, "discharge_datetime", None) if enc is not None else None
    if discharge is None:
        return
    hours = dvt_regimen(country)["administration_hours"]
    mars = getattr(record, "medication_administrations", None)
    if mars is None:
        mars = []
        record.medication_administrations = mars
    for order in orders:
        nurse = stable_nurse(
            roster,
            order.order_id,
            ward=str(getattr(enc, "ward_id", "") or ""),
            department=str(getattr(enc, "department_id", "") or ""),
        )
        until = order.end_datetime or discharge
        times = sorted(t for hour in hours for t in daily_times(order.ordered_datetime, until, int(hour)))
        mars.extend(administrations_for(order, times, nurse))
