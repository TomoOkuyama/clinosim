"""Reverses a home anticoagulant held at a bleeding admission: once the admission day's results are
drawn, the protocol's reversal entries are ordered as one-time doses (prothrombin complex
concentrate dosed by the INR band, andexanet alfa as a bolus plus infusion, vitamin K or
idarucizumab). It adds these orders to generated bleeding stays.

Reversal of a home anticoagulant held at a bleed admission (Issue #4306).

A disease protocol that authors ``drugs.anticoagulant_reversal`` (per country,
the hemorrhagic stroke protocol) reverses the home anticoagulants it holds at
admission. Once the admission day's results are drawn, the protocol entries
whose catalog drug carries the antidote class that reverses a held drug
(``reference_data/anticoagulant_reversal.yaml`` ``reversals``) are ordered as
one-time doses: the prothrombin complex concentrate at the units per kg of
the pre-treatment PT-INR band, up to 100 kg (KCENTRA Table 1, the
ケイセントラ insert); andexanet alfa as the label's low or high bolus and its
two-hour infusion; every other entry (vitamin K, idarucizumab) at the dose the
protocol writes. The orders go through the stay's drug-safety gate like any
order the day loop places. Pure function of its inputs; draws nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.codes.drugs import drug_classes, drug_ref, get_drug
from clinosim.countries import country_code, country_slot
from clinosim.country_profile import supported_countries
from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_drug_name
from clinosim.locale.i18n import t
from clinosim.modules.order._mar_thresholds import (
    MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE,
    MAR_STAT_FIRST_DOSE_DELAY_MIN,
)
from clinosim.types.encounter import Order, OrderResult

_REF = Path(__file__).resolve().parent / "reference_data" / "anticoagulant_reversal.yaml"
_INR_LAB = "PT_INR"
"""Canonical lab name of the PT-INR (``observation`` lab catalog)."""


def _catalog_ids(ids: Iterable[str]) -> None:
    for drug_id in ids:
        if get_drug(drug_id) is None:
            raise ValueError(f"{drug_id!r} is not a catalog drug id (codes/data/drugs.yaml)")


def _countries(codes: Iterable[str]) -> None:
    for code in codes:
        if code not in supported_countries():
            raise ValueError(f"country {code!r} is not a supported upper-case country code")


class _Reversal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    antidote_class: str = Field(pattern=r"^antidote\.")
    countries: list[str] = Field(min_length=1)

    @field_validator("countries")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        _countries(v)
        return v


class _InrBand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inr_above: float = Field(gt=0)
    inclusive: bool
    units_per_kg: float = Field(gt=0)


class _InrWeightDosing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drugs: list[str] = Field(min_length=1)
    dose_unit: str = Field(min_length=1)
    max_weight_kg: float = Field(gt=0)
    bands: list[_InrBand] = Field(min_length=1)

    @field_validator("drugs")
    @classmethod
    def _drugs(cls, v: list[str]) -> list[str]:
        _catalog_ids(v)
        return v

    @field_validator("bands")
    @classmethod
    def _ascending(cls, v: list[_InrBand]) -> list[_InrBand]:
        if [b.inr_above for b in v] != sorted(b.inr_above for b in v):
            raise ValueError("bands must be listed by ascending inr_above")
        return v


class _Regimen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bolus_mg: float = Field(gt=0)
    infusion_mg: float = Field(gt=0)
    infusion_minutes: int = Field(gt=0)


class _FactorXaRegimens(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drugs: list[str] = Field(min_length=1)
    regimens: dict[str, _Regimen]
    low_dose_max_mg: dict[str, dict[str, float]]

    @field_validator("drugs")
    @classmethod
    def _drugs(cls, v: list[str]) -> list[str]:
        _catalog_ids(v)
        return v

    @field_validator("regimens")
    @classmethod
    def _low_high(cls, v: dict[str, _Regimen]) -> dict[str, _Regimen]:
        if set(v) != {"low", "high"}:
            raise ValueError("regimens must be exactly 'low' and 'high'")
        return v

    @field_validator("low_dose_max_mg")
    @classmethod
    def _keys(cls, v: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
        _countries(v)
        for drugs in v.values():
            _catalog_ids(drugs)
        return v


class AnticoagulantReversalFile(BaseModel):
    """Shape of ``anticoagulant_reversal.yaml``."""

    model_config = ConfigDict(extra="forbid")
    reversals: dict[str, _Reversal]
    order_delay_minutes: int = Field(ge=0)
    inr_weight_dosing: _InrWeightDosing
    factor_xa_regimens: _FactorXaRegimens

    @field_validator("reversals")
    @classmethod
    def _held(cls, v: dict[str, _Reversal]) -> dict[str, _Reversal]:
        _catalog_ids(v)
        return v


@lru_cache(maxsize=1)
def anticoagulant_reversal_rules() -> AnticoagulantReversalFile:
    """The validated reversal rules (``reference_data/anticoagulant_reversal.yaml``)."""
    return AnticoagulantReversalFile.model_validate(load_validated_yaml(_REF, AnticoagulantReversalFile))


def prothrombin_complex_units_per_kg(inr: float) -> float | None:
    """Units of factor IX per kg of the prothrombin complex concentrate for a
    pre-treatment PT-INR (the last band of ``inr_weight_dosing`` the INR
    reaches); ``None`` below the first band, where the labels give no dose."""
    units: float | None = None
    for band in anticoagulant_reversal_rules().inr_weight_dosing.bands:
        if inr > band.inr_above or (band.inclusive and inr == band.inr_above):
            units = band.units_per_kg
    return units


def factor_xa_reversal_regimen(drug: str, home_dose: str, country: str) -> str:
    """``"low"`` or ``"high"``: the andexanet alfa regimen for the factor Xa
    inhibitor ``drug`` taken at the single dose ``home_dose`` ("5mg"), by the
    country's label table (``factor_xa_regimens.low_dose_max_mg``). A dose above
    the limit, an unreadable dose or an inhibitor the table does not list takes
    the high dose; the time since the last dose is unknown."""
    from clinosim.modules.order.engine import parse_dose_string

    limits = anticoagulant_reversal_rules().factor_xa_regimens.low_dose_max_mg.get(country_code(country), {})
    limit = limits.get(drug_ref(drug))
    parsed = parse_dose_string(home_dose or "")
    dose_mg = parsed.get("dose_quantity") if str(parsed.get("dose_unit", "")).lower() == "mg" else None
    return "low" if limit is not None and dose_mg is not None and dose_mg <= limit else "high"


def _latest_inr(results: Sequence[OrderResult]) -> OrderResult | None:
    inrs = [r for r in results if r.lab_name == _INR_LAB and isinstance(r.value, int | float)]
    return max(inrs, key=lambda r: r.result_datetime) if inrs else None


def _one_time(order: Order) -> Order:
    order.frequency = "once"
    order.frequency_per_day = 1
    order.single_dose = True
    order.duration_days = None
    return order


def _entry_orders(entry: Mapping[str, Any], dose: str, **kwargs: Any) -> list[Order]:
    from clinosim.modules.order.engine import enrich_medication_order, protocol_medication_orders

    return [
        enrich_medication_order(_one_time(o)) for o in protocol_medication_orders({**entry, "dose": dose}, **kwargs)
    ]


def anticoagulant_reversal_orders(
    reversal_block: Mapping[str, Any] | None,
    home_medications: Sequence[Any],
    results: Sequence[OrderResult],
    *,
    country: str,
    weight_kg: float | None,
    admission_time: datetime,
    encounter_id: str,
    patient_id: str,
    ordered_by: str,
) -> list[Order]:
    """The one-time reversal orders of the held home anticoagulants (Issue #4306).

    Args:
        reversal_block: the protocol's ``drugs.anticoagulant_reversal`` block
            (``{"japan": [...], "us": [...]}``); ``None`` orders nothing.
        home_medications: the home medications the protocol held at admission
            (``HomeMedication``-like: ``drug_name``, ``drug_id``, ``dose``).
        results: the stay's results so far; the latest PT-INR doses the
            prothrombin complex and dates the orders (``order_delay_minutes``
            after it, else after the admission time).
        weight_kg: the weight charted at admission (capped at the label's
            ``max_weight_kg`` for the per-kg dose).
    """
    if not reversal_block:
        return []
    rules = anticoagulant_reversal_rules()
    code = country_code(country)
    entries = [e for e in reversal_block.get(country_slot(country, scheme="legacy_japan")) or [] if isinstance(e, dict)]
    inr = _latest_inr(results)
    inr_value = float(inr.value) if inr is not None and isinstance(inr.value, int | float) else None
    at = (inr.result_datetime if inr is not None else admission_time) + timedelta(minutes=rules.order_delay_minutes)
    orders: list[Order] = []
    for med in home_medications:
        held = drug_ref(getattr(med, "drug_id", "") or getattr(med, "drug_name", "") or "")
        rule = rules.reversals.get(held)
        if rule is None or code not in rule.countries:
            continue
        reversing = [e for e in entries if rule.antidote_class in drug_classes(str(e.get("drug_id") or ""))]
        count("order.anticoagulant_reversal.no_protocol_entry", when=not reversing)
        held_name = getattr(med, "drug_name", "") or held
        intent_en = t("order_intent.anticoagulant_reversal", "en", drug=held_name)
        intent_ja = t("order_intent.anticoagulant_reversal", "ja", drug=localize_drug_name(held_name, "ja"))
        for entry in reversing:
            drug_id = drug_ref(str(entry["drug_id"]))
            label = f"ORD-{encounter_id}-REV-{len(orders):02d}"
            common = {
                "encounter_id": encounter_id,
                "patient_id": patient_id,
                "country": code,
                "ordered_datetime": at,
                "ordered_by": ordered_by,
            }
            if drug_id in rules.inr_weight_dosing.drugs:
                dosing = rules.inr_weight_dosing
                per_kg = prothrombin_complex_units_per_kg(inr_value) if inr_value is not None else None
                count("order.anticoagulant_reversal.pcc_no_dosable_inr", when=per_kg is None)
                if per_kg is None or inr_value is None or not weight_kg:
                    continue
                units = per_kg * min(weight_kg, dosing.max_weight_kg)
                args = {"inr": f"{inr_value:.1f}", "units": f"{per_kg:g} {dosing.dose_unit}/kg"}
                placed = [
                    replace(
                        o,
                        clinical_intent=intent_en + t("order_intent.anticoagulant_reversal_inr", "en", **args),
                        clinical_intent_ja=intent_ja + t("order_intent.anticoagulant_reversal_inr", "ja", **args),
                    )
                    for o in _entry_orders(entry, f"{units:.0f} {dosing.dose_unit} IV", order_id=label, **common)
                ]
            elif drug_id in rules.factor_xa_regimens.drugs:
                regimen = rules.factor_xa_regimens.regimens[
                    factor_xa_reversal_regimen(held, str(getattr(med, "dose", "") or ""), code)
                ]
                (bolus,) = _entry_orders(entry, f"{regimen.bolus_mg:g}mg IV bolus", order_id=label, **common)
                (infusion,) = _entry_orders(
                    entry,
                    f"{regimen.infusion_mg:g}mg IV over {regimen.infusion_minutes} minutes",
                    order_id=f"ORD-{encounter_id}-REV-{len(orders) + 1:02d}",
                    **common,
                )
                infusion.prior_order_id = bolus.order_id
                infusion.urgency = "routine"
                # The follow-on infusion is written one first-dose delay span after
                # the bolus, so its dose is always charted after the bolus.
                infusion.ordered_datetime = at + timedelta(
                    minutes=MAR_STAT_FIRST_DOSE_DELAY_MAX_EXCLUSIVE - MAR_STAT_FIRST_DOSE_DELAY_MIN
                )
                minutes = {"minutes": regimen.infusion_minutes}
                placed = [
                    replace(bolus, clinical_intent=intent_en, clinical_intent_ja=intent_ja),
                    replace(
                        infusion,
                        clinical_intent=intent_en + t("order_intent.anticoagulant_reversal_infusion", "en", **minutes),
                        clinical_intent_ja=intent_ja
                        + t("order_intent.anticoagulant_reversal_infusion", "ja", **minutes),
                    ),
                ]
            else:
                placed = [
                    replace(o, clinical_intent=intent_en, clinical_intent_ja=intent_ja)
                    for o in _entry_orders(entry, str(entry.get("dose") or ""), order_id=label, **common)
                ]
            orders.extend(placed)
    count("order.anticoagulant_reversal.ordered", when=bool(orders))
    return orders
