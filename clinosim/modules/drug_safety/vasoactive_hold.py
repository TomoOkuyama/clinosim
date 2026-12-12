"""Holds scheduled doses of certain drugs while a vasopressor or inotrope infusion runs: the reference
data names the drugs whose infusion starts the hold and the drugs whose doses are held. It lists a
stay's infusion intervals and judges one dose against them, drawing no random number. It sets held
doses in generated stays.

The vasopressor / inotrope dose hold: "may this dose be given while a
vasoactive infusion runs" (Issues #3233, #4209).

``reference_data/vasoactive_hold.yaml`` names the ``trigger_classes`` (the
drugs whose continuous infusion starts the hold) and the ``held_classes`` (the
drugs whose scheduled doses are held while one runs). :func:`vasoactive_infusions`
lists the ``(start, end)`` of a stay's infusions, and :func:`vasoactive_hold_reason`
judges one dose against them; ``mar_holds.MarHolds`` is handed both.
:func:`is_vasoactive_infusion` is also read by the simulator's vasoactive
weaning. No function draws a random number.
"""

from __future__ import annotations

import functools
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.codes.drugs import all_drug_ids, drug_classes
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.types.encounter import Order, OrderStatus, OrderType

_RULES_YAML = Path(__file__).resolve().parent / "reference_data" / "vasoactive_hold.yaml"


class VasoactiveHoldRules(BaseModel):
    """Schema of ``reference_data/vasoactive_hold.yaml`` (Issue #3233)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    trigger_classes: tuple[str, ...] = Field(min_length=1)
    held_classes: tuple[str, ...] = Field(min_length=1)
    reason: str = Field(min_length=1)

    @field_validator("trigger_classes", "held_classes")
    @classmethod
    def _catalog_classes(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        unknown = sorted(set(v) - known)
        if unknown:
            raise ValueError(f"drug classes {unknown} are not classes of any catalog drug")
        return v

    @field_validator("reason")
    @classmethod
    def _localized_reason(cls, v: str) -> str:
        from clinosim.locale.loader import load_medication_hold_reasons

        if v not in load_medication_hold_reasons():
            raise ValueError(f"reason {v!r} is not in medication_hold_reasons.yaml")
        return v


@functools.cache
def vasoactive_hold_rules() -> VasoactiveHoldRules:
    """The validated vasopressor / inotrope hold rules."""
    return VasoactiveHoldRules.model_validate(load_data_yaml(_RULES_YAML))


def is_vasoactive_infusion(order: Order) -> bool:
    """A vasopressor / inotrope order (``trigger_classes``) given as a
    continuous infusion — not an oral vasopressor, a one-time dose or a
    ``DISCONTINUE:`` marker."""
    from clinosim.modules.order.absolute_dose import is_continuous_infusion

    if order.order_type != OrderType.MEDICATION or order.single_dose:
        return False
    if is_stop_marker(order):
        count("stop_marker.is_vasoactive_infusion.marker")
        return False
    if not set(vasoactive_hold_rules().trigger_classes) & set(drug_classes(order.drug_id or order.display_name)):
        return False
    return is_continuous_infusion(order.frequency or "", order.display_name or "")


def vasoactive_infusions(orders: Iterable[Order]) -> tuple[tuple[datetime, datetime | None], ...]:
    """``(start, end)`` of every placed vasopressor / inotrope order that runs
    as a continuous infusion (``trigger_classes``): from its order time, or
    ``administer_from`` when later, to its end time (``None`` = still
    running)."""
    out: list[tuple[datetime, datetime | None]] = []
    for o in orders:
        if o.status != OrderStatus.PLACED or not is_vasoactive_infusion(o):
            continue
        start = max(o.ordered_datetime, o.administer_from) if o.administer_from else o.ordered_datetime
        out.append((start, o.end_datetime))
    return tuple(out)


def vasoactive_hold_reason(
    drug: str, at: datetime, infusions: Iterable[tuple[datetime, datetime | None]]
) -> str | None:
    """The hold reason of a dose of ``drug`` scheduled at ``at`` when it is in
    ``held_classes`` and a vasopressor / inotrope infusion runs then, else
    None (Issue #3233)."""
    rules = vasoactive_hold_rules()
    if not set(rules.held_classes) & set(drug_classes(drug)):
        return None
    if any(start <= at and (end is None or at < end) for start, end in infusions):
        return rules.reason
    return None
