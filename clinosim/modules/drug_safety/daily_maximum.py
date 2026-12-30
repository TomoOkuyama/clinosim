"""Keeps the doses of a stay within the label's daily maximum of a drug, counted over any rolling 24 hours
and over every order, route and product that contains it (acetaminophen 4000 mg). It sets the actual
time and the status of the doses of the generated medication administration record and draws no random
number.

The administration time of a scheduled dose is its slot plus a small offset (``MAR_JITTER_*``), so two
neighbouring slots of a 6-hourly drug can fall less than 24 hours apart from the slot four doses before,
and a scheduled order beside an as-needed order of the same drug can add up past the label. After the
stay's doses are assembled, :func:`limit_to_daily_maximum` walks the given doses of each limited
ingredient in time order: a dose that would take any window of ``window_hours`` over ``max_mg_per_window``
is given when the earliest dose of the window has left it, or is held (hold reason
``DAILY_MAXIMUM_HOLD_REASON``) when that is more than ``max_delay_minutes`` later or after the end of the
stay. The limits are in ``reference_data/label_daily_maximum.yaml``.

See Issue #4907.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from clinosim.codes.drugs import drug_ref
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.order.dose_text import StrengthVariant, parse_strength
from clinosim.types.encounter import MedicationAdministration

__all__ = ["DAILY_MAXIMUM_HOLD_REASON", "limit_to_daily_maximum"]

_REF = Path(__file__).resolve().parent / "reference_data" / "label_daily_maximum.yaml"

DAILY_MAXIMUM_HOLD_REASON = "Label daily maximum dose reached"
"""Hold reason of a dose that would take a rolling window past the label maximum (displayed through
``locale/shared/medication_hold_reasons.yaml``)."""

_TO_MG = {"mg": 1.0, "g": 1000.0, "mcg": 0.001, "ug": 0.001}


class _Product(BaseModel):
    model_config = ConfigDict(extra="forbid")
    component: int = Field(default=0, ge=0, le=2)


class _Limit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_mg_per_window: float = Field(gt=0)
    window_hours: float = Field(gt=0)
    products: dict[str, _Product]


class LabelDailyMaximumFile(BaseModel):
    """Shape of ``label_daily_maximum.yaml``."""

    model_config = ConfigDict(extra="forbid")
    max_delay_minutes: float = Field(ge=0)
    limits: dict[str, _Limit]


@cache
def _load_daily_maximum() -> LabelDailyMaximumFile:
    return LabelDailyMaximumFile.model_validate(load_data_yaml(_REF))


def _ingredient_mg(dose: str, product: _Product) -> float | None:
    """Milligrams of the limited ingredient in a dose text, or None when the text states no amount."""
    if product.component:
        c = parse_strength(dose, variant=StrengthVariant.COMBINATION)
        return float(c.group(product.component)) * _TO_MG[c.group(3).lower()] if c else None
    m = parse_strength(dose, variant=StrengthVariant.ORDER_AMOUNT)
    unit = m.group(2).lower() if m else ""
    return float(m.group(1)) * _TO_MG[unit] if m and unit in _TO_MG else None


def _fits(
    accepted: list[tuple[datetime, float]], candidate: tuple[datetime, float], window: timedelta, cap: float
) -> bool:
    """Whether every window opening at a dose of ``accepted`` + ``candidate`` holds at most ``cap`` mg."""
    doses = [*accepted, candidate]
    return all(sum(mg for t, mg in doses if start <= t < start + window) <= cap + 1e-9 for start, _ in doses)


def _earliest_fit(
    accepted: list[tuple[datetime, float]], at: datetime, mg: float, window: timedelta, cap: float
) -> datetime:
    """The first time at or after ``at`` where a dose of ``mg`` fits: each failed try moves to the end of
    the window of the earliest dose that still counts against it."""
    when = at
    for _ in range(len(accepted) + 1):
        if _fits(accepted, (when, mg), window, cap):
            return when
        blocking = [t for t, _ in accepted if when - window < t <= when + window and t + window > when]
        later = [t + window for t in blocking if t + window > when]
        if not later:
            break
        when = min(later)
    return when


def limit_to_daily_maximum(mars: Iterable[MedicationAdministration], until: datetime | None = None) -> int:
    """Bring the given doses of ``mars`` within the label maximum of every limited ingredient; returns how
    many doses were delayed or held. ``until``: the end of the stay (a delayed dose never passes it)."""
    cfg = _load_daily_maximum()
    delay_cap = timedelta(minutes=cfg.max_delay_minutes)
    changed = 0
    for ingredient, limit in cfg.limits.items():
        window = timedelta(hours=limit.window_hours)
        doses: list[tuple[MedicationAdministration, float, _Product]] = []
        for mar in mars:
            if mar.status != "given" or mar.actual_datetime is None:
                continue
            product = limit.products.get(mar.drug_id or drug_ref(mar.drug_name))
            amount = _ingredient_mg(mar.dose, product) if product is not None else None
            if product is not None and amount is not None:
                doses.append((mar, amount, product))
        accepted: list[tuple[datetime, float]] = []
        for mar, mg, _product in sorted(doses, key=lambda d: d[0].actual_datetime or datetime.min):
            at = mar.actual_datetime
            assert at is not None
            when = _earliest_fit(accepted, at, mg, window, limit.max_mg_per_window)
            if when == at:
                accepted.append((at, mg))
                continue
            changed += 1
            if when - at <= delay_cap and (until is None or when <= until):
                mar.actual_datetime = when
                accepted.append((when, mg))
                count(f"drug_safety.daily_maximum.{ingredient}.delayed")
            else:
                mar.status, mar.hold_reason, mar.actual_datetime = "held", DAILY_MAXIMUM_HOLD_REASON, None
                count(f"drug_safety.daily_maximum.{ingredient}.held")
    return changed
