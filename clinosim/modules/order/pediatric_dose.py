"""Weight-based doses for children: protocols write adult fixed strengths, fluid boluses and
maintenance rates, and for a patient below the pediatric age cut-off a listed drug is re-dosed from
the weight (and not given below its minimum age) and a listed fluid bolus becomes a per-kilogram
volume capped at the adult volume. It sets the doses of children's orders.

Protocols write adult fixed strengths ("Acetaminophen 500mg"), fixed fluid
boluses ("IV normal saline 1000mL") and adult maintenance rates ("NS 80-125
mL/h"). For a patient below the pediatric cut-off (``clinosim.age_bands.pediatric_upper_age_years``):

- ED orders and take-home prescriptions (``pediatric_order_name``): a listed
  drug is re-dosed from the weight and not given below its minimum age; a
  listed fluid's bolus becomes ``ml_per_kg`` × weight, never more than the
  written adult volume.
- Inpatient orders and discharge prescriptions (``redose_order_for_child``,
  ``pediatric_dose_text``, Issue #3004): a listed drug's mg dose becomes
  ``mg_per_kg`` × weight and a listed fluid's maintenance rate the
  Holliday-Segar rate, never more than the written adult dose or rate.
  Antibiotics are listed too, and a dose written in grams is re-dosed in mg
  (Issue #3082); the antibiotic enricher's regimens use the same table.

See Issue #2857, #2977.
"""

from __future__ import annotations

import re
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.age_bands import pediatric_upper_age_months
from clinosim.codes.drugs import drug_key
from clinosim.countries import country_code
from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.modules.order.dose_rounding import rounded_mg
from clinosim.modules.order.dose_text import StrengthVariant, parse_strength, rewrite_dose
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.types.encounter import Order, OrderType
from clinosim.types.patient import PatientProfile

_REF = Path(__file__).resolve().parent / "reference_data" / "pediatric_dosing.yaml"
_MG_PER_UNIT = {"mg": 1.0, "g": 1000.0}
# A written dosing interval ("q6h"), replaced by a neonatal band's (Issue #3063).
_INTERVAL = re.compile(r"\bq\d+h\b", re.IGNORECASE)


