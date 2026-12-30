"""Ends the intravenous treatment of diabetic ketoacidosis: once the labs meet the resolution criteria
(or the insulin infusion reaches its daily cap) the stay switches to subcutaneous basal insulin and
the running insulin, saline and potassium infusions stop after an overlap period. It sets when
these orders end in the generated stay and draws no random number.

At the start of a hospital day, once the resulted labs meet the resolution
criteria of ``reference_data/ketoacidosis_resolution.yaml`` (or the insulin
infusion reached its day cap), the stay switches to subcutaneous basal insulin
(``ketoacidosis_transition_order``) and the running insulin infusion, saline and
potassium orders end ``overlap_hours`` later (``stop_ketoacidosis_infusions``):
status STOPPED and ``end_datetime`` set, so the MAR gives no dose of them from
then on. Everything here is RNG-free.

See Issue #3450.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.countries import country_slot
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.order.stop_marker import (
    STOP_REASON_KETOACIDOSIS_RESOLVED,
    STOP_REASON_SUBCUTANEOUS_INSULIN_TRANSITION,
    is_stop_marker,
    stop_order,
)
from clinosim.types.encounter import Order, OrderResult, OrderStatus, OrderType


class KetoacidosisResolutionRules(BaseModel):
    """Schema of ``reference_data/ketoacidosis_resolution.yaml`` (Issue #3450)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    disease_ids: tuple[str, ...] = Field(min_length=1)
    ph_lab: str = Field(min_length=1)
    min_ph: float = Field(gt=0)
    bicarbonate_lab: str = Field(min_length=1)
    min_bicarbonate: float = Field(gt=0)
    ketone_lab: str = Field(min_length=1)
    ketone_max_mmol_l: float = Field(gt=0)
    overlap_hours: float = Field(ge=0)
    max_infusion_days: int = Field(ge=1)
    regimen_block: str = Field(min_length=1)
    basal_drug_id: str = Field(min_length=1)
    infusion_insulin_drug_id: str = Field(min_length=1)
    stop_drug_ids: tuple[str, ...] = Field(min_length=1)
    stop_routes: tuple[str, ...] = Field(min_length=1)


@cache
def load_ketoacidosis_resolution_rules() -> KetoacidosisResolutionRules:
    """The validated ketoacidosis-resolution rules."""
    return KetoacidosisResolutionRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "ketoacidosis_resolution.yaml")
    )


def _is_infusion_order(order: Order) -> bool:
    rules = load_ketoacidosis_resolution_rules()
    count("stop_marker.ketoacidosis_infusion.marker", when=is_stop_marker(order))
    return (
        order.order_type == OrderType.MEDICATION
        and order.status == OrderStatus.PLACED
        and not order.single_dose
        and not is_stop_marker(order)
        and order.drug_id in rules.stop_drug_ids
        and (order.route or "").upper() in rules.stop_routes
    )


def running_ketoacidosis_infusions(orders: Iterable[Order]) -> list[Order]:
    """The running intravenous insulin, saline and potassium orders."""
    return [o for o in orders if _is_infusion_order(o)]


def _latest(results: Iterable[OrderResult], lab: str, before: datetime) -> float | None:
    series = [
        (r.result_datetime, float(r.value))
        for r in results
        if r.lab_name == lab and isinstance(r.value, (int, float)) and r.result_datetime < before
    ]
    return max(series)[1] if series else None


def is_ketoacidosis_resolved(results: Iterable[OrderResult], at: datetime) -> bool:
    """Whether the labs resulted before ``at`` meet the resolution criteria:
    the latest pH or bicarbonate reaches its limit and the latest ketone (when
    resulted) is below its limit."""
    rules = load_ketoacidosis_resolution_rules()
    results = list(results)
    ph = _latest(results, rules.ph_lab, at)
    hco3 = _latest(results, rules.bicarbonate_lab, at)
    ketone = _latest(results, rules.ketone_lab, at)
    acid_base_ok = (ph is not None and ph >= rules.min_ph) or (hco3 is not None and hco3 >= rules.min_bicarbonate)
    resolved = acid_base_ok and (ketone is None or ketone < rules.ketone_max_mmol_l)
    count("ketoacidosis.resolution.evaluated")
    count("ketoacidosis.resolution.met", when=resolved)
    return resolved


def ketoacidosis_resolution_time(results: Iterable[OrderResult], before: datetime) -> datetime | None:
    """The first result time, among the results resulted before ``before``, at which the labs meet the
    resolution criteria (Issue #4913): the first lab result after which the latest pH or bicarbonate
    reaches its limit and the latest ketone (when resulted) is below its limit; ``None`` when they never do."""
    results = [r for r in results if r.result_datetime < before]
    for at in sorted({r.result_datetime for r in results}):
        if is_ketoacidosis_resolved(results, at + timedelta(microseconds=1)):
            return at
    return None


