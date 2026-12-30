"""Computes the absolute amount given for a weight-based or body-surface-area-based dose: the
per-kilogram dose times weight, or the per-square-metre dose times body surface area (Mosteller
formula), capped by a written maximum, or the Calvert dose for a target area under the curve
(carboplatin). A rate is not a dose. It sets the dose amounts on generated administrations.

An order may be prescribed per kilogram ("20 mg/kg") or per square metre of
body surface area ("400 mg/m2"); the administration records what was given,
an absolute amount: the per-kg dose x weight, or the per-m2 dose x body
surface area (Mosteller: sqrt(height_cm x weight_kg / 3600)). A rate
("0.5 mg/kg/h", "0.1 mcg/kg/min") is not a dose and has no absolute amount.
A maximum written with the dose ("0.9 mg/kg IV (max 90mg)") caps the amount
(Issue #2991). A target area under the curve ("AUC5", carboplatin) is given as
the Calvert dose in mg for the patient's estimated GFR (Issue #4292).

See Issue #2750.
"""

from __future__ import annotations

import math
import re
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_validated_yaml

__all__ = [
    "absolute_dose",
    "absolute_rate",
    "body_surface_area",
    "calvert_dose",
    "is_continuous_infusion",
    "is_one_time_infusion",
    "is_per_body_unit",
    "target_auc",
    "written_maximum",
]

# Frequency / name markers of a continuous infusion, whose per-kg figure is a
# rate (per minute or hour), not a dose.
_CONTINUOUS_MARKERS = ("DRIP", "CONTINUOUS", "/MIN", "/H")


def is_continuous_infusion(frequency: str, name: str = "") -> bool:
    """Whether an order is a continuous infusion (its dose is a rate)."""
    text = f"{frequency} {name}".upper()
    return any(marker in text for marker in _CONTINUOUS_MARKERS)


# Issue #3043: a dose given as one timed infusion — "IV over 2h", "over
# 20min", "10% bolus then 60min infusion" (alteplase, magnesium sulfate).
_TIMED_INFUSION = re.compile(
    r"\bover\s*\d+(?:\.\d+)?\s*(?:min|minutes?|h|hrs?|hours?)\b|\b\d+\s*min(?:ute)?s?\s+infusion\b",
    re.IGNORECASE,
)
# A repeat or a running rate written next to it: an interval ("q6-8h"), a
# schedule word, as needed, or a duration of a running infusion ("x12-24h").
_REPEATED = re.compile(r"\bq\s*\d|\b(?:daily|bid|tid|qid|prn|weekly)\b|\bx\s*\d", re.IGNORECASE)


def is_one_time_infusion(name: str) -> bool:
    """Whether an order written without a frequency is one timed infusion
    ("Alteplase 100mg IV over 2h"): a timed-infusion phrase, no repeat or
    running-infusion duration, and not a continuous infusion (Issue #3043)."""
    return (
        bool(_TIMED_INFUSION.search(name or ""))
        and not _REPEATED.search(name or "")
        and not is_continuous_infusion("", name)
    )


# Per-unit dose: "<mass unit>/kg" or "<mass unit>/m2", nothing after it.
_PER_UNIT = re.compile(r"^\s*(mg|g|mcg|ug|µg|U|IU|units?)\s*/\s*(kg|m2|m²)\s*$", re.IGNORECASE)


# A written maximum: "max 90mg", "max. 40 mg".
_WRITTEN_MAXIMUM = re.compile(r"\bmax\.?\s*(\d+(?:\.\d+)?)\s*(mg|g|mcg|ug|µg|U|IU|units?)\b", re.IGNORECASE)


def written_maximum(text: str) -> float | None:
    """The maximum amount written with a dose ("max 4000U" -> 4000.0; Issue
    #3865), in the unit of the dose's mass or activity; ``None`` when none."""
    cap = _WRITTEN_MAXIMUM.search(text or "")
    return float(cap.group(1)) if cap else None


def is_per_body_unit(unit: str) -> bool:
    """Whether ``unit`` is a per-kg / per-m² dose unit ("mg/kg", "mg/m2")."""
    return bool(_PER_UNIT.match(unit or ""))


