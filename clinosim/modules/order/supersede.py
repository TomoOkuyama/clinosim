"""Supersedes earlier medication orders: when a new order is for a drug that already has an active
order (or a listed class switch), the earlier order stops at the new order's time, its later
administrations are dropped and the new order is linked to it. A duplicate placed at the same time
is cancelled. It sets order status and the prior-prescription links in the generated output.

A POST_ENCOUNTER enricher: within each record, a medication order for a drug
that already has an active order (or a class switch listed in
``reference_data/medication_supersede.yaml``) stops the earlier order at the
new order's time, drops the earlier order's administrations from then on, and
links the new order to it (``Order.prior_order_id`` →
``MedicationRequest.priorPrescription``). A dose of the earlier order in the
switch's administration slot (``SWITCH_SLOT_WINDOW_MINUTES`` before the switch)
is replaced by the new drug's dose. An order that would supersede one placed
at the same time is a duplicate of it: it is cancelled and its
administrations dropped (Issue #2983), unless their stated administration
periods do not overlap: an IV course and the oral step-down written with
it to start at the course's end are a sequence (Issue #4095).

Runs after the daily loop, like ``discontinue_flip``: the per-day MAR
generation has finished, so stopping an order here moves no random draw
(AD-16). RNG-free.

See Issue #2615.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from functools import cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator

from clinosim.codes.drugs import all_drug_ids, drug_classes, drug_ref, get_drug
from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.modules.order._supersede_thresholds import SWITCH_SLOT_WINDOW_MINUTES
from clinosim.modules.order.stop_marker import (
    STOP_REASON_RENAL_DOSE_CHANGE,
    STOP_REASON_SUPERSEDED,
    STOP_REASON_SUPERSEDED_WITH_ANOTHER,
    is_stop_marker,
    is_stop_marker_lenient,
    is_stop_order_id_lenient,
    stop_order,
    stopped_drug,
)
from clinosim.types.encounter import OrderStatus, OrderType

_REF = Path(__file__).parent / "reference_data" / "medication_supersede.yaml"
_STAY_TYPES = frozenset({"inpatient", "icu", "rehab_inpatient"})


def _check_class(name: str) -> str:
    """``name`` is a class of some catalog drug (else the rule never fires)."""
    if name not in {c for d in all_drug_ids() for c in drug_classes(d)}:
        raise ValueError(f"drug class {name!r} is not a class of any catalog drug")
    return name


class _ClassSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_class: StrictStr
    stops: list[StrictStr] = Field(min_length=1)

    @field_validator("new_class")
    @classmethod
    def _new_class_known(cls, v: str) -> str:
        return _check_class(v)

    @field_validator("stops")
    @classmethod
    def _stops_known(cls, v: list[str]) -> list[str]:
        return [_check_class(c) for c in v]


class MedicationSupersede(BaseModel):
    """Shape of ``medication_supersede.yaml``."""

    model_config = ConfigDict(extra="forbid")

    class_switches: list[_ClassSwitch] = []
    prn_markers: list[Annotated[StrictStr, Field(min_length=1)]] = Field(min_length=1)


@cache
def _load_supersede_config() -> dict[str, Any]:
    return load_validated_yaml(_REF, MedicationSupersede)


@cache
def _class_switches() -> tuple[tuple[str, frozenset[str]], ...]:
    rules = (_load_supersede_config() or {}).get("class_switches") or []
    return tuple((str(r["new_class"]), frozenset(str(c) for c in r["stops"])) for r in rules)


@cache
def _prn_markers() -> tuple[str, ...]:
    return tuple(str(m) for m in (_load_supersede_config() or {}).get("prn_markers") or ("PRN",))


def _drug_id(order: Any) -> str:
    return str(getattr(order, "drug_id", "") or "") or drug_ref(str(getattr(order, "display_name", "") or ""))


def _classes(drug_id: str) -> frozenset[str]:
    """The drug's catalog classes with their dotted ancestors
    (``antibiotic.penicillin.bli_combination`` is also ``antibiotic.penicillin``)."""
    return frozenset(drug_classes(drug_id)) if drug_id and get_drug(drug_id) is not None else frozenset()


def _supersedes(new_id: str, old_id: str) -> bool:
    """True when an order for ``new_id`` replaces an active order for ``old_id``."""
    if new_id == old_id:
        return True
    new_classes, old_classes = _classes(new_id), _classes(old_id)
    return any(new in new_classes and old_classes & stops for new, stops in _class_switches())


def drug_supersedes(new_id: str, old_id: str) -> bool:
    """Whether an order of the drug ``new_id`` replaces a running order of ``old_id`` (the same drug, or
    a class switch of ``medication_supersede.yaml``); the public form of the rule the supersede pass
    uses, for a reader that asks it before an order is written (Issue #4717)."""
    return _supersedes(new_id, old_id)


def _is_prescription(order: Any) -> bool:
    if getattr(order, "order_type", None) != OrderType.MEDICATION:
        return False
    if is_stop_order_id_lenient(order):
        return False
    marker = is_stop_marker_lenient(order)
    count("stop_marker.is_prescription.marker", when=marker)
    return not marker


def is_as_needed(order: Any) -> bool:
    """An as-needed order: ``frequency`` or the order text carries a ``prn_markers`` entry."""
    text = f"{getattr(order, 'frequency', '') or ''} {getattr(order, 'display_name', '') or ''}".upper()
    return any(marker.upper() in text for marker in _prn_markers())


def _is_one_time(order: Any) -> bool:
    """A one-time dose (pre-operative prophylaxis): given once next to the
    ongoing regimen, it replaces nothing (Issue #2983)."""
    return bool(getattr(order, "single_dose", False)) or str(getattr(order, "frequency", "") or "").lower() in (
        "once",
        "stat",
    )


def can_replace_each_other(a: Any, b: Any) -> bool:
    """True when one of the medication orders ``a``, ``b`` would stop the other
    as a switch or a re-order (:func:`_supersedes`): the same drug, or two
    agents of one switch rule (two beta-lactams). Used to leave out an order
    the stay's active regimen already covers (Issue #3392)."""
    a_id, b_id = _drug_id(a), _drug_id(b)
    return bool(a_id and b_id and (_supersedes(a_id, b_id) or _supersedes(b_id, a_id)))


def class_switch_replacement(old: Any, orders: list[Any], *, until: datetime | None = None) -> Any | None:
    """The placed order of another drug that a class switch makes replace the medication order
    ``old`` (Issue #4651), or ``None``: a scheduled prescription of the same encounter ordered
    after ``old`` (and at or before ``until`` when given), not cancelled and not a one-time dose,
    of a drug ``old``'s drug is switched to (:func:`_supersedes`, the rule the supersede pass
    stops ``old`` by after the stay). The day loop asks it so that it does not write a new
    order of a drug the switch has already replaced, which the supersede pass cannot end
    afterwards (it stops the replaced order, not the order written for it later). Draws nothing."""
    old_id = _drug_id(old)
    if not old_id or _is_one_time(old) or getattr(old, "ordered_datetime", None) is None:
        return None
    for new in orders:
        new_id = _drug_id(new)
        when = getattr(new, "ordered_datetime", None)
        if (
            new is old
            or not new_id
            or new_id == old_id
            or when is None
            or when <= old.ordered_datetime
            or (until is not None and when > until)
            or getattr(new, "encounter_id", None) != getattr(old, "encounter_id", None)
            or new.status == OrderStatus.CANCELLED
            or not _is_prescription(new)
            or _is_one_time(new)
            or is_as_needed(new) != is_as_needed(old)
        ):
            continue
        if _supersedes(new_id, old_id):
            return new
    return None


def drop_doses_after_stop(orders: list[Any], administrations: list[Any]) -> list[Any]:
    """End every order at the first stop marker of its drug after it (Issues
    #3864, #4015). A stop marker (``MED_STOP_ORDER_ID_MARKER`` id, ``DISCONTINUE:
    <drug>`` text) is written by a disease-course ``stop:`` entry, the stroke
    antithrombotic plan or a complication (``COMPLICATION_HOLD_ORDER_ID_MARKER``);
    each order of that drug placed before the marker ends at the marker's time
    (``end_datetime``) and its doses charted from then on are removed. A later
    new order of the drug runs until its own stop; a one-time dose, and a stated
    course that ended before the stop, keep their own end. The daily MAR is generated
    before the stop is applied and is not re-drawn, so stopping here moves no
    random draw. Returns the administrations kept; RNG-free."""
    stops: dict[str, list[Any]] = {}
    for o in orders:
        display = str(getattr(o, "display_name", "") or "")
        if (
            getattr(o, "order_type", None) == OrderType.MEDICATION
            and is_stop_order_id_lenient(o)
            and is_stop_marker(display)
            and getattr(o, "ordered_datetime", None) is not None
        ):
            ref = drug_ref(stopped_drug(display))
            count("stop_marker.drop_doses_after_stop.marker", when=bool(ref))
            if ref:
                stops.setdefault(ref, []).append(o.ordered_datetime)
    if not stops:
        return administrations
    cut_of: dict[str, Any] = {}
    for o in orders:
        if not _is_prescription(o) or _is_one_time(o) or getattr(o, "ordered_datetime", None) is None:
            continue
        cut = min((t for t in stops.get(_drug_id(o), ()) if t > o.ordered_datetime), default=None)
        if cut is not None:
            cut_of[o.order_id] = (o, cut)
    kept, cut_short = [], set()
    for mar in administrations:
        oid = getattr(mar, "order_id", "")
        when = getattr(mar, "actual_datetime", None) or getattr(mar, "scheduled_datetime", None)
        if oid in cut_of and when is not None and when >= cut_of[oid][1]:
            cut_short.add(oid)
            continue
        kept.append(mar)
    for oid, (o, cut) in cut_of.items():
        # A stated course already over before the stop keeps its own end.
        if getattr(o, "duration_days", None) and oid not in cut_short:
            continue
        if getattr(o, "end_datetime", None) is None or o.end_datetime > cut:
            o.end_datetime = cut
    return kept


def _stated_period(order: Any) -> tuple[datetime, datetime | None]:
    """The administration period an order states when it is written: from its
    time, or ``administration_start`` when later, until ``administration_end`` (a
    lead-in's stated stop, Issue #4088) or else for its stated course
    (``duration_days`` calendar days from the day it starts, the course
    ``generate_mar`` gives); ``None`` as the end when neither is stated
    (open-ended)."""
    start = order.ordered_datetime
    first = getattr(order, "administration_start", None)
    if first is not None and first > start:
        start = first
    until = getattr(order, "administration_end", None)
    if until is not None:
        return start, until
    days = getattr(order, "duration_days", None)
    return start, (datetime.combine(start.date() + timedelta(days=days), time()) if days else None)


def _in_sequence(a: Any, b: Any) -> tuple[Any, Any] | None:
    """``(first, then)`` when the stated periods of ``a`` and ``b``
    (:func:`_stated_period`) do not overlap: the first ends at or before the
    other starts (an IV course and the oral step-down written with it, Issue
    #4095); else None."""
    first, then = sorted((a, b), key=lambda o: _stated_period(o)[0])
    end = _stated_period(first)[1]
    return (first, then) if end is not None and end <= _stated_period(then)[0] else None


def _end_replaced_orders(orders: list[Any], ended_at: dict[str, Any], given: set[str]) -> None:
    """An order a newer one replaced does not end after the switch (Issue
    #4041): an end already set by a later stop marker (``drop_doses_after_stop``)
    is moved back to the switch (the new order's time, or its first dose when
    that is earlier); an order with no end yet gets its last given dose at
    discharge (``close_orders_at_discharge``). Issue #4569: one with no end and
    no dose kept (``given``: the ids of the orders with a dose kept) was replaced
    before its first dose, so it ends at the switch, not at the discharge (the
    oral pantoprazole of a bleed admission beside the infusion that replaced
    it)."""
    for order in orders:
        cut = ended_at.get(order.order_id)
        end = getattr(order, "end_datetime", None)
        if cut is not None and end is not None and end > cut:
            order.end_datetime = cut
        never_given = cut is not None and end is None and order.order_id not in given
        count("supersede.replaced_before_first_dose.ended_at_switch", when=never_given)
        if never_given:
            order.end_datetime = cut


def _stop_at_switch(old: Any, switch: datetime) -> None:
    """Stop ``old``, which a newer order replaces at ``switch`` (Issue #4353): the
    switch ends it and is its stop reason (``superseded``), unless the order had
    already ended at or before the switch with a reason of its own (a stop
    marker's hold, a maintenance fluid stopped when the patient ate), which it
    keeps."""
    end = getattr(old, "end_datetime", None)
    kept = end is not None and end <= switch and bool(getattr(old, "stop_reason", ""))
    count("supersede.stop_reason.earlier_stop_kept", when=kept)
    if kept:
        old.status = OrderStatus.STOPPED
        return
    stop_order(old, stop_reason=STOP_REASON_SUPERSEDED)


def _name_replaced_orders(meds: list[Any], other_drug_replaced: dict[str, tuple[Any, list[Any]]]) -> set[str]:
    """The order a drug replaces names it in ``prior_order_id`` (Issue #4614), the one
    "this order replaces that order" link whatever the drug.

    ``other_drug_replaced`` maps an order to the orders of other drugs it
    replaced, oldest first. Orders are taken in time order; each takes the
    latest of them that no order names yet, so the link never competes with one
    that exists: a prior order set when the order was written (a dose change),
    a same-drug prior, or an earlier order's link to the same old order (the one
    that replaced it first names it). An order that already names a prior order
    keeps it, except that a continuation of a one-time dose (an infusion after
    its bolus) hands the link to that dose, the head of the course that
    replaces the other drug's order. An order that replaced several orders names
    one; the others stay unnamed (``supersede.other_drug_prior.unnamed``).
    Returns the ids of the orders some order names."""
    named = {getattr(o, "prior_order_id", "") for o in meds} - {""}
    by_id = {o.order_id: o for o in meds}
    for new, olds in sorted(other_drug_replaced.values(), key=lambda pair: pair[0].ordered_datetime):
        head = new
        own = getattr(new, "prior_order_id", "")
        if own:
            first = by_id.get(own)
            if first is None or not _is_one_time(first) or bool(getattr(first, "prior_order_id", "")):
                count("supersede.other_drug_prior.kept_own_link")
                continue
            head = first
            count("supersede.other_drug_prior.linked_to_the_one_time_dose_of_the_course")
        free = [o for o in olds if o.order_id not in named]
        count("supersede.other_drug_prior.already_named", len(olds) - len(free))
        if free:
            head.prior_order_id = free[-1].order_id
            named.add(free[-1].order_id)
            count("supersede.other_drug_prior.linked")
            count("supersede.other_drug_prior.unnamed", len(free) - 1)
    return named


def _record_unnamed_replacements(cut_olds: dict[str, Any], named: set[str]) -> None:
    """An order this pass stopped as ``superseded`` that no order names (a later order
    replaced it together with another order and names that one, Issue #4614) records
    ``superseded_with_another`` instead: ``superseded`` is a ``replaced`` reason, and a
    ``replaced`` stop is named by its successor."""
    for order_id, old in cut_olds.items():
        together = order_id not in named and getattr(old, "stop_reason", "") == STOP_REASON_SUPERSEDED
        count("supersede.stop_reason.replaced_together_with_another", when=together)
        if together:
            stop_order(old, stop_reason=STOP_REASON_SUPERSEDED_WITH_ANOTHER)


def supersede_orders(orders: list[Any], administrations: list[Any]) -> list[Any]:
    """Stop superseded orders in place; return the administrations kept."""
    meds = sorted(
        (o for o in orders if _is_prescription(o) and getattr(o, "ordered_datetime", None) is not None),
        key=lambda o: o.ordered_datetime,
    )
    # The switch happens when the new drug is first given, which can precede
    # the order's recorded time (an administration charted before the order).
    first_given: dict[str, Any] = {}
    for mar in administrations:
        when = getattr(mar, "actual_datetime", None) or getattr(mar, "scheduled_datetime", None)
        oid = getattr(mar, "order_id", "")
        if when is not None and (oid not in first_given or when < first_given[oid]):
            first_given[oid] = when
    doses: dict[str, int] = {}
    for mar in administrations:
        doses[getattr(mar, "order_id", "")] = doses.get(getattr(mar, "order_id", ""), 0) + 1
    stopped_at: dict[str, Any] = {}
    cancelled: set[str] = set()
    linked: set[str] = set()
    other_drug_replaced: dict[str, tuple[Any, list[Any]]] = {}
    cut_olds: dict[str, Any] = {}
    ended_at: dict[str, Any] = {}
    # Issue #4316: a renal dose change stops its order by a stop marker and
    # applies from the next dose, so the doses given before it stand.
    dose_changed = {
        o.stops_order_id
        for o in orders
        if getattr(o, "stop_reason", "") == STOP_REASON_RENAL_DOSE_CHANGE and getattr(o, "stops_order_id", "")
    }
    for i, new in enumerate(meds):
        new_id = _drug_id(new)
        if not new_id or _is_one_time(new):
            continue
        for old in meds[:i]:
            if (
                # A stopped order is still cut at the switch: a DISCONTINUE
                # marker (discontinue_flip) stops it without ending its
                # administrations (Issue #2983).
                old.status == OrderStatus.CANCELLED
                or _is_one_time(old)
                or old.encounter_id != new.encounter_id
                or old.ordered_datetime > new.ordered_datetime
                # A PRN order alongside a scheduled one (breakthrough dosing)
                # is a combination, not a replacement.
                or is_as_needed(old) != is_as_needed(new)
            ):
                continue
            old_id = _drug_id(old)
            if not (old_id and _supersedes(new_id, old_id)):
                continue
            if old.order_id in dose_changed and getattr(new, "prior_order_id", "") == old.order_id:
                count("supersede.renal_dose_change.doses_before_change_kept")
                continue
            if old.ordered_datetime == new.ordered_datetime:
                sequence = _in_sequence(old, new)
                count("supersede.same_time.sequence", when=sequence is not None)
                if sequence is not None:
                    # Issue #4095: written together for periods that follow
                    # each other (an IV course, then its oral step-down): a
                    # sequence, not a duplicate. The later order of the drug
                    # records the earlier as its prior order.
                    first, then = sequence
                    if old_id == new_id and (not getattr(then, "prior_order_id", "") or then.order_id in linked):
                        then.prior_order_id = first.order_id
                        linked.add(then.order_id)
                    continue
                # Issue #2983: ordered together with an order it would replace
                # (the same drug twice, two carbapenems) — a duplicate. The
                # order given more often is kept (the earlier one on a tie).
                drop = new if doses.get(new.order_id, 0) <= doses.get(old.order_id, 0) else old
                drop.status = OrderStatus.CANCELLED
                cancelled.add(drop.order_id)
                if drop is new:
                    break
                continue
            switch = min(new.ordered_datetime, first_given.get(new.order_id, new.ordered_datetime))
            if min(old.ordered_datetime, first_given.get(old.order_id, old.ordered_datetime)) >= switch:
                # Started while the new drug was already being given: an
                # addition to it, not the drug it replaced (Issue #2983).
                continue
            _stop_at_switch(old, switch)
            cut_olds[old.order_id] = old
            ended_at[old.order_id] = min(ended_at.get(old.order_id, switch), switch)
            # Issue #2983: the old drug's dose in the switch's slot is replaced.
            switch -= timedelta(minutes=SWITCH_SLOT_WINDOW_MINUTES)
            stopped_at[old.order_id] = min(stopped_at.get(old.order_id, switch), switch)
            # Issue #4041: the prior order is the latest order of the drug the
            # new one replaces (the olds are walked oldest first); a prior
            # order set when the order was written (a dose change) is kept.
            if old_id == new_id and (not getattr(new, "prior_order_id", "") or new.order_id in linked):
                new.prior_order_id = old.order_id
                linked.add(new.order_id)
            else:
                # Issue #4614: an order that replaces an order of another drug, or one of its own drug
                # that its own prior order (a dose change, a bolus before it) leaves unnamed, names it
                # when no other link does (chosen below).
                other_drug_replaced.setdefault(new.order_id, (new, []))[1].append(old)
    _record_unnamed_replacements(cut_olds, _name_replaced_orders(meds, other_drug_replaced))
    if not stopped_at and not cancelled:
        return administrations
    kept = []
    for mar in administrations:
        oid = getattr(mar, "order_id", "")
        if oid in cancelled:
            continue
        cut = stopped_at.get(oid)
        when = getattr(mar, "actual_datetime", None) or getattr(mar, "scheduled_datetime", None)
        if cut is not None and when is not None and when >= cut:
            continue
        kept.append(mar)
    _end_replaced_orders(meds, ended_at, {str(getattr(mar, "order_id", "")) for mar in kept})
    return kept


def _finished_stays(encounters: list[Any]) -> dict[str, Any]:
    out = {}
    for enc in encounters:
        etype = str(getattr(getattr(enc, "encounter_type", ""), "value", getattr(enc, "encounter_type", "")))
        status = str(getattr(getattr(enc, "status", ""), "value", getattr(enc, "status", "")))
        if etype in _STAY_TYPES and status == "completed" and getattr(enc, "discharge_datetime", None):
            out[str(enc.encounter_id)] = enc.discharge_datetime
    return out


def close_orders_at_discharge(encounters: list[Any], orders: list[Any], administrations: list[Any]) -> None:
    """Close the medication orders of a finished stay (Issue #2606).

    Each prescription of a completed inpatient stay gets ``end_datetime``:
    its last administration, or the discharge when it was never given. The
    FHIR MedicationRequest of an order with an end is ``completed`` (or keeps
    ``stopped``) and its timing carries ``boundsPeriod.end``. An ongoing stay
    keeps its orders open. RNG-free.

    Nothing of a finished stay runs past its discharge (Issue #4764):

    - an order never given whose first dose is due at or after the discharge
      (``administration_start``, else an order written after it) is not an order of
      the stay and is removed from ``orders``: the later phase of a phased
      regimen and an oral step-down planned after a stay that ended first
      (Issue #4095) are on the discharge prescription;
    - a stated end (``administration_end``) after the discharge is cut to it, and that of a stopped order to
      the time it stopped.
    """
    discharge = _finished_stays(encounters)
    last_given: dict[str, Any] = {}
    for mar in administrations:
        when = getattr(mar, "actual_datetime", None) or getattr(mar, "scheduled_datetime", None)
        oid = str(getattr(mar, "order_id", "") or "")
        if when is not None and (oid not in last_given or when > last_given[oid]):
            last_given[oid] = when
    never_begun: set[str] = set()
    for order in orders:
        if not _is_prescription(order):
            continue
        end = discharge.get(str(getattr(order, "encounter_id", "") or ""))
        if end is not None and str(order.order_id) not in last_given:
            start = getattr(order, "administration_start", None)
            ordered = getattr(order, "ordered_datetime", None)
            if (start is not None and start >= end) or (ordered is not None and ordered > end):
                never_begun.add(str(order.order_id))
                count("supersede.discharge.planned_start_after_discharge")
                continue
        until = getattr(order, "administration_end", None)
        if end is not None and until is not None and until > end:
            order.administration_end = end
            count("supersede.discharge.stated_end_cut_to_discharge")
        if getattr(order, "end_datetime", None) is not None:
            continue
        if end is None and getattr(order, "status", None) == OrderStatus.STOPPED:
            # An ongoing stay keeps its running orders open, but one a newer order replaced has
            # stopped: it ends with its last dose (the lead-in's stated end when that is given).
            last = last_given.get(str(order.order_id))
            until = getattr(order, "administration_end", None)
            if last is not None:
                order.end_datetime = until if until is not None and last <= until else last
            continue
        if end is None or getattr(order, "status", None) == OrderStatus.CANCELLED:
            continue
        last = last_given.get(str(order.order_id))
        # Issue #4088: a lead-in order given until its stated end (the heparin
        # infusion stopped at the switch) ends then, when the stay lasts.
        until = getattr(order, "administration_end", None)
        if last is not None and until is not None and last <= until <= end:
            order.end_datetime = until
        else:
            order.end_datetime = last if last is not None else end
    # Issue #4764: a stopped order states no end later than the time it stopped.
    for order in orders:
        until, stopped_at = getattr(order, "administration_end", None), getattr(order, "end_datetime", None)
        if getattr(order, "status", None) == OrderStatus.STOPPED and until and stopped_at and until > stopped_at:
            order.administration_end = stopped_at
            count("supersede.stopped.stated_end_cut")
    if never_begun:
        orders[:] = [o for o in orders if str(getattr(o, "order_id", "")) not in never_begun]


def enrich_supersede_orders(ctx: Any) -> None:
    """POST_ENCOUNTER enricher entry point."""
    from clinosim.modules.order.discontinue_flip import align_switch_stop_days

    for record in ctx.records:
        orders = getattr(record, "orders", None) or []
        mars = getattr(record, "medication_administrations", None) or []
        mars = drop_doses_after_stop(orders, mars)
        record.medication_administrations = supersede_orders(orders, mars)
        close_orders_at_discharge(getattr(record, "encounters", None) or [], orders, record.medication_administrations)
        # Issue #3914: the orders now carry their end, so a switch event is
        # dated by the day its drug really stopped.
        align_switch_stop_days(record)
