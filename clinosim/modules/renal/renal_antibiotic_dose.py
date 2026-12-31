"""Renal dose adjustment of inpatient antibiotics: a listed antibiotic whose label states
creatinine-clearance bands is given at the dose and interval of the patient's clearance
(Cockcroft-Gault), decided once per order when it is placed from the latest creatinine resulted by
the first dose, else the home creatinine. It rewrites the order's dose, frequency and note so the
order, administrations and MedicationRequest agree.

A listed antibiotic (``reference_data/renal_antibiotic_dosing.yaml``: the drugs
and countries whose label was read and states creatinine-clearance bands) is
given at a dose and interval chosen from the patient's creatinine clearance
(Cockcroft-Gault). The decision is made once per order, when it is placed
(``apply_renal_dose_at_placement``, Issue #4179), for its first dose, from what
is known then: the latest creatinine resulted by the first dose, else the
patient's home creatinine; the order's dose, frequency and intent note are
then rewritten in place, so the order, the administrations and the
MedicationRequest state the same regimen, and the MAR only charts it. An
order written after the stay (the hospital-acquired infection antibiotics)
uses ``apply_renal_dose``. A creatinine resulted later is reviewed
(``review_renal_dose``, Issue #4316): a result that gives another regimen
changes it by a new order from the written regimen
(``Order.renal_written_regimen``). RNG-free.

See Issue #3638.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.codes.drugs import drug_ref
from clinosim.countries import country_code
from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.modules.order.dose_text import StrengthVariant, parse_strength, rewrite_dose
from clinosim.modules.renal.clearance import cockcroft_gault
from clinosim.types.encounter import Order, OrderResult

_REF = Path(__file__).resolve().parent / "reference_data" / "renal_antibiotic_dosing.yaml"
_INTERVAL = re.compile(r"\bq\d+(?:-\d+)?h\b|\bdaily\b", re.IGNORECASE)
_MG_PER_UNIT = {"mg": 1.0, "g": 1000.0}
_MG_PER_G = _MG_PER_UNIT["g"]
_SAME_DOSE_TOLERANCE_MG = 1e-6
_HOURS_PER_DAY = 24
# A band's interval: a whole fraction of a day or a whole number of days (q48h).
_MAX_INTERVAL_HOURS = 48
# Issue #4316: the order fields a band rewrites (``_apply_band``), recorded as
# written in ``Order.renal_written_regimen``.
_REGIMEN_FIELDS = (
    "dose_quantity",
    "dose_unit",
    "dose_max_quantity",
    "frequency",
    "frequency_per_day",
    "display_name",
    "clinical_intent",
    "clinical_intent_ja",
)


class _CockcroftGault(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    age_base: int = Field(gt=0)
    denominator: float = Field(gt=0)
    female_factor: float = Field(gt=0, le=1)
    min_age_years: int = Field(gt=0)


class _DoseStep(BaseModel):
    """One dose and interval a label states: exactly one of a fraction of the
    written dose, an absolute daily dose and a dose per administration, at an
    interval of a whole fraction of a day or a whole number of days."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    dose_factor: float | None = Field(default=None, gt=0, le=1)
    daily_dose_mg: float | None = Field(default=None, gt=0)
    dose_mg: float | None = Field(default=None, gt=0)
    interval_hours: int = Field(gt=0, le=_MAX_INTERVAL_HOURS)

    @model_validator(mode="after")
    def _one_dose_rule(self) -> _DoseStep:
        if sum(v is not None for v in (self.dose_factor, self.daily_dose_mg, self.dose_mg)) != 1:
            raise ValueError("a band gives exactly one of dose_factor, daily_dose_mg and dose_mg")
        if _HOURS_PER_DAY % self.interval_hours and self.interval_hours % _HOURS_PER_DAY:
            raise ValueError("interval_hours divides a day or is a whole number of days")
        return self


class _Band(_DoseStep):
    max_crcl: int = Field(gt=0)


class _HemodialysisRow(_DoseStep):
    """The row of a label for patients receiving hemodialysis (Issue #4646),
    applied to a patient on maintenance dialysis instead of a clearance band.
    ``supplemental_dose_mg``: the dose the label gives after each hemodialysis
    session in addition to the regimen (stated in the order's intent and, for a
    stay with hemodialysis sessions, charted after each of them,
    ``Order.hemodialysis_supplemental_dose_mg``, Issue #4657)."""

    supplemental_dose_mg: float | None = Field(default=None, gt=0)