class _PediatricDose(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mg_per_kg: float = Field(gt=0)
    max_mg: float = Field(gt=0)
    min_age_months: int = Field(ge=0)


class _PediatricSubstitute(BaseModel):
    """What a child is given instead of a drug withheld by age (Issue #5259)."""

    model_config = ConfigDict(extra="forbid")
    drug_id: str
    dose: str
    note: str


class _PediatricFluid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ml_per_kg: float = Field(gt=0)


class _NeonatalBand(BaseModel):
    """A neonatal dose up to a postnatal age (Issue #3063)."""

    model_config = ConfigDict(extra="forbid")
    max_postnatal_age_days: int = Field(ge=0)
    mg_per_kg: float = Field(gt=0)
    interval_hours: int = Field(gt=0)


class _HollidaySegarBand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    up_to_kg: float | None = Field(default=None, gt=0)  # None: every further kg
    ml_per_kg_per_hour: float = Field(gt=0)


class PediatricDosingFile(BaseModel):
    """Shape of ``pediatric_dosing.yaml``."""

    model_config = ConfigDict(extra="forbid")
    drugs: dict[str, _PediatricDose]
    fluids: dict[str, _PediatricFluid] = Field(default_factory=dict)
    # Drug -> age in months below which it is not given; for a drug with no
    # pediatric dose (Issue #3829).
    withheld_below_age_months: dict[str, int] = Field(default_factory=dict)
    # Drug -> the drug a child is given instead of it (Issue #5259).
    pediatric_substitutes: dict[str, _PediatricSubstitute] = Field(default_factory=dict)
    # Upper-case country code -> drug -> rule replacing ``drugs`` (Issue #3012).
    country_overrides: dict[str, dict[str, _PediatricDose]] = Field(default_factory=dict)
    maintenance_fluid_bands: list[_HollidaySegarBand] = Field(min_length=1)
    # Drug -> postnatal-age bands, ascending (Issue #3063).
    neonatal_drugs: dict[str, list[_NeonatalBand]] = Field(default_factory=dict)

    @field_validator("neonatal_drugs")
    @classmethod
    def _ascending(cls, drugs: dict[str, list[_NeonatalBand]]) -> dict[str, list[_NeonatalBand]]:
        for drug, bands in drugs.items():
            ages = [b.max_postnatal_age_days for b in bands]
            if not bands or ages != sorted(set(ages)):
                raise ValueError(
                    f"neonatal_drugs.{drug}: bands must be non-empty and ascending by max_postnatal_age_days"
                )
        return drugs


@cache
def _load_table() -> dict[str, Any]:
    return load_validated_yaml(_REF, PediatricDosingFile)


def _rounded(mg: float, cap: float | None = None) -> str:
    """``mg`` as a dose that can be measured (``dose_rounding.rounded_mg``, Issue #5344), never
    above ``cap`` (the drug's maximum, the written adult dose)."""
    return f"{rounded_mg(mg, cap):g}"


def _strength_span(text: str, variant: StrengthVariant) -> tuple[int, int, float, float | None, str] | None:
    """(start, end, first amount, second amount or None, unit) of the first
    strength in ``text``: a combination ("875/125mg", one tablet of two
    ingredients dosed on the first, Issue #2861, #3829) as one strength, else
    ``variant`` (amount then unit as groups 1 and 2; grams are how the adult
    antibiotic regimens are written, Issue #3082). Amounts are in the written
    unit."""
    m = parse_strength(text, variant=StrengthVariant.COMBINATION)
    if m:
        return m.start(), m.end(), float(m.group(1)), float(m.group(2)), m.group(3).lower()
    m = parse_strength(text, variant=variant)
    if not m:
        return None
    unit = m.group(2).lower() if m.re.groups >= 2 else "mg"
    return m.start(), m.end(), float(m.group(1)), None, unit


def _strength_text(mg: float, first: float, second: float | None) -> str:
    """The child's strength: ``mg`` of the first ingredient, a second one in the
    written ratio ("280/40mg")."""
    if second is None:
        return f"{mg:g}mg"
    return f"{mg:g}/{_rounded(second * mg / first)}mg"


def _fluid_bolus_name(name: str, ml_per_kg: float, weight_kg: float | None) -> str:
    """``name`` with its bolus volume re-sized to ``ml_per_kg`` × weight (whole
    mL), capped at the written volume; unchanged without a volume or weight."""
    m = parse_strength(name, variant=StrengthVariant.VOLUME)
    if not m or not weight_kg or weight_kg <= 0:
        return name
    written_ml = float(m.group(1)) * (1000.0 if m.group(2).lower() == "l" else 1.0)
    ml = min(round(ml_per_kg * float(weight_kg)), written_ml)
    return name[: m.start()] + f"{ml:g}mL" + name[m.end() :]


def _neonatal_band(key: str, age_days: int | None) -> dict[str, Any] | None:
    """The ``neonatal_drugs`` band of drug ``key`` covering ``age_days`` days
    of life, or None (Issue #3063)."""
    if age_days is None or age_days < 0:
        return None
    for band in (_load_table().get("neonatal_drugs") or {}).get(key) or []:
        if age_days <= int(band["max_postnatal_age_days"]):
            return dict(band)
    return None


def _drug_rule(key: str, country: str, age_days: int | None = None) -> dict[str, Any] | None:
    """The dosing rule of drug ``key``: in the neonatal period its
    ``neonatal_drugs`` band (no adult cap; Issue #3063), else the country's
    ``country_overrides`` rule, else the shared one (Issue #3012)."""
    band = _neonatal_band(key, age_days)
    if band is not None:
        return {"mg_per_kg": band["mg_per_kg"], "max_mg": float("inf"), "min_age_months": 0}
    table = _load_table()
    return (table.get("country_overrides") or {}).get(country_code(country), {}).get(key) or table["drugs"].get(key)


def neonatal_interval_hours(name: str, age_days: int | None) -> int | None:
    """Dosing interval (hours) of drug ``name`` for an infant ``age_days``
    days old, or None outside the neonatal bands (Issue #3063)."""
    band = _neonatal_band(drug_key(name), age_days)
    return int(band["interval_hours"]) if band is not None else None


def pediatric_order_name(
    name: str, age_months: int, weight_kg: float | None, country: str, age_days: int | None = None
) -> str | None:
    """``name`` re-dosed for a child, unchanged for an adult or an unlisted drug,
    or None when the child is below the drug's minimum age. A country's
    ``country_overrides`` rule replaces the shared one (Issue #3012); a
    neonate ``age_days`` old gets the drug's neonatal band (Issue #3063)."""
    table = _load_table()
    if age_months >= pediatric_upper_age_months():
        return name
    key = drug_key(name)
    fluid = (table.get("fluids") or {}).get(key)
    if fluid is not None:
        return _fluid_bolus_name(name, float(fluid["ml_per_kg"]), weight_kg)
    rule = _drug_rule(key, country, age_days)
    if rule is None:
        withheld = (table.get("withheld_below_age_months") or {}).get(key)
        return None if withheld is not None and age_months < int(withheld) else name
    if age_months < int(rule["min_age_months"]):
        return None
    span = _strength_span(name, StrengthVariant.MG_ONLY)
    if span is None or not weight_kg or weight_kg <= 0:
        return name
    start, end, first, second, _ = span
    mg = float(_rounded(min(float(rule["mg_per_kg"]) * float(weight_kg), float(rule["max_mg"])), float(rule["max_mg"])))
    return name[:start] + _strength_text(mg, first, second) + name[end:]


def is_withheld_from_child(drug: str, age_months: int) -> bool:
    """True when ``drug`` is not given below ``age_months`` months of age
    (``withheld_below_age_months``; Issue #3829, #5259)."""
    withheld = (_load_table().get("withheld_below_age_months") or {}).get(drug_key(drug))
    return withheld is not None and age_months < int(withheld)


class ChildSubstitute(NamedTuple):
    """The drug a child is given instead of a withheld one (Issue #5259)."""

    drug_id: str
    dose: str
    note: str


def substitute_for_child(drug: str) -> ChildSubstitute | None:
    """The drug written instead of ``drug`` for a child it is withheld from,
    or None when the protocol's drug is simply dropped (Issue #5259)."""
    entry = (_load_table().get("pediatric_substitutes") or {}).get(drug_key(drug))
    return None if entry is None else ChildSubstitute(entry["drug_id"], entry["dose"], entry["note"])


def maintenance_fluid_ml_per_h(weight_kg: float) -> int:
    """Hourly maintenance fluid rate (whole mL/h) for ``weight_kg`` by the
    Holliday-Segar rule (``maintenance_fluid_bands``)."""
    rate, below = 0.0, 0.0
    for band in _load_table()["maintenance_fluid_bands"]:
        top = band.get("up_to_kg")
        kg = max(0.0, (float(weight_kg) if top is None else min(float(weight_kg), float(top))) - below)
        rate += kg * float(band["ml_per_kg_per_hour"])
        if top is None or weight_kg <= top:
            break
        below = float(top)
    return int(round(rate))


def _child_mg(
    key: str, written_mg: float, age_months: int, weight_kg: float | None, country: str, age_days: int | None = None
) -> float | None:
    """A child's dose (mg) of drug ``key`` written as ``written_mg`` for an
    adult, or None when it is not re-dosed (adult, unlisted drug, no weight).
    Never more than the written dose."""
    rule = _drug_rule(key, country, age_days)
    if rule is None or age_months >= pediatric_upper_age_months() or not weight_kg or weight_kg <= 0:
        return None
    cap = min(float(rule["max_mg"]), written_mg)
    return float(_rounded(min(float(rule["mg_per_kg"]) * float(weight_kg), cap), cap))


def pediatric_dose_text(
    drug: str, dose: str, age_months: int, weight_kg: float | None, country: str, age_days: int | None = None
) -> str:
    """A prescription's dose text (``"75mg PO BID"``, ``"1g"``) re-dosed for a
    child (Issue #3004, #3082): its first mg or g strength becomes the child's
    dose in mg; a neonate ``age_days`` old gets the drug's neonatal band (Issue
    #3063). Unchanged for an adult, an unlisted drug, a dose not written in
    mg or g, or a child dose no lower than the written one."""
    dose = dose or ""
    span = _strength_span(dose, StrengthVariant.MG_OR_G)
    if span is None:
        return dose
    start, end, amount, second, unit = span
    if second is None and end < len(dose) and dose[end] == "/":
        return dose
    scale = _MG_PER_UNIT[unit]
    written = amount * scale
    mg = _child_mg(drug_key(drug), written, age_months, weight_kg, country, age_days)
    if mg is None or (mg >= written and unit == "g"):
        return dose
    return dose[:start] + _strength_text(mg, written, None if second is None else second * scale) + dose[end:]


def redose_order_for_child(
    order: Any, age_months: int, weight_kg: float | None, country: str, age_days: int | None = None
) -> None:
    """Re-dose an inpatient medication order for a child in place (Issue
    #3004): a listed drug written in mg gets ``mg_per_kg`` × weight, a listed
    fluid's hourly rate the Holliday-Segar rate, never more than written.
    The written strength in the order's name follows. A neonate ``age_days``
    old gets the drug's neonatal band and its dosing interval (Issue #3063).
    Idempotent; adults, unlisted drugs and per-kg orders are unchanged."""
    table = _load_table()
    if age_months >= pediatric_upper_age_months() or not weight_kg or weight_kg <= 0:
        return
    if order.dose_quantity is None:
        return
    name = order.display_name or ""
    key = drug_key(name) or str(getattr(order, "drug_id", "") or "")
    unit = str(order.dose_unit or "")
    if unit.lower() == "ml/h" and key in (table.get("fluids") or {}):
        rate = float(min(maintenance_fluid_ml_per_h(weight_kg), order.dose_quantity))
        if rate < order.dose_quantity:
            order.dose_quantity = rate
            order.display_name = rewrite_dose(name, f"{rate:g} mL/h", variant=StrengthVariant.RATE_ML_H)
        return
    per_unit = _MG_PER_UNIT.get(unit.lower())
    if per_unit is None:
        return
    written = float(order.dose_quantity) * per_unit
    drug = str(getattr(order, "drug_id", "") or key)
    interval = neonatal_interval_hours(drug, age_days)
    if interval is not None:
        order.frequency = f"q{interval}h"
        order.display_name = name = _INTERVAL.sub(order.frequency, name, count=1)
    mg = _child_mg(drug, written, age_months, weight_kg, country, age_days)
    if mg is None or mg >= written:
        return
    order.dose_quantity = mg
    order.dose_unit = "mg"
    span = _strength_span(name, StrengthVariant.MG_OR_G)
    if span is None:
        return
    start, end, amount, second, unit = span
    if second is None and end < len(name) and name[end] == "/":
        return
    scale = _MG_PER_UNIT[unit]
    shown = _strength_text(mg, amount * scale, None if second is None else second * scale)
    order.display_name = name[:start] + shown + name[end:]


class ChildDosing(NamedTuple):
    """What a minor's inpatient doses are based on (Issue #3004)."""

    age_months: int
    weight_kg: float  # charted at admission
    country: str
    age_days: int | None = None  # postnatal age at admission (neonatal bands, Issue #3063)


def child_dosing(
    patient: PatientProfile, encounter_id: str, admission_datetime: datetime, country: str
) -> ChildDosing | None:
    """The age and the body weight charted at admission a minor's inpatient
    doses are based on (Issue #3004), or None for an adult or a patient
    without a date of birth."""
    from clinosim.modules.observation.pediatric_ranges import age_in_completed_months
    from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg

    dob = getattr(patient, "date_of_birth", None)
    months = age_in_completed_months(dob, admission_datetime)
    if dob is None or months is None or months >= pediatric_upper_age_months():
        return None
    age_days = (admission_datetime.date() - dob).days
    count("order.child_dosing.minor")
    return ChildDosing(
        months, encounter_weight_kg(patient, encounter_id, admission_datetime, country), country, age_days=age_days
    )


def dose_orders_for_child(orders: list[Order], child: ChildDosing | None) -> None:
    """Re-dose a minor's medication orders by weight in place (Issue #3004);
    a no-op for an adult (``child`` None). Idempotent. Called when an order is
    placed (``dose_placement.decide_dose_at_placement``, Issue #4340)."""
    if child is None:
        return
    from clinosim.modules.order.engine import enrich_medication_order

    count(
        "stop_marker.dose_orders_for_child.marker_skipped",
        when=any(is_stop_marker(o) for o in orders),
    )
    for o in orders:
        if o.order_type != OrderType.MEDICATION or is_stop_marker(o):
            continue
        enrich_medication_order(o)
        count("order.child_dosing.order_redosed")
        redose_order_for_child(o, child.age_months, child.weight_kg, child.country, age_days=child.age_days)