def body_surface_area(height_cm: float, weight_kg: float) -> float:
    """Body surface area in m² (Mosteller, NEJM 1987;317:1098)."""
    return math.sqrt(max(height_cm, 0.0) * max(weight_kg, 0.0) / 3600.0)


def _rounded(amount: float) -> float:
    """As dispensed: whole units from 10 up, one decimal below."""
    return float(round(amount)) if amount >= 10 else round(amount, 1)


def absolute_dose(
    value: float | None,
    unit: str,
    height_cm: float,
    weight_kg: float,
    *,
    text: str = "",
    cap_quantity: float | None = None,
) -> tuple[float, str] | None:
    """``(amount, mass unit)`` given for a per-kg / per-m² dose, else None.

    ``text`` is the written order; a maximum in it in the same unit
    ("max 90mg") caps the amount. ``cap_quantity`` is a maximum the order
    carries (``Order.dose_max_quantity``, Issue #3865) in that unit."""
    m = _PER_UNIT.match(unit or "")
    if value is None or not m or weight_kg <= 0:
        return None
    base, per = m.group(1), m.group(2).lower()
    factor = weight_kg if per == "kg" else body_surface_area(height_cm, weight_kg)
    if factor <= 0:
        return None
    amount = _rounded(float(value) * factor)
    cap = _WRITTEN_MAXIMUM.search(text or "")
    if cap and cap.group(2).lower() == base.lower():
        amount = min(amount, float(cap.group(1)))
    if cap_quantity is not None:
        amount = min(amount, float(cap_quantity))
    return amount, base


# A target area under the curve, nothing else: "AUC5", "AUC 4.5".
_AUC = re.compile(r"^\s*AUC\s*(\d+(?:\.\d+)?)\s*$", re.IGNORECASE)
_CALVERT_REF = Path(__file__).resolve().parent / "reference_data" / "calvert_dosing.yaml"


class CalvertDosing(BaseModel):
    """Shape of ``calvert_dosing.yaml`` (Issue #4292)."""

    model_config = ConfigDict(extra="forbid")
    nonrenal_clearance_ml_per_minute: float = Field(ge=0)
    gfr_cap_ml_per_minute: float = Field(gt=0)


@cache
def _load_calvert() -> CalvertDosing:
    return CalvertDosing.model_validate(load_validated_yaml(_CALVERT_REF, CalvertDosing))


def target_auc(text: str) -> float | None:
    """The target AUC (mg·min/mL) a dose is written as ("AUC5" -> 5.0); ``None``
    for any other dose text (Issue #4292)."""
    m = _AUC.match(text or "")
    return float(m.group(1)) if m else None


def calvert_dose(auc: float, gfr_ml_per_minute: float) -> float:
    """The carboplatin dose in mg for a target AUC (Calvert formula of the
    label): ``auc x (GFR + 25)``, the estimated GFR capped at the FDA's 125
    mL/min (``calvert_dosing.yaml``), rounded as dispensed. Pure and RNG-free
    (Issue #4292)."""
    ref = _load_calvert()
    gfr = min(max(float(gfr_ml_per_minute), 0.0), ref.gfr_cap_ml_per_minute)
    return _rounded(float(auc) * (gfr + ref.nonrenal_clearance_ml_per_minute))


# Per-kg infusion rate: "<mass unit>/kg/h" (or /min), nothing after it.
_PER_KG_RATE = re.compile(r"^\s*(mg|g|mcg|ug|µg|U|IU|units?)\s*/\s*kg\s*/\s*(h|hr|min)\s*$", re.IGNORECASE)


def absolute_rate(
    value: float | None, unit: str, weight_kg: float, cap_quantity: float | None
) -> tuple[float, str] | None:
    """``(rate, "<unit>/<time>")`` of a per-kg infusion rate that has a written
    maximum (Issue #3865: heparin "12U/kg/h (max 1000U/h)"): the per-kg rate x
    weight, capped; ``None`` for a rate without a maximum (it stays the stated
    per-kg rate) or a unit that is not a per-kg rate."""
    m = _PER_KG_RATE.match(unit or "")
    if value is None or m is None or cap_quantity is None or weight_kg <= 0:
        return None
    rate = min(float(value) * weight_kg, float(cap_quantity))
    time_unit = "h" if m.group(2).lower() in ("h", "hr") else "min"
    return _rounded(rate), f"{m.group(1)}/{time_unit}"