class _Column(BaseModel):
    """A further column of a label's table: the bands of an order written with
    exactly ``reference_dose_mg`` (Issue #4063)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    reference_dose_mg: float = Field(gt=0)
    bands: list[_Band] = Field(min_length=1)
    hemodialysis: _HemodialysisRow | None = None


class _CountryRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    reference_dose_mg: float | None = Field(default=None, gt=0)
    first_dose_unchanged: bool = False
    # Issue #4285: no band only for a discharge rule that withholds (a label
    # that contraindicates the drug below a clearance and states no dose band).
    bands: list[_Band] = Field(default_factory=list)
    columns: list[_Column] = Field(default_factory=list)
    # Issue #4646: the label's hemodialysis row for the rule's own column; a
    # patient on maintenance dialysis takes it instead of a clearance band, and
    # a rule without one gives such a patient its lowest band.
    hemodialysis: _HemodialysisRow | None = None
    # A discharge band only (Issue #4176): at a rounded clearance up to this
    # value the label contraindicates or does not recommend the drug.
    withhold_max_crcl: int | None = Field(default=None, ge=0)
    # Issue #4285: a discharge band only: the limit when the item treats
    # venous thromboembolism (``venous_thromboembolism``), applied on top of
    # ``withhold_max_crcl``.
    vte_withhold_max_crcl: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _bands_or_withhold(self) -> _CountryRule:
        if not self.bands and self.withhold_max_crcl is None and self.vte_withhold_max_crcl is None:
            raise ValueError("a rule without bands states withhold_max_crcl")
        if (
            self.vte_withhold_max_crcl is not None
            and self.withhold_max_crcl is not None
            and self.vte_withhold_max_crcl < self.withhold_max_crcl
        ):
            raise ValueError("vte_withhold_max_crcl is not below withhold_max_crcl")
        return self

    @model_validator(mode="after")
    def _distinct_column_doses(self) -> _CountryRule:
        if self.columns:
            doses = [self.reference_dose_mg, *(c.reference_dose_mg for c in self.columns)]
            if self.reference_dose_mg is None or len(set(doses)) != len(doses):
                raise ValueError("a rule with columns states its own reference_dose_mg and every column another one")
        return self


class _VenousThromboembolism(BaseModel):
    """When an anticoagulant item treats venous thromboembolism (Issue #4285):
    a stay of one of ``disease_ids`` or a chronic condition whose ICD-10 code
    starts with one of ``icd_prefixes``."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    disease_ids: list[str] = Field(min_length=1)
    icd_prefixes: list[str] = Field(min_length=1)


class _ReviewStability(BaseModel):
    """The stability rule of the in-stay review (Issue #4421, a modelling
    choice of clinosim, see the YAML): an order a review replaced is not
    replaced again within ``dwell_days`` unless the clearance is at least
    ``min_band_steps`` band edges from the one it was decided at."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    dwell_days: int = Field(ge=0)
    min_band_steps: int = Field(ge=1)


class RenalAntibioticDosing(BaseModel):
    """Schema of ``reference_data/renal_antibiotic_dosing.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    cockcroft_gault: _CockcroftGault
    review_stability: _ReviewStability
    drugs: dict[str, dict[str, _CountryRule]] = Field(min_length=1)
    # Issue #4176: the oral bands of discharge prescription items, in the
    # schema of the antibiotic bands; each band states ``dose_mg``. Issue
    # #4432: a band is read for an item of its drug whatever its route (the US
    # subcutaneous enoxaparin is one).
    oral_bands: dict[str, dict[str, _CountryRule]] = Field(default_factory=dict)
    # Issue #4319: the reason logged when the admission order of a home drug
    # is withheld by its oral band (display: ``medication_hold_reasons.yaml``).
    oral_withhold_reason: str = Field(min_length=1)
    venous_thromboembolism: _VenousThromboembolism

    @model_validator(mode="after")
    def _oral_rules_apart(self) -> RenalAntibioticDosing:
        for drug, by_country in self.drugs.items():
            if any(
                rule.withhold_max_crcl is not None or rule.vte_withhold_max_crcl is not None
                for rule in by_country.values()
            ):
                raise ValueError(f"{drug}: withhold_max_crcl is an oral_bands rule only")
        for drug, by_country in self.oral_bands.items():
            for country, rule in by_country.items():
                if rule.columns or rule.first_dose_unchanged or rule.reference_dose_mg is not None or rule.hemodialysis:
                    raise ValueError(f"oral_bands {drug} {country}: bands and withhold_max_crcl only")
                if any(band.dose_mg is None for band in rule.bands):
                    raise ValueError(f"oral_bands {drug} {country}: every band states dose_mg")
                for limit in (rule.withhold_max_crcl, rule.vte_withhold_max_crcl):
                    if limit is not None and limit >= min((band.max_crcl for band in rule.bands), default=limit + 1):
                        raise ValueError(f"oral_bands {drug} {country}: withhold_max_crcl lies below every band")
        return self


class RenalDoseContext(NamedTuple):
    """What an order's renal dose is decided from: the stay's results
    (creatinine among them), the country and (Issue #4179) the patient's home
    creatinine (mg/dL, the chronic baseline before the illness), read at
    placement when no creatinine has been resulted by the order's first dose;
    ``None`` when not known."""

    results: Sequence[OrderResult]
    country: str
    home_creatinine: float | None = None


@cache
def _load_rules() -> RenalAntibioticDosing:
    return RenalAntibioticDosing.model_validate(load_validated_yaml(_REF, RenalAntibioticDosing))


def _creatinine_series(results: Sequence[OrderResult], lab: str) -> list[tuple[datetime, float]]:
    """The stay's resulted creatinine values, oldest first."""
    return sorted(
        (r.result_datetime, float(r.value))
        for r in results
        if r.lab_name == lab and isinstance(r.value, (int, float)) and r.result_datetime is not None
    )


def _creatinine_at(results: Sequence[OrderResult], at: datetime, lab: str) -> float | None:
    """The latest creatinine resulted at or before ``at``, else the stay's first."""
    series = _creatinine_series(results, lab)
    if not series:
        return None
    before = [v for when, v in series if when <= at]
    return before[-1] if before else series[0][1]


def creatinine_resulted_by(results: Sequence[OrderResult], at: datetime) -> float | None:
    """The latest creatinine resulted at or before ``at``; ``None`` when none is
    (Issue #4435). Unlike :func:`_creatinine_at`, whose fallback to the stay's
    first result is a rule written for the placement of an order in a stay, no
    later result stands in: a decision made at ``at`` reads only what exists by
    then."""
    from clinosim.modules.renal.aki_response import load_aki_response_rules

    before = [v for when, v in _creatinine_series(results, load_aki_response_rules().creatinine_lab) if when <= at]
    return before[-1] if before else None


def _rewritten_name(name: str, mg: float, interval: str, *, in_mg: bool = False) -> str:
    """``name`` with a written strength and interval following the new regimen."""
    new = f"{mg / _MG_PER_G:g}g" if mg >= _MG_PER_G and not in_mg else f"{mg:g}mg"
    per_kg = parse_strength(name, variant=StrengthVariant.MG_PER_KG)
    name = rewrite_dose(name, new, variant=StrengthVariant.MG_PER_KG if per_kg else StrengthVariant.MG_OR_G)
    # A once-daily regimen drops the written "q12h" for "daily" (Issue #3917).
    return _INTERVAL.sub("daily" if interval.upper() == "DAILY" else interval.lower(), name, count=1)


def creatinine_clearance(
    patient: Any, encounter_id: str, admission_datetime: datetime, at: datetime, context: RenalDoseContext
) -> float | None:
    """The Cockcroft-Gault creatinine clearance (mL/min) of a patient at ``at``:
    the latest creatinine resulted by then, else the stay's first; the age at
    admission and the weight charted on the encounter. ``None`` for a minor
    (under ``min_age_years``) or when no creatinine or weight gives one. Shared
    by the renal dosing of antibiotics and of the anticoagulants a complication
    starts (Issue #3864)."""
    from clinosim.modules.renal.aki_response import load_aki_response_rules

    creatinine = _creatinine_at(context.results, at, load_aki_response_rules().creatinine_lab)
    return _clearance(patient, encounter_id, admission_datetime, creatinine, context.country)


def clearance_of_creatinine(
    patient: Any, encounter_id: str, admission_datetime: datetime, creatinine: float | None, country: str
) -> float | None:
    """The Cockcroft-Gault creatinine clearance (mL/min) of a creatinine the
    caller chose (mg/dL), by the formula and inputs of
    :func:`creatinine_clearance`: the age at admission and the weight charted on
    the encounter; ``None`` for a minor or without a creatinine or weight.
    Issue #4394: the renal hold of a home medication at admission reads the
    patient's usual creatinine (the order is written before any result)."""
    return _clearance(patient, encounter_id, admission_datetime, creatinine, country)


def estimated_gfr_of_creatinine(patient: Any, at: datetime, creatinine: float | None, country: str) -> float | None:
    """The eGFR (mL/min/1.73 m2) of a creatinine the caller chose (mg/dL), by
    the country's equation (``physiology.egfr.estimated_gfr``, the equation of
    the record's eGFR results) at the patient's age in completed years at
    ``at``; ``None`` without a creatinine or for an age (or a child's missing
    height) no equation covers. Issue #4548: the renal holds of a drug whose
    label states eGFR read it."""
    from clinosim.age_bands import age_in_years
    from clinosim.modules.physiology.egfr import estimated_gfr

    if creatinine is None:
        return None
    age = age_in_years(getattr(patient, "date_of_birth", None), at)
    if age is None:
        age = int(getattr(patient, "age", 0) or 0)
    count("renal.estimated_gfr")
    return estimated_gfr(
        float(creatinine), age, str(getattr(patient, "sex", "") or ""), getattr(patient, "height_cm", None), country
    )


def estimated_gfr_at(patient: Any, at: datetime, context: RenalDoseContext) -> float | None:
    """The eGFR (mL/min/1.73 m2) of a patient at ``at`` from the creatinine
    :func:`creatinine_clearance` reads (the latest resulted by then, else the
    stay's first), by :func:`estimated_gfr_of_creatinine` (Issue #4548)."""
    from clinosim.modules.renal.aki_response import load_aki_response_rules

    creatinine = _creatinine_at(context.results, at, load_aki_response_rules().creatinine_lab)
    return estimated_gfr_of_creatinine(patient, at, creatinine, context.country)


def _clearance(
    patient: Any, encounter_id: str, admission_datetime: datetime, creatinine: float | None, country: str
) -> float | None:
    """The Cockcroft-Gault clearance of ``creatinine`` (mL/min): the age at
    admission in completed years (Issue #4557) and the weight charted on the
    encounter; ``None`` for a minor or without a creatinine or weight."""
    from clinosim.age_bands import age_in_years
    from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg

    rules = _load_rules()
    # Completed years (Issue #4557), the age every other part of the record states.
    age_years = age_in_years(getattr(patient, "date_of_birth", None), admission_datetime)
    if age_years is None:
        age_years = int(getattr(patient, "age", 0) or 0)
    if age_years < rules.cockcroft_gault.min_age_years:
        return None
    if creatinine is None:
        return None
    weight = encounter_weight_kg(patient, encounter_id, admission_datetime, country)
    count("renal.creatinine_clearance")
    count("renal.cockcroft_gault.antibiotic")
    cg = rules.cockcroft_gault
    # The guarded edge policy: no clearance without a positive weight and
    # creatinine, or at an age at or above the base (Issue #4136).
    return cockcroft_gault(
        age_years,
        weight,
        creatinine,
        str(patient.sex),
        age_base=cg.age_base,
        denominator=cg.denominator,
        female_factor=cg.female_factor,
        guard=True,
    )


def _written_mg(order: Order, patient: Any, admission_datetime: datetime, context: RenalDoseContext) -> float | None:
    """The mg of one written dose; a per-kg dose is for the weight charted on
    the encounter, capped at the written maximum. ``None`` for any other unit."""
    from clinosim.modules.population.encounter_anthropometry import encounter_weight_kg

    unit = str(order.dose_unit).lower()
    quantity = float(order.dose_quantity or 0.0)
    if unit in _MG_PER_UNIT:
        return quantity * _MG_PER_UNIT[unit]
    if unit == "mg/kg":
        mg = quantity * encounter_weight_kg(patient, order.encounter_id, admission_datetime, context.country)
        return min(mg, float(order.dose_max_quantity)) if order.dose_max_quantity else mg
    return None


def _written_interval_hours(order: Order) -> float | None:
    """Hours between the written doses; ``None`` when the order states no
    per-day count."""
    per_day = order.frequency_per_day
    return _HOURS_PER_DAY / per_day if per_day else None


def _frequency(interval_hours: int) -> tuple[str, int | None]:
    """The frequency label and per-day count of a band's interval; a cadence
    longer than a day ("q48h") has no per-day count, like a weekly order."""
    if interval_hours == _HOURS_PER_DAY:
        return "daily", 1
    if interval_hours > _HOURS_PER_DAY:
        return f"q{interval_hours}h", None
    return f"q{interval_hours}h", _HOURS_PER_DAY // interval_hours


def _column(rule: _CountryRule, order: Order) -> tuple[float | None, list[_Band], _HemodialysisRow | None]:
    """The reference dose, bands and hemodialysis row of the label column that
    ``order``'s written dose selects: the column of ``rule.columns`` written
    with exactly that dose (in mg or g), else the rule's own."""
    per_unit = _MG_PER_UNIT.get(str(order.dose_unit).lower())
    if per_unit is not None and order.dose_quantity is not None:
        written_mg = float(order.dose_quantity) * per_unit
        for column in rule.columns:
            if abs(written_mg - column.reference_dose_mg) <= _SAME_DOSE_TOLERANCE_MG:
                return column.reference_dose_mg, column.bands, column.hemodialysis
    return rule.reference_dose_mg, rule.bands, rule.hemodialysis


def is_on_maintenance_dialysis(patient: Any) -> bool:
    """Whether ``patient`` is on maintenance dialysis (the marker of
    ``patient.dialysis_marker``, Issue #4644): the renal dosing then reads the
    label's hemodialysis row, not a clearance band (Issue #4646)."""
    return bool(getattr(patient, "maintenance_dialysis", False))


def _rule(order: Order, country: str) -> _CountryRule | None:
    """The renal dose rule of ``order``'s drug in ``country``; ``None`` when
    its label was not read for that country."""
    return _load_rules().drugs.get(order.drug_id or drug_ref(order.display_name or ""), {}).get(country_code(country))


def has_renal_dose_rule(order: Order, country: str) -> bool:
    """Whether ``order``'s drug has a renal dose rule in ``country`` (read from
    the drug alone: the order need not be enriched)."""
    return _rule(order, country) is not None


def keeps_first_dose(order: Order, country: str) -> bool:
    """Whether the label of ``order``'s drug fixes the first dose apart from
    the renal maintenance regimen (``first_dose_unchanged``)."""
    rule = _rule(order, country)
    kept = bool(rule and rule.first_dose_unchanged)
    count("renal.antibiotic_dose.first_dose_kept", when=kept)
    return kept


def _decidable_rule(order: Order, country: str) -> _CountryRule | None:
    """The rule that decides ``order``'s renal dose; ``None`` for an order
    already decided, without a parsed dose, a one-time dose, an oral order or
    a drug and country whose label was not read."""
    if order.renal_crcl_ml_per_minute is not None or order.dose_quantity is None or order.single_dose:
        return None  # a one-time dose has no interval to adjust (the labels' tables follow the initial dose)
    if str(order.route or "").upper() == "PO":
        return None  # the labels' tables are for the injections (oral vancomycin is not absorbed)
    return _rule(order, country)


def apply_renal_dose_at_placement(
    order: Order, patient: Any, admission_datetime: datetime, first_dose_at: datetime, context: RenalDoseContext
) -> bool:
    """Decide the renal dose of an antibiotic ``order`` when it is placed
    (Issue #4179), for its first dose at ``first_dose_at``, from what is known
    then: the latest creatinine resulted by ``first_dose_at``, else the
    patient's home creatinine (``context.home_creatinine``); a creatinine
    resulted later is not read. The order then states the dose that is given
    before any step reads it, and the MAR only charts it. A drug whose label
    fixes the first dose (``first_dose_unchanged``) is decided too: the order
    states the maintenance regimen and the caller records the written first
    dose (``order.renal_placement``). Returns whether the order was decided
    now; ``False`` for an order already decided, without a rule, or when
    neither a result nor a home creatinine is known (the order is given as
    written). ``order`` is an enriched medication order."""
    rule = _decidable_rule(order, context.country)
    if rule is None:
        return False
    creatinine, source = _placement_creatinine(context, first_dose_at)
    count(f"renal.antibiotic_dose.placement.{source}")
    if creatinine is None:
        return False
    count("renal.antibiotic_dose.placement.first_dose_label", when=rule.first_dose_unchanged)
    crcl = _clearance(patient, order.encounter_id, admission_datetime, creatinine, context.country)
    if crcl is None:
        return False
    _apply_band(order, patient, admission_datetime, crcl, rule, context)
    return True


def apply_renal_dose(
    order: Order, patient: Any, admission_datetime: datetime, at: datetime, context: RenalDoseContext
) -> None:
    """Decide the renal dose of an antibiotic ``order`` for a first dose at
    ``at``, in place, from the latest creatinine resulted by then, else the
    stay's first; a no-op for an order already decided, an unlisted drug or
    country, or a patient without a clearance. Idempotent. The age is the age
    at admission and the weight the one charted on the encounter. Used for an
    order written once the stay's results are known (the hospital-acquired
    infection antibiotics, Issue #4019); an order the stay places is decided
    by ``apply_renal_dose_at_placement``."""
    rule = _decidable_rule(order, context.country)
    if rule is None:
        return
    crcl = creatinine_clearance(patient, order.encounter_id, admission_datetime, at, context)
    if crcl is None:
        return
    _apply_band(order, patient, admission_datetime, crcl, rule, context)


class RenalDoseReview(NamedTuple):
    """A creatinine resulted after an order was decided that changes its
    regimen (Issue #4316): when it was resulted, the clearance it gives and
    the regimen for that clearance (a copy of the order as written, decided
    for it). ``withhold`` (Issue #4422): the oral band of a drug rules it out
    at that clearance, so the order stops and ``regimen`` is ``None``."""

    result_datetime: datetime
    crcl: float
    regimen: Order | None
    withhold: bool = False


def written_renal_regimen(order: Order) -> dict[str, Any]:
    """The regimen fields of ``order`` as written (``Order.renal_written_regimen``,
    Issue #4316), recorded before a renal band rewrites them."""
    return {name: getattr(order, name) for name in _REGIMEN_FIELDS}


def has_renal_review_rule(order: Order, country: str) -> bool:
    """Whether the renal dose of ``order`` is reviewed when a creatinine
    results (``review_renal_dose``): its drug has an antibiotic renal dose
    rule in ``country`` or (Issue #4422) an oral band (``oral_bands``)
    and the order is oral (read from the drug and route alone)."""
    return has_renal_dose_rule(order, country) or _is_oral_band_order(order, country)


def _is_oral_band_order(order: Order, country: str) -> bool:
    """Whether ``order`` is an oral order of a drug with an oral band in
    ``country`` and without an antibiotic rule (Issue #4422)."""
    return (
        _rule(order, country) is None
        and str(order.route or "").upper() == "PO"
        and _oral_band_rule(order.drug_id or drug_ref(order.display_name or ""), country) is not None
    )


def review_renal_dose(
    order: Order,
    patient: Any,
    admission_datetime: datetime,
    context: RenalDoseContext,
    *,
    decided_at: datetime,
    disease_id: str = "",
    last_change_at: datetime | None = None,
) -> RenalDoseReview | None:
    """Review the renal dose of a running antibiotic ``order`` decided for its
    first dose at ``decided_at`` (Issue #4316): the latest creatinine resulted
    after then gives the clearance, and the order as written
    (``Order.renal_written_regimen``, else the order itself) is decided for it
    by the same bands. Returns the review when that regimen differs from the
    order's (dose, unit or frequency: a band change in either direction, a
    recovered clearance giving the written regimen again), else ``None``: no
    result after ``decided_at``, the same regimen, an order never decided
    (``renal_crcl_ml_per_minute`` unset: a minor, or nothing known at placement), a
    one-time or rule-less order, or no clearance. An oral order of a drug
    with an oral band (Issue #4422: a continued home drug) is reviewed by that
    band instead (``_review_oral_band``), from every result of the stay.
    ``disease_id`` is the stay's (the venous thromboembolism limit of the
    oral bands). ``last_change_at`` (Issue #4421): when a review last replaced
    the order's regimen (``None`` for an order no review has replaced); a
    regimen change of an antibiotic within ``review_stability.dwell_days`` of
    it, to a clearance less than ``review_stability.min_band_steps`` band
    edges from the one the order was decided at, is not returned (counted
    ``renal.antibiotic_dose.review.dwell_held``): a modelling choice of
    clinosim (see the YAML). Draws nothing."""
    from clinosim.modules.renal.aki_response import load_aki_response_rules

    if order.renal_crcl_ml_per_minute is None:
        return None
    oral = _is_oral_band_order(order, context.country)
    later = [
        (when, value)
        for when, value in _creatinine_series(context.results, load_aki_response_rules().creatinine_lab)
        if oral or when > decided_at
    ]
    if not later:
        return None
    regimen = replace(
        order,
        **order.renal_written_regimen,
        notes=list(order.notes),
        renal_crcl_ml_per_minute=None,
        renal_dose_adjusted=False,
        renal_first_dose="",
        renal_first_dose_name="",
        renal_written_regimen={},
    )
    if oral:
        resulted_at, creatinine = later[-1]
        return _review_oral_band(
            order, regimen, patient, admission_datetime, context, max(resulted_at, decided_at), creatinine, disease_id
        )
    rule = _decidable_rule(regimen, context.country)
    if rule is None:
        return None
    resulted_at, creatinine = later[-1]
    crcl = _clearance(patient, order.encounter_id, admission_datetime, creatinine, context.country)
    if crcl is None:
        return None
    _apply_band(regimen, patient, admission_datetime, crcl, rule, context, counted=False)
    if (regimen.dose_quantity, regimen.dose_unit, regimen.frequency) == (
        order.dose_quantity,
        order.dose_unit,
        order.frequency,
    ):
        count("renal.antibiotic_dose.review.same_regimen")
        return None
    if last_change_at is not None and _is_held_by_dwell(
        rule, regimen, order.renal_crcl_ml_per_minute, crcl, resulted_at - last_change_at
    ):
        count("renal.antibiotic_dose.review.dwell_held")
        return None
    if not regimen.renal_dose_adjusted:
        regimen.clinical_intent += t("order_intent.dose_restored_crcl", "en", crcl=f"{crcl:.0f}")
        regimen.clinical_intent_ja += t("order_intent.dose_restored_crcl", "ja", crcl=f"{crcl:.0f}")
    return RenalDoseReview(resulted_at, crcl, regimen)


def _band_steps(rule: _CountryRule, order: Order, crcl_a: float, crcl_b: float) -> int:
    """The band edges (``max_crcl`` of the bands ``order`` is decided by)
    lying between two clearances (a band applies to a rounded clearance up to
    its ``max_crcl``)."""
    low, high = sorted((round(crcl_a), round(crcl_b)))
    return sum(low <= band.max_crcl < high for band in _column(rule, order)[1])


def _is_held_by_dwell(
    rule: _CountryRule, order: Order, decided_crcl: float, crcl: float, since_change: timedelta
) -> bool:
    """Whether a regimen change of a reviewed antibiotic is held back
    (Issue #4421): a review replaced the order ``since_change`` ago, under
    ``dwell_days``, and the clearance ``crcl`` is fewer than
    ``min_band_steps`` band edges from ``decided_crcl``, the one the running
    order was decided at."""
    stability = _load_rules().review_stability
    return since_change < timedelta(days=stability.dwell_days) and (
        _band_steps(rule, order, decided_crcl, crcl) < stability.min_band_steps
    )


def _apply_band(
    order: Order,
    patient: Any,
    admission_datetime: datetime,
    crcl: float,
    rule: _CountryRule,
    context: RenalDoseContext,
    *,
    counted: bool = True,
) -> None:
    """Rewrite ``order`` for the band of ``rule`` its clearance ``crcl`` falls
    in (or keep it as written) and record the clearance. ``counted``: whether
    the decision counts as one of an order (a review's candidate regimen,
    Issue #4316, counts its own paths)."""
    order.renal_crcl_ml_per_minute = round(crcl, 1)
    count("renal.antibiotic_dose.clearance_recorded", when=counted)
    reference_dose_mg, bands, hemodialysis = _column(rule, order)
    ordered_bands = sorted(bands, key=lambda b: b.max_crcl)
    dialysis_basis = ""
    band: _DoseStep | None
    if is_on_maintenance_dialysis(patient):
        # Issue #4646: a patient on maintenance dialysis takes the label's
        # hemodialysis row; a drug whose label states none keeps its lowest band.
        band = hemodialysis or ordered_bands[0]
        dialysis_basis = "hemodialysis_row" if hemodialysis else "lowest_band"
        count(f"renal.antibiotic_dose.dialysis.{dialysis_basis}", when=counted)
    else:
        band = next((b for b in ordered_bands if round(crcl) <= b.max_crcl), None)
    if band is None:
        return
    written_interval = _written_interval_hours(order)
    if written_interval is not None and band.interval_hours < written_interval:
        return  # an order given less often than the band is not made more frequent
    if band.daily_dose_mg is not None:
        # An absolute daily dose (vancomycin): the written dose may be weight
        # based, and a regimen already at or below the label dose is kept.
        written_mg = _written_mg(order, patient, admission_datetime, context)
        if written_mg is None or written_mg * (order.frequency_per_day or 1) <= band.daily_dose_mg:
            return
        mg = band.daily_dose_mg * band.interval_hours / _HOURS_PER_DAY
    else:
        per_unit = _MG_PER_UNIT.get(str(order.dose_unit).lower())
        if per_unit is None or order.dose_quantity is None:
            return
        written_mg = float(order.dose_quantity) * per_unit
        if reference_dose_mg is not None and abs(written_mg - reference_dose_mg) > _SAME_DOSE_TOLERANCE_MG:
            return
        # A label table stated in mg per dose (``dose_mg``) or as a fraction of the written dose.
        mg = band.dose_mg if band.dose_mg is not None else written_mg * (band.dose_factor or 1.0)
    frequency, per_day = _frequency(band.interval_hours)
    if abs(mg - written_mg) < _SAME_DOSE_TOLERANCE_MG and (order.frequency or "").upper() == frequency:
        return
    if not order.renal_written_regimen:
        # Issue #4316: the regimen as written, for a later band change.
        order.renal_written_regimen = written_renal_regimen(order)
    in_mg = mg < _MG_PER_G or band.daily_dose_mg is not None  # a label table stated in mg stays in mg
    order.dose_unit = "mg" if in_mg else "g"
    order.dose_quantity = round(mg if in_mg else mg / _MG_PER_G, 3)
    order.dose_max_quantity = None  # a per-kg order's cap does not apply to the absolute dose
    order.frequency = frequency
    order.frequency_per_day = per_day
    order.display_name = _rewritten_name(order.display_name or "", mg, frequency, in_mg=in_mg)
    order.renal_dose_adjusted = True
    count("renal.antibiotic_dose.adjusted", when=counted)
    if hemodialysis is not None and band is hemodialysis and hemodialysis.supplemental_dose_mg is not None:
        order.hemodialysis_supplemental_dose_mg = hemodialysis.supplemental_dose_mg  # Issue #4657
    for lang, field in (("en", "clinical_intent"), ("ja", "clinical_intent_ja")):
        note = _dose_adjusted_note(lang, crcl, dialysis_basis, hemodialysis if band is hemodialysis else None, order)
        setattr(order, field, (getattr(order, field) or "") + note)


def _dose_adjusted_note(lang: str, crcl: float, dialysis_basis: str, row: _HemodialysisRow | None, order: Order) -> str:
    """The intent note of an adjusted order in ``lang``: the clearance it was
    adjusted for, or (Issue #4646) the maintenance hemodialysis it was adjusted
    for, with the label's supplemental dose after each session when the row
    states one."""
    if not dialysis_basis:
        return t("order_intent.dose_adjusted_crcl", lang, crcl=f"{crcl:.0f}")
    note = t(f"order_intent.dose_adjusted_{dialysis_basis}", lang)
    if row is not None and row.supplemental_dose_mg is not None:
        dose = (
            f"{row.supplemental_dose_mg / _MG_PER_G:g} g"
            if row.supplemental_dose_mg >= _MG_PER_G
            else f"{row.supplemental_dose_mg:g} mg"
        )
        note += t("order_intent.hemodialysis_supplemental_dose", lang, dose=dose)
        count("renal.antibiotic_dose.dialysis.supplemental_dose_stated")
    return note


class OralBandDecision(NamedTuple):
    """The renal decision on one discharge prescription item (Issue #4176):
    ``withhold`` (the label contraindicates or does not recommend the drug at
    the clearance), else the ``dose`` text to state and whether it was
    lowered (``adjusted``)."""

    withhold: bool
    dose: str
    adjusted: bool


def _oral_band_rule(drug_id: str, country: str) -> _CountryRule | None:
    return _load_rules().oral_bands.get(drug_id, {}).get(country_code(country))


def oral_withhold_reason() -> str:
    """The reason logged when the admission order of a continued home drug
    is withheld by its oral band (Issue #4319)."""
    return _load_rules().oral_withhold_reason


def treats_venous_thromboembolism(patient: Any, disease_id: str = "") -> bool:
    """Whether an anticoagulant of ``patient`` treats venous thromboembolism
    (Issue #4285): the stay's ``disease_id`` is a venous thromboembolism
    disease, or the patient carries a chronic condition of a venous
    thromboembolism code (``venous_thromboembolism`` of
    ``renal_antibiotic_dosing.yaml``). The labels' stricter clearance limit of
    that indication (``vte_withhold_max_crcl``) then applies."""
    vte = _load_rules().venous_thromboembolism
    if disease_id in vte.disease_ids:
        return True
    prefixes = tuple(vte.icd_prefixes)
    return any(str(c.code).startswith(prefixes) for c in getattr(patient, "chronic_conditions", None) or [])


def has_oral_band(drug_id: str, country: str) -> bool:
    """Whether ``drug_id`` has an oral discharge band for ``country``."""
    return _oral_band_rule(drug_id, country) is not None


def _decide_oral_band(
    drug_id: str, country: str, dose: str, per_day: int | None, crcl: float, vte: bool = False, dialysis: bool = False
) -> tuple[OralBandDecision, str] | None:
    """The oral band decision on ``drug_id`` written as ``dose`` given
    ``per_day`` times a day at the clearance ``crcl``, with its outcome
    (``withheld``, ``no_band``, ``interval_differs``, ``at_or_below_band``,
    ``adjusted``); ``None`` for a drug or country without an oral band. The
    band is the first whose ``max_crcl`` the rounded clearance does not
    exceed (the convention of ``apply_renal_dose``). The lowest applicable
    dose wins: a dose at or below the band dose, a cadence that is not the
    band's interval and a clearance above every band keep the written dose.
    ``vte``: the item treats venous thromboembolism
    (``treats_venous_thromboembolism``), so the rule's ``vte_withhold_max_crcl``
    applies too (Issue #4285). ``dialysis``: the patient is on maintenance
    dialysis (Issue #4646): no oral label read states a hemodialysis dose row,
    so the lowest band applies, as at a clearance of 0 (a drug whose label
    rules out the lowest clearance is withheld). Counts nothing (the caller
    counts its own path)."""
    rule = _oral_band_rule(drug_id, country)
    if rule is None:
        return None
    rounded = 0 if dialysis else round(crcl)
    limits = [rule.withhold_max_crcl, rule.vte_withhold_max_crcl if vte else None]
    if any(limit is not None and rounded <= limit for limit in limits):
        return OralBandDecision(True, dose, False), "withheld"
    band = next((b for b in sorted(rule.bands, key=lambda b: b.max_crcl) if rounded <= b.max_crcl), None)
    strength = parse_strength(dose, variant=StrengthVariant.MG_OR_G)
    if band is None or band.dose_mg is None or strength is None:
        return OralBandDecision(False, dose, False), "no_band"
    written_mg = float(strength.group(1)) * _MG_PER_UNIT[strength.group(2).lower()]
    if per_day is None or _HOURS_PER_DAY / per_day != band.interval_hours:
        return OralBandDecision(False, dose, False), "interval_differs"
    if written_mg <= band.dose_mg + _SAME_DOSE_TOLERANCE_MG:
        return OralBandDecision(False, dose, False), "at_or_below_band"
    return OralBandDecision(
        False, rewrite_dose(dose, f"{band.dose_mg:g}mg", variant=StrengthVariant.MG_OR_G), True
    ), "adjusted"


def _count_oral_band(prefix: str, outcome: str, rule: _CountryRule, crcl: float) -> None:
    """Count the outcome of an oral band decision under ``prefix`` at the
    clearance ``crcl``."""
    count(f"{prefix}.{outcome}", when=outcome != "no_band")
    # Issue #4285: a label that contraindicates without a dose band (the
    # Japanese apixaban and warfarin inserts).
    count(f"{prefix}.withheld_without_band", when=outcome == "withheld" and not rule.bands)
    # Issue #4285: withheld only by the venous thromboembolism limit.
    count(
        f"{prefix}.withheld_vte_limit",
        when=outcome == "withheld" and (rule.withhold_max_crcl is None or round(crcl) > rule.withhold_max_crcl),
    )


def oral_band_decision(
    drug_id: str,
    country: str,
    dose: str,
    per_day: int | None,
    crcl: float,
    *,
    vte: bool = False,
    dialysis: bool = False,
) -> OralBandDecision | None:
    """The renal decision on a discharge item of ``drug_id`` written as
    ``dose`` (its text; the mg of its first strength) given ``per_day`` times
    a day, at the creatinine clearance ``crcl``, ``vte`` when the item treats
    venous thromboembolism; ``None`` for a drug or country without a
    discharge band (``_decide_oral_band``, the one rule the admission order
    of a home drug reads too, Issue #4319); ``dialysis``: the patient is on
    maintenance dialysis (Issue #4646, ``on_maintenance_dialysis``)."""
    decided = _decide_oral_band(drug_id, country, dose, per_day, crcl, vte, dialysis)
    if decided is None:
        return None
    decision, outcome = decided
    rule = _oral_band_rule(drug_id, country)
    if rule is not None:
        _count_oral_band("renal.discharge_dose", outcome, rule, crcl)
    return decision


class OralRenalDose(NamedTuple):
    """The renal decision on the admission order of a continued home drug
    with an oral band (Issue #4319): the band decision and the clearance
    (mL/min) it was made at."""

    decision: OralBandDecision
    crcl: float


def _placement_creatinine(context: RenalDoseContext, first_dose_at: datetime) -> tuple[float | None, str]:
    """The creatinine an order placed for a first dose at ``first_dose_at`` is
    decided from, and its source: the latest creatinine resulted by then
    (``decided``), else the patient's home creatinine (``home_creatinine``),
    else none (``no_creatinine``)."""
    from clinosim.modules.renal.aki_response import load_aki_response_rules

    resulted = [
        value
        for when, value in _creatinine_series(context.results, load_aki_response_rules().creatinine_lab)
        if when <= first_dose_at
    ]
    if resulted:
        return resulted[-1], "decided"
    if context.home_creatinine is not None:
        return context.home_creatinine, "home_creatinine"
    return None, "no_creatinine"


def oral_renal_dose_at_placement(
    drug_id: str,
    dose: str,
    per_day: int | None,
    patient: Any,
    encounter_id: str,
    admission_datetime: datetime,
    first_dose_at: datetime,
    context: RenalDoseContext,
    disease_id: str = "",
) -> OralRenalDose | None:
    """The oral band decision (``oral_bands`` of
    ``renal_antibiotic_dosing.yaml``, the discharge item's rule) on the
    admission order of a continued home drug ``drug_id`` written as ``dose``
    given ``per_day`` times a day (Issue #4319), decided when the order is
    placed for its first dose at ``first_dose_at``: from the latest creatinine
    resulted by then, else the patient's home creatinine
    (``context.home_creatinine``), the clearance of ``apply_renal_dose_at_placement``.
    ``None`` for a drug or country without an oral band, or without a
    clearance (a minor, no creatinine). The venous thromboembolism limit
    applies when the stay (``disease_id``) or a chronic condition is one
    (``treats_venous_thromboembolism``, Issue #4285). Draws nothing."""
    rule = _oral_band_rule(drug_id, context.country)
    if rule is None:
        return None
    creatinine, source = _placement_creatinine(context, first_dose_at)
    count(f"renal.home_medication_dose.placement.{source}")
    crcl = _clearance(patient, encounter_id, admission_datetime, creatinine, context.country)
    if crcl is None:
        return None
    vte = treats_venous_thromboembolism(patient, disease_id)
    decided = _decide_oral_band(drug_id, context.country, dose, per_day, crcl, vte, is_on_maintenance_dialysis(patient))
    if decided is None:
        return None
    decision, outcome = decided
    count("renal.home_medication_dose.clearance_recorded")
    _count_oral_band("renal.home_medication_dose", outcome, rule, crcl)
    return OralRenalDose(decision, crcl)


def _review_oral_band(
    order: Order,
    regimen: Order,
    patient: Any,
    admission_datetime: datetime,
    context: RenalDoseContext,
    resulted_at: datetime,
    creatinine: float,
    disease_id: str,
) -> RenalDoseReview | None:
    """The review of a running oral ``order`` of a drug with an oral band
    (Issue #4422) at the latest creatinine of the stay: ``regimen`` (the order
    as written) decided by the band (``_decide_oral_band``, the rule of the
    admission order and of the discharge item). A clearance the label rules
    out withholds the drug (``withhold``); a band dose below the written dose
    gives that dose, else the written regimen; ``None`` when that is the
    order's regimen, or without a clearance. ``resulted_at`` is the result's
    time, not before the order's first dose (the placement read no result).
    Counts each outcome under ``renal.home_medication_dose.review``."""
    drug_id = order.drug_id or drug_ref(order.display_name or "")
    rule = _oral_band_rule(drug_id, context.country)
    crcl = _clearance(patient, order.encounter_id, admission_datetime, creatinine, context.country)
    if rule is None or crcl is None or regimen.dose_quantity is None:
        return None
    vte = treats_venous_thromboembolism(patient, disease_id)
    written_dose = f"{regimen.dose_quantity:g}{regimen.dose_unit}"
    decided = _decide_oral_band(
        drug_id,
        context.country,
        written_dose,
        regimen.frequency_per_day,
        crcl,
        vte,
        is_on_maintenance_dialysis(patient),
    )
    if decided is None:
        return None
    decision, outcome = decided
    if decision.withhold:
        _count_oral_band("renal.home_medication_dose.review", outcome, rule, crcl)
        return RenalDoseReview(resulted_at, crcl, None, withhold=True)
    regimen.renal_crcl_ml_per_minute = round(crcl, 1)
    crcl_text = f"{crcl:.0f}"
    if decision.adjusted:
        regimen.renal_written_regimen = written_renal_regimen(regimen)
        band = parse_strength(decision.dose, variant=StrengthVariant.MG_OR_G)
        if band is None:  # an adjusted dose states the band's mg
            return None
        band_dose = band.group(0)
        regimen.dose_quantity = float(band.group(1))
        regimen.dose_unit = band.group(2).lower()
        regimen.dose_max_quantity = None
        regimen.display_name = rewrite_dose(regimen.display_name or "", band_dose, variant=StrengthVariant.MG_OR_G)
        regimen.renal_dose_adjusted = True
        for lang, field in (("en", "clinical_intent"), ("ja", "clinical_intent_ja")):
            text = rewrite_dose(getattr(regimen, field) or "", band_dose, variant=StrengthVariant.MG_OR_G)
            setattr(
                regimen,
                field,
                text + t("order_intent.oral_band_dose_crcl", lang, crcl=crcl_text, written=written_dose),
            )
    if (regimen.dose_quantity, regimen.dose_unit, regimen.frequency) == (
        order.dose_quantity,
        order.dose_unit,
        order.frequency,
    ):
        count("renal.home_medication_dose.review.same_regimen")
        return None
    _count_oral_band("renal.home_medication_dose.review", outcome, rule, crcl)
    if not regimen.renal_dose_adjusted:
        regimen.clinical_intent += t("order_intent.dose_restored_crcl", "en", crcl=crcl_text)
        regimen.clinical_intent_ja += t("order_intent.dose_restored_crcl", "ja", crcl=crcl_text)
    return RenalDoseReview(resulted_at, crcl, regimen)
