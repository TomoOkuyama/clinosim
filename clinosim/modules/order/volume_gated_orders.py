"""Orders a protocol drug only for a fluid-overloaded patient (``only_if: fluid_overload``), such as the
AKI furosemide, on the first day the record shows the overload and not at admission.

The dose text (Issue #4887) of the AKI protocol read "(if fluid overloaded)" but the order engine placed the drug on
every AKI stay, also a volume-depleted (prerenal) patient. KDIGO 2012 recommendation 3.4.2 suggests no
diuretic to treat AKI except in the management of volume overload. The entry now states
``only_if: fluid_overload``: it is not ordered at admission (``order.engine.place_admission_orders``);
each hospital day the daily loop orders it, once, on the first morning the patient's volume status is
at or above the level the fluid model restricts intake from, and ends the course the morning the
volume status is no longer above normal. Draws no random number; the values are data
(``reference_data/volume_gated_orders.yaml``).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.countries import country_code, country_slot
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.observation.fluid_balance_model import load_fluid_params
from clinosim.types.encounter import Order, OrderStatus

__all__ = [
    "VolumeGatedOrderRules",
    "end_resolved_overload_courses",
    "is_fluid_overloaded",
    "rounds_time",
    "load_volume_gate_rules",
    "volume_gated_order_ids",
    "volume_gated_orders",
]

FLUID_OVERLOAD = "fluid_overload"


class VolumeGatedOrderRules(BaseModel):
    """Schema of ``reference_data/volume_gated_orders.yaml`` (Issue #4887)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    gates: tuple[str, ...] = Field(min_length=1)
    rounds_hour: int = Field(ge=0, le=23)
    course_ends_below_volume_status: float


@cache
def load_volume_gate_rules() -> VolumeGatedOrderRules:
    """The validated volume-gate rules."""
    return VolumeGatedOrderRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "volume_gated_orders.yaml")
    )


def is_fluid_overloaded(state: Any) -> bool:
    """Whether the patient is fluid overloaded: the volume status is at or above the level from which
    the fluid model restricts intake (``fluid_balance.yaml``)."""
    return bool(state.volume_status >= load_fluid_params().intake.restrict_if_volume_status_at_or_above)


def _gated_entries(drugs: dict[str, Any] | None, country_key: str) -> list[tuple[int, dict[str, Any]]]:
    """``(index, entry)`` of the ``only_if: fluid_overload`` entries of ``drugs.first_line`` for the country."""
    block = (drugs or {}).get("first_line")
    entries = block.get(country_slot(country_key, scheme="legacy_japan")) if isinstance(block, dict) else None
    return [
        (idx, entry)
        for idx, entry in enumerate(entries or [])
        if isinstance(entry, dict) and entry.get("only_if") == FLUID_OVERLOAD
    ]


def volume_gated_order_ids(drugs: dict[str, Any] | None, country_key: str, encounter_id: str) -> frozenset[str]:
    """The order ids the volume-gated entries of the protocol are ordered under."""
    from clinosim.modules.order.engine import _first_line_order_id

    return frozenset(_first_line_order_id(encounter_id, idx) for idx, _ in _gated_entries(drugs, country_key))


def volume_gated_orders(
    drugs: dict[str, Any] | None,
    *,
    state: Any,
    encounter_id: str,
    patient_id: str,
    country_key: str,
    attending_id: str,
    ordered_at: datetime,
    existing: Iterable[Order],
) -> list[Order]:
    """The orders of the protocol's ``only_if: fluid_overload`` drugs placed at ``ordered_at``: none
    unless ``state`` is fluid overloaded, and none for an entry already ordered in the stay (its order
    id is among ``existing``, ended or not: a course is ordered once)."""
    from clinosim.modules.order.engine import _first_line_order_id, protocol_medication_orders

    placed_ids = {o.order_id for o in existing}
    out: list[Order] = []
    for idx, entry in _gated_entries(drugs, country_key):
        order_id = _first_line_order_id(encounter_id, idx)
        if order_id in placed_ids:
            continue
        if not is_fluid_overloaded(state):
            count("order.volume_gated.not_overloaded")
            continue
        out.extend(
            protocol_medication_orders(
                entry,
                order_id=order_id,
                encounter_id=encounter_id,
                patient_id=patient_id,
                country=country_code(country_key),
                ordered_datetime=ordered_at,
                ordered_by=attending_id,
                urgency="routine",
            )
        )
        count("order.volume_gated.ordered")
    return out


def end_resolved_overload_courses(
    orders: Iterable[Order], state: Any, at: datetime, gated_ids: Iterable[str]
) -> list[Order]:
    """End, at ``at``, every running order whose id is in ``gated_ids`` (``volume_gated_order_ids``)
    when the patient's volume status is below ``course_ends_below_volume_status``; return the orders
    whose end was set."""
    ids = set(gated_ids)
    limit = load_volume_gate_rules().course_ends_below_volume_status
    if state.volume_status >= limit:
        return []
    ended: list[Order] = []
    for order in orders:
        if order.order_id not in ids or order.status != OrderStatus.PLACED:
            continue
        if order.administration_end is not None and order.administration_end <= at:
            continue
        order.administration_end = max(at, order.ordered_datetime)
        count("order.volume_gated.course_ended")
        ended.append(order)
    return ended


def rounds_time(day_start: datetime, not_before: datetime) -> datetime:
    """The time a gated order is written: the morning round of the day, not before ``not_before``."""
    return max(day_start + timedelta(hours=load_volume_gate_rules().rounds_hour), not_before)