def ketoacidosis_transition_time(
    orders: Iterable[Order], results: Iterable[OrderResult], day_start: datetime
) -> datetime | None:
    """When the stay switches to subcutaneous insulin on the hospital day starting at ``day_start``, or
    ``None`` when it does not that day (Issue #4913): an insulin infusion runs and DKA resolves at a result
    of the day (the transition is dated at that result, at the start of the day when the labs met the
    criteria before it), or the infusion reached ``max_infusion_days`` (at the start of the day)."""
    rules = load_ketoacidosis_resolution_rules()
    insulin = [o for o in running_ketoacidosis_infusions(orders) if o.drug_id == rules.infusion_insulin_drug_id]
    if not insulin:
        return None
    count("ketoacidosis.transition.insulin_infusion_running")
    began = min(o.ordered_datetime for o in insulin)
    if day_start - began >= timedelta(days=rules.max_infusion_days):
        count("ketoacidosis.transition.infusion_day_cap")
        return day_start
    resolved_at = ketoacidosis_resolution_time(results, day_start + timedelta(days=1))
    if resolved_at is None:
        return None
    count("ketoacidosis.resolution.dated_at_result", when=resolved_at > day_start)
    return max(resolved_at, day_start, began)


def is_ketoacidosis_transition_due(
    orders: Iterable[Order], results: Iterable[OrderResult], day_start: datetime
) -> bool:
    """Whether the stay switches to subcutaneous insulin on the hospital day starting at ``day_start``."""
    return ketoacidosis_transition_time(orders, results, day_start) is not None


def basal_regimen_entry(protocol_drugs: dict[str, Any], country_key: str) -> dict[str, Any] | None:
    """The protocol's basal subcutaneous insulin entry for ``country_key``
    (``None`` when it lists none)."""
    rules = load_ketoacidosis_resolution_rules()
    block = (protocol_drugs or {}).get(rules.regimen_block)
    entries = block.get(country_slot(country_key, scheme="legacy_japan")) if isinstance(block, dict) else block
    for entry in entries or []:
        if isinstance(entry, dict) and entry.get("drug_id") == rules.basal_drug_id:
            count("ketoacidosis.basal_regimen.found")
            return entry
    return None


def stop_ketoacidosis_infusions(orders: Iterable[Order], at: datetime, successor: Order | None = None) -> list[Order]:
    """End every running ketoacidosis infusion order ``overlap_hours`` after
    ``at`` (its order time when that is later); return them.

    ``successor`` is the subcutaneous basal insulin order placed at the
    transition (``None`` when none was placed). The last running insulin
    infusion it replaces records the transition to subcutaneous insulin as its
    stop reason and the successor names it (``prior_order_id``, Issue #4614);
    every other infusion (the saline and potassium orders, the insulin infusion
    when no basal order was placed, and when the basal order already continues
    an earlier order of its own drug, the home basal insulin it takes over
    from, whose same-drug link is the one ``prior_order_id`` it has) ends
    because the ketoacidosis resolved, which nothing replaces (Issue #4353 gave
    all of them the transition as the reason). Draws nothing."""
    orders = list(orders)
    end = at + timedelta(hours=load_ketoacidosis_resolution_rules().overlap_hours)
    stopped = running_ketoacidosis_infusions(orders)
    insulin_id = load_ketoacidosis_resolution_rules().infusion_insulin_drug_id
    insulin = [o for o in stopped if o.drug_id == insulin_id]
    continues_own_drug = successor is not None and any(
        o is not successor
        and o.order_type == OrderType.MEDICATION
        and o.drug_id == successor.drug_id
        and o.encounter_id == successor.encounter_id
        and o.status != OrderStatus.CANCELLED
        and not is_stop_marker(o)
        and o.ordered_datetime <= successor.ordered_datetime
        for o in orders
    )
    count("ketoacidosis.infusions.basal_continues_own_drug", when=continues_own_drug)
    replaced = (
        max(insulin, key=lambda o: o.ordered_datetime)
        if insulin and successor is not None and not continues_own_drug
        else None
    )
    for order in stopped:
        if order is replaced:
            stop_order(order, stop_reason=STOP_REASON_SUBCUTANEOUS_INSULIN_TRANSITION)
        else:
            stop_order(order, stop_reason=STOP_REASON_KETOACIDOSIS_RESOLVED)
        # A step that already ended (or ends sooner) keeps its own end (Issue #4905).
        order.end_datetime = max(min(end, order.end_datetime or end), order.ordered_datetime)
    if replaced is not None and successor is not None and not successor.prior_order_id:
        successor.prior_order_id = replaced.order_id
    count("ketoacidosis.infusions.stopped", len(stopped))
    count("ketoacidosis.infusions.replaced_by_basal", when=replaced is not None)
    return stopped
