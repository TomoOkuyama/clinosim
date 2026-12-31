"""Carries out the actions that a complication of a disease protocol declares: the empirical
antibiotic of an infectious complication, the airway action (intubation, mechanical ventilation),
therapeutic anticoagulation of a blood clot, holding an anticoagulant on a bleed, and the IV acid
suppression of a gastrointestinal bleed. It adds the matching orders to the generated inpatient
stay.

A disease YAML lists ``actions`` on a complication. Only ``icu_transfer`` was
ever acted on, so an infectious complication (aspiration pneumonia, urinary
tract infection, surgical site infection, sepsis, ...) got no antibiotic. This
module resolves the antibiotic actions: the one canonical spelling of an
action, and the empirical regimen of a complication, taken from the first-line
antibiotics of the disease protocol that the reference data names for it. The
airway action (intubation / mechanical ventilation, Issue #3639) is resolved
here too, and (Issue #3864) the anticoagulation / acid-suppression treatment
actions: therapeutic anticoagulation of a venous thromboembolism, the hold of a
running anticoagulant on a bleed, and the IV PPI of a gastrointestinal bleed
(regimens from the protocols the reference data names, renal handling from the
entry's ``renal_adjustment``, the discharge continuation of a started
anticoagulant); the diagnosis a complication gives the stay is in
``complication_dx`` (Issue #3673).
Values live in ``reference_data/complication_actions.yaml``. Everything here is
RNG-free.

See Issue #3543.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StrictStr, StringConstraints, model_validator

from clinosim.codes.drugs import drug_classes
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules._shared import COMPLICATION_TREATMENT_ORDER_ID_MARKER
from clinosim.modules.drug_safety import active_medications
from clinosim.modules.order.stop_marker import (
    STOP_REASON_COMPLICATION_HOLD,
    STOP_REASON_COMPLICATION_STOP,
    is_complication_hold,
    is_stop_marker,
    stopped_drug,
)
from clinosim.types.complication_discharge import StayBleedHold
from clinosim.types.encounter import Order, OrderStatus, OrderType

_Slug = StrictStr
# An ICD-10 category (three characters, Issue #4303).
_IcdCategory = Annotated[StrictStr, StringConstraints(pattern=r"^[A-Z][0-9]{2}$")]


class SeverityCriterion(BaseModel):
    """One lab limit of a severity rule (Issue #3896): the latest result of
    ``lab`` at or before the onset is ``at_least`` (>=) or ``above`` (>) the
    limit."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    lab: _Slug
    at_least: float | None = None
    above: float | None = None

    @model_validator(mode="after")
    def _one_limit(self) -> SeverityCriterion:
        if (self.at_least is None) == (self.above is None):
            raise ValueError("a severity criterion has either at_least or above")
        return self


class SeverityRule(BaseModel):
    """A stay is ``severe`` when any criterion holds, else ``non_severe``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    criteria: tuple[SeverityCriterion, ...] = Field(min_length=1)


class CountedCriteria(BaseModel):
    """A label's "at least ``at_least`` of" dose rule (Issue #4251): each
    criterion that is set is met by the age at admission in completed years
    (``>= age_years_at_least``), the charted body weight (``<=
    weight_kg_at_most``) or the latest serum creatinine resulted by the
    decision time (``>= serum_creatinine_mg_dl_at_least``, mg/dL). A value that
    is not known does not meet its criterion."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at_least: int = Field(gt=0)
    age_years_at_least: int | None = Field(default=None, gt=0)
    weight_kg_at_most: float | None = Field(default=None, gt=0)
    serum_creatinine_mg_dl_at_least: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _enough_criteria(self) -> CountedCriteria:
        given = self.criteria_count()
        if given < 2:
            raise ValueError("a counted rule names at least two criteria")
        if self.at_least > given:
            raise ValueError(f"at_least {self.at_least} exceeds the {given} criteria named")
        return self

    def criteria_count(self) -> int:
        """The number of criteria the rule names."""
        limits = (self.age_years_at_least, self.weight_kg_at_most, self.serum_creatinine_mg_dl_at_least)
        return sum(limit is not None for limit in limits)

    def met(self, age_years: int | None, weight_kg: float | None, serum_creatinine_mg_dl: float | None) -> int:
        """The number of criteria the values meet (a ``None`` value meets none)."""
        checks = (
            (self.age_years_at_least, age_years, lambda limit, value: value >= limit),
            (self.weight_kg_at_most, weight_kg, lambda limit, value: value <= limit),
            (self.serum_creatinine_mg_dl_at_least, serum_creatinine_mg_dl, lambda limit, value: value >= limit),
        )
        return sum(limit is not None and value is not None and holds(limit, value) for limit, value, holds in checks)


class DoseReduction(BaseModel):
    """A drug's reduced dose by patient state (Issue #3896): ``dose`` replaces
    the entry's dose when the body weight is at most ``weight_kg_at_most``, the
    patient takes one of ``interacting_drugs`` (catalog drug ids), or (Issue
    #4251) the patient meets ``at_least_of`` (:class:`CountedCriteria`).
    ``protocols`` limits the rule to the entries of those disease protocols
    (the label's indication; empty: every entry of the drug). ``chronic_conditions``
    (Issue #4303, ICD-10 categories) extends that scope to a continued home
    medication of a patient who carries one of those chronic diagnoses.

    ``dose_text`` is empty (Issue #4252): the reduced dose is a dose string
    like any other, so every path renders it from the structured dose (FHIR
    ``doseAndRate``, the generated Japanese word order). The field stays only
    because the discharge builder still reads it; an authored text there
    would replace the generated one."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    protocols: tuple[_Slug, ...] = ()
    chronic_conditions: tuple[_IcdCategory, ...] = ()
    weight_kg_at_most: float | None = Field(default=None, gt=0)
    interacting_drugs: tuple[_Slug, ...] = ()
    at_least_of: CountedCriteria | None = None
    dose: _Slug
    dose_text: dict[_Slug, _Slug] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _has_a_condition(self) -> DoseReduction:
        if self.weight_kg_at_most is None and not self.interacting_drugs and self.at_least_of is None:
            raise ValueError("a dose reduction with no condition")
        from clinosim.modules.disease.reference_ids import known_disease_ids

        unknown = set(self.protocols) - set(known_disease_ids())
        if unknown:
            raise ValueError(f"protocols names an unknown disease protocol: {sorted(unknown)}")
        return self


class StepDown(BaseModel):
    """The oral step-down that follows a ``course_days`` IV course (Issue #3896):
    the first ``route`` entry of the same block and class, given from the end of
    the IV course until ``total_days`` after the onset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    route: _Slug
    total_days: int = Field(gt=0)


class OralSwitch(BaseModel):
    """When the oral agent that follows a parenteral lead-in starts (Issue
    #4088): ``after_infusion_stop_hours`` after the unfractionated heparin
    infusion stops, as the oral agent's label states."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    after_infusion_stop_hours: float = Field(gt=0)


class RecurrenceRisk(BaseModel):
    """A first episode has recurrence risk when the patient is at least
    ``age_at_least`` years old at admission, has a chronic condition of one of
    the named value sets (``codes/data/valuesets.yaml``, Issue #3896), or takes
    a drug of one of ``drug_classes`` (catalog classes, ancestors included: the
    home medications at admission and the medication orders running at the
    onset, Issue #3908)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    age_at_least: int = Field(gt=0)
    conditions: tuple[_Slug, ...] = ()
    drug_classes: tuple[_Slug, ...] = ()

    @model_validator(mode="after")
    def _classes_are_catalog_classes(self) -> RecurrenceRisk:
        from clinosim.codes.drugs import all_drug_ids, drug_classes

        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        unknown = set(self.drug_classes) - known
        if unknown:
            raise ValueError(f"recurrence_risk.drug_classes names classes no catalog drug has: {sorted(unknown)}")
        return self


class TreatmentAction(BaseModel):
    """One executed treatment action (Issue #3864): the regimen is the entries
    of a protocol block (``protocol`` + ``block``), ``regimen`` (country ->
    entries, authored in the reference data, where no protocol has one) or
    ``regimen_by_severity`` (severity -> country -> entries, with the
    ``severity`` rule that picks the level), and ``drug_class`` / ``route``
    choose among them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol: _Slug | None = None
    block: _Slug | None = None
    regimen: dict[_Slug, tuple[dict[str, Any], ...]] | None = None
    regimen_by_severity: dict[_Slug, dict[_Slug, tuple[dict[str, Any], ...]]] | None = None
    severity: SeverityRule | None = None
    recurrence_risk: RecurrenceRisk | None = None
    regimen_at_recurrence_risk: dict[_Slug, dict[_Slug, tuple[dict[str, Any], ...]]] | None = None
    intent: _Slug
    drug_class: _Slug
    route: _Slug | None = None
    discharge_block: _Slug | None = None
    course_days: int | None = Field(default=None, gt=0)
    first_only: bool = False
    lead_in_days: int | None = Field(default=None, gt=0)
    # Issue #4088: oral drug id -> the switch from the lead-in to it.
    oral_switch: dict[_Slug, OralSwitch] = Field(default_factory=dict)
    step_down: StepDown | None = None
    blocked_by: tuple[_Slug, ...] = ()
    # Issue #3960: the ``stop_actions`` entry that stops the drugs the started
    # regimen interacts with (an NSAID beside a therapeutic anticoagulant); it
    # is applied when the regimen is ordered, never when nothing is.
    stops_interacting: _Slug | None = None

    @model_validator(mode="after")
    def _one_regimen_source(self) -> TreatmentAction:
        sources = [
            self.regimen is not None,
            self.regimen_by_severity is not None,
            self.protocol is not None and self.block is not None,
        ]
        if sum(sources) != 1:
            raise ValueError("a treatment action names one of protocol + block, regimen, regimen_by_severity")
        if (self.regimen_by_severity is None) != (self.severity is None):
            raise ValueError("regimen_by_severity and severity go together")
        if self.step_down is not None and (self.course_days is None or self.step_down.total_days <= self.course_days):
            raise ValueError("a step-down follows a course_days course and ends after it")
        if (self.recurrence_risk is None) != (self.regimen_at_recurrence_risk is None):
            raise ValueError("recurrence_risk and regimen_at_recurrence_risk go together")
        if self.regimen_at_recurrence_risk is not None:
            if self.regimen_by_severity is None or not set(self.regimen_at_recurrence_risk) <= set(
                self.regimen_by_severity
            ):
                raise ValueError("regimen_at_recurrence_risk names levels of regimen_by_severity")
        if self.regimen_by_severity is not None and set(self.regimen_by_severity) != {"non_severe", "severe"}:
            raise ValueError("regimen_by_severity has the levels non_severe and severe")
        return self


class StopAction(BaseModel):
    """One executed stop action (Issue #3864): the running drugs of ``classes``
    (not those of ``spared_classes``) are stopped at the onset order time."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    classes: tuple[_Slug, ...] = Field(min_length=1)
    spared_classes: tuple[_Slug, ...] = ()
    intent: _Slug
    planned_prophylaxis: bool = False
    # Issue #3896: the protocol ``drugs`` block that authors a replacement for
    # the stopped drug; no block, no replacement (the marker says so).
    replacement_block: _Slug | None = None
    # Issue #3960: the reason the stop is documented with, as two phrases of
    # ``safety_text`` (``{complication}`` is the complication that started the
    # regimen); empty for a stop whose note is the generic plan change.
    reason: _Slug | None = None
    # Issue #4180: the ``Order.stop_reason`` of the action's markers, a hold
    # (``complication_hold``: the drug may be resumed) or a stop
    # (``complication_stop``).
    stop_reason: _Slug
    # Issue #4337: the ``order_intent`` phrase of the reason a home
    # anticoagulant or antiplatelet the action held is left off the discharge
    # prescription (an intracranial bleed's hold is kept at discharge); ``None``
    # for a hold whose held home anticoagulant is resumed (Issue #3896).
    discharge_hold: _Slug | None = None

    @model_validator(mode="after")
    def _complication_reason(self) -> StopAction:
        if self.stop_reason not in (STOP_REASON_COMPLICATION_HOLD, STOP_REASON_COMPLICATION_STOP):
            raise ValueError(f"stop_reason {self.stop_reason!r} is not a complication stop reason")
        return self


class IntracranialHemorrhageWithhold(BaseModel):
    """Issue #3972: the unexecuted anticoagulation actions that a stay whose principal
    diagnosis is an intracranial hemorrhage records as a withhold (see the YAML)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    principal_icd_prefixes: tuple[_Slug, ...] = Field(min_length=1)
    actions: tuple[_Slug, ...] = Field(min_length=1)
    regimen_action: _Slug
    reason: _Slug


class ComplicationActionRules(BaseModel):
    """Schema of ``reference_data/complication_actions.yaml`` (Issue #3543)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    order_hour: int = Field(ge=0, le=23)
    aliases: dict[_Slug, _Slug]
    antibiotic_actions: dict[_Slug, dict[_Slug, _Slug]] = Field(min_length=1)
    no_regimen: tuple[_Slug, ...]
    not_executed_antibiotic_actions: tuple[_Slug, ...]
    airway_actions: tuple[_Slug, ...] = Field(min_length=1)
    not_executed_airway_actions: tuple[_Slug, ...]
    treatment_actions: dict[_Slug, TreatmentAction]
    stop_actions: dict[_Slug, StopAction] = Field(min_length=1)
    not_executed_treatment_actions: tuple[_Slug, ...]
    dose_reductions: dict[_Slug, DoseReduction] = Field(default_factory=dict)
    intracranial_hemorrhage_withhold: IntracranialHemorrhageWithhold

    @model_validator(mode="after")
    def _interacting_stops_exist(self) -> ComplicationActionRules:
        for name, action in self.treatment_actions.items():
            if action.stops_interacting is not None and action.stops_interacting not in self.stop_actions:
                raise ValueError(f"treatment action {name!r} stops_interacting names no stop action")
        withhold = self.intracranial_hemorrhage_withhold
        if withhold.regimen_action not in self.treatment_actions:
            raise ValueError("intracranial_hemorrhage_withhold.regimen_action names no treatment action")
        for name in withhold.actions:
            if name not in self.not_executed_treatment_actions:
                raise ValueError(f"withheld action {name!r} is executed or unknown")
        return self


@cache
def load_complication_action_rules() -> ComplicationActionRules:
    """The validated complication-action rules."""
    return ComplicationActionRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "complication_actions.yaml")
    )


def canonical_action(action: str) -> str:
    """The canonical spelling of a complication action."""
    return load_complication_action_rules().aliases.get(action, action)


def antibiotic_actions_of(complication: dict[str, Any]) -> list[str]:
    """The canonical executed antibiotic actions a complication declares, in
    order and without repeats."""
    rules = load_complication_action_rules()
    out: dict[str, None] = {}
    for action in complication.get("actions", []) or []:
        if isinstance(action, str) and canonical_action(action) in rules.antibiotic_actions:
            out.setdefault(canonical_action(action))
    return list(out)


def airway_actions_of(complication: dict[str, Any]) -> list[str]:
    """The canonical executed airway actions a complication declares (``intubate``
    for intubation / mechanical ventilation), in order and without repeats."""
    rules = load_complication_action_rules()
    out: dict[str, None] = {}
    for action in complication.get("actions", []) or []:
        if isinstance(action, str) and canonical_action(action) in rules.airway_actions:
            out.setdefault(canonical_action(action))
    return list(out)


def regimen_protocol_id(action: str, complication_name: str) -> str | None:
    """The disease protocol whose first-line antibiotics are the empirical
    regimen of ``complication_name`` for ``action``, ``None`` when none is
    named."""
    return load_complication_action_rules().antibiotic_actions.get(action, {}).get(complication_name)


def first_line_antibiotics(first_line_block: Any, country_key: str) -> list[dict[str, Any]]:
    """The one empirical antibiotic of a ``drugs.first_line`` block for
    ``country_key``: its first entry of catalog class ``antibiotic`` that is
    ordered without a draw (no ``probability``). A block lists alternatives and
    add-on agents (a second first-line drug, an atypical-coverage drug) that
    a complication's empirical order does not repeat; ``[]`` when none."""
    if not isinstance(first_line_block, dict):
        return []
    entries = first_line_block.get(country_key, [])
    if isinstance(entries, dict):
        entries = [entries]
    for e in entries:
        if (
            isinstance(e, dict)
            and e.get("probability") is None
            and "antibiotic" in drug_classes(str(e.get("drug_id") or e.get("drug_name") or ""))
        ):
            return [e]
    return []


def treatment_actions_of(complication: dict[str, Any]) -> list[str]:
    """The canonical executed anticoagulation / PPI actions a complication
    declares (``start_anticoagulation``, ``IV_PPI``), in order and without
    repeats (Issue #3864)."""
    rules = load_complication_action_rules()
    out: dict[str, None] = {}
    for action in complication.get("actions", []) or []:
        if isinstance(action, str) and canonical_action(action) in rules.treatment_actions:
            out.setdefault(canonical_action(action))
    return list(out)


def stop_actions_of(complication: dict[str, Any]) -> list[str]:
    """The canonical executed stop actions a complication declares
    (``hold_anticoagulation``, ``stop_offending_antibiotic``), in order and
    without repeats (Issue #3864)."""
    rules = load_complication_action_rules()
    out: dict[str, None] = {}
    for action in complication.get("actions", []) or []:
        if isinstance(action, str) and canonical_action(action) in rules.stop_actions:
            out.setdefault(canonical_action(action))
    return list(out)


_BELOW = re.compile(r"^eGFR_below_(\d+)$")
_RANGE = re.compile(r"^eGFR_(\d+)_(\d+)$")


def renal_decision(adjustment: dict[str, Any] | None, crcl_ml_per_minute: float | None) -> str | None:
    """What an entry's ``renal_adjustment`` ("eGFR_below_30: avoid",
    "eGFR_15_50: 30mg PO daily") says for a creatinine clearance: ``"avoid"``,
    a replacement dose text, or ``None`` (no change, or no clearance known).
    The Cockcroft-Gault clearance stands for the eGFR the protocols write.
    The most restrictive threshold that applies decides."""
    if not adjustment or crcl_ml_per_minute is None:
        return None
    below = sorted((int(m.group(1)), str(v)) for k, v in adjustment.items() if (m := _BELOW.match(k)))
    for limit, decision in below:
        if crcl_ml_per_minute < limit:
            return decision
    ranges = sorted((int(m.group(1)), int(m.group(2)), str(v)) for k, v in adjustment.items() if (m := _RANGE.match(k)))
    for low, high, decision in ranges:
        if low <= crcl_ml_per_minute <= high:
            return decision
    return None


def _latest_lab_values(results: Iterable[Any], at: datetime | None) -> dict[str, tuple[datetime, float]]:
    """Each lab's latest numeric result (time, value) resulted at or before
    ``at`` (every result when ``at`` is ``None``). Draws nothing."""
    latest: dict[str, tuple[datetime, float]] = {}
    for r in results:
        if (
            r.lab_name
            and isinstance(r.value, (int, float))
            and r.result_datetime is not None
            and (at is None or r.result_datetime <= at)
        ):
            if r.lab_name not in latest or r.result_datetime >= latest[r.lab_name][0]:
                latest[r.lab_name] = (r.result_datetime, float(r.value))
    return latest


def treatment_severity(action: str, results: Iterable[Any], at: datetime) -> str | None:
    """The severity level (``severe`` / ``non_severe``) of an action that has a
    severity rule, from the stay's results at ``at`` (Issue #3896): severe when
    any criterion's lab, its latest result at or before ``at``, meets the
    limit; a lab with no result by then does not count. ``None`` for an action
    without a rule. Draws nothing."""
    spec = load_complication_action_rules().treatment_actions[action]
    if spec.severity is None:
        return None
    latest = _latest_lab_values(results, at)
    for c in spec.severity.criteria:
        if c.lab in latest:
            value = latest[c.lab][1]
            if (c.at_least is not None and value >= c.at_least) or (c.above is not None and value > c.above):
                return "severe"
    return "non_severe"


def has_recurrence_risk(
    action: str, patient: Any, admission_datetime: datetime, active_drugs: Iterable[str] = ()
) -> bool:
    """Whether the patient is a first episode with recurrence risk under an
    action's ``recurrence_risk`` rule (Issue #3896): the age at admission in
    completed years (Issue #4557; from the birth date when known, else the age
    field) at or above the limit, or a chronic condition of a named value set,
    or a drug of a named class among the home medications at admission and ``active_drugs`` (the medication orders
    running at the onset; Issue #3908). The guideline's other factors (a
    previous CDI, the strain) and the severity (which already selects the
    severe regimen) are not used. ``False`` for an action without a rule."""
    from clinosim.age_bands import age_in_years
    from clinosim.codes.valuesets import has_condition

    rule = load_complication_action_rules().treatment_actions[action].recurrence_risk
    if rule is None:
        return False
    age = age_in_years(getattr(patient, "date_of_birth", None), admission_datetime)
    if age is None:
        age = int(getattr(patient, "age", 0) or 0)
    if age >= rule.age_at_least or any(has_condition(patient, group) for group in rule.conditions):
        return True
    if not rule.drug_classes:
        return False
    names = active_medications(patient, active_drugs)
    return any(set(drug_classes(name)) & set(rule.drug_classes) for name in names)


def treatment_candidates(
    action: str, country_key: str, severity: str | None = None, recurrence_risk: bool = False
) -> list[dict[str, Any]]:
    """The protocol entries a treatment action chooses from, in order (Issue
    #3864): the entries of the named block for the country whose drug is of the
    action's class (and route) and that are given without a draw (no
    ``probability``); ``first_only`` keeps the first alone. An action with
    ``regimen_by_severity`` takes the entries of ``severity`` (``non_severe``
    when not given, Issue #3896); with ``recurrence_risk`` the entries of
    ``regimen_at_recurrence_risk`` replace them where that table has the level
    and country."""
    from clinosim.modules.disease.protocol import load_disease_protocol

    spec = load_complication_action_rules().treatment_actions[action]
    if spec.regimen_by_severity is not None:
        level = severity or "non_severe"
        entries: Any = list(spec.regimen_by_severity[level].get(country_key, ()))
        if recurrence_risk and spec.regimen_at_recurrence_risk is not None:
            entries = list(spec.regimen_at_recurrence_risk.get(level, {}).get(country_key, entries))
    elif spec.regimen is not None:
        entries = list(spec.regimen.get(country_key, ()))
    else:
        assert spec.protocol is not None and spec.block is not None
        entries = (load_disease_protocol(spec.protocol).drugs.get(spec.block) or {}).get(country_key, [])
        if isinstance(entries, dict):
            entries = [entries]
    out = [
        e
        for e in entries
        if isinstance(e, dict)
        and e.get("probability") is None
        and spec.drug_class in drug_classes(str(e.get("drug_id") or e.get("drug_name") or ""))
        and (spec.route is None or str(e.get("route", "")).upper() == spec.route)
    ]
    return out[:1] if spec.first_only else out


def dose_reduction_rule(drug_id: str) -> DoseReduction | None:
    """The reduced-dose rule of a catalog drug (``dose_reductions``), ``None``
    when it has none (Issue #3896)."""
    return load_complication_action_rules().dose_reductions.get(drug_id)


def _age_years_at_admission(patient: Any, admission_datetime: datetime | None) -> int | None:
    """The patient's age in completed years at admission (the birth date when
    known, else the age field); ``None`` without a patient."""
    if patient is None:
        return None
    from clinosim.modules.observation.pediatric_ranges import age_in_completed_months

    months = age_in_completed_months(getattr(patient, "date_of_birth", None), admission_datetime)
    if months is not None:
        return months // 12
    age = getattr(patient, "age", None)
    return int(age) if age is not None else None


def reduced_dose(
    drug_id: str,
    weight_kg: float | None,
    active_drugs: Iterable[str],
    *,
    protocol: str | None = None,
    patient: Any = None,
    admission_datetime: datetime | None = None,
    results: Iterable[Any] = (),
    at: datetime | None = None,
    conditions: Iterable[str] = (),
    home_creatinine: float | None = None,
) -> str | None:
    """The reduced dose text of ``drug_id`` under ``dose_reductions`` (Issue
    #3896): the body weight at or below the limit, or an interacting drug among
    ``active_drugs`` (names or ids), or (Issue #4251) the rule's counted
    criteria met by the patient's age at admission, ``weight_kg`` and the
    latest serum creatinine of ``results`` resulted by ``at`` (the latest of
    them when ``at`` is ``None``; Issue #4303: ``home_creatinine``, the
    patient's usual value, when none is resulted). A rule limited to
    ``protocols`` applies only to an entry of the named ``protocol`` or (Issue
    #4303, a continued home medication) to a patient whose chronic condition
    codes ``conditions`` include a category of the rule's
    ``chronic_conditions``. ``None`` when the drug has no rule or none applies.
    Draws nothing."""
    from clinosim.codes.drugs import drug_key

    rule = dose_reduction_rule(drug_id)
    if rule is None:
        return None
    if (rule.protocols or rule.chronic_conditions) and not (
        protocol in rule.protocols or {str(c).split(".")[0] for c in conditions} & set(rule.chronic_conditions)
    ):
        return None
    if weight_kg is not None and rule.weight_kg_at_most is not None and weight_kg <= rule.weight_kg_at_most:
        return rule.dose
    if rule.at_least_of is not None:
        from clinosim.modules.renal.aki_response import load_aki_response_rules

        creatinine = _latest_lab_values(results, at).get(load_aki_response_rules().creatinine_lab)
        met = rule.at_least_of.met(
            _age_years_at_admission(patient, admission_datetime),
            weight_kg,
            creatinine[1] if creatinine else home_creatinine,
        )
        count("dose_reduction.at_least_of.met", when=met >= rule.at_least_of.at_least)
        if met >= rule.at_least_of.at_least:
            return rule.dose
    active = {drug_key(name) for name in active_drugs if name}
    return rule.dose if active & {drug_key(d) for d in rule.interacting_drugs} else None


def with_reduced_dose(
    entry: dict[str, Any],
    weight_kg: Callable[[], float | None],
    active_drugs: Iterable[str],
    *,
    protocol: str | None = None,
    patient: Any = None,
    admission_datetime: datetime | None = None,
    results: Iterable[Any] = (),
    at: datetime | None = None,
) -> dict[str, Any]:
    """``entry`` (a protocol drug entry) with the reduced dose of
    ``dose_reductions`` when one applies (:func:`reduced_dose`, the keyword
    arguments passed on; Issue #4252, the in-stay order of a stroke's
    antithrombotic plan), else ``entry`` itself. The reduced entry carries no
    ``dose_text``: the authored text describes the base dose, and the reduced
    dose is rendered from the dose string. ``weight_kg`` is called only for a
    drug with a rule. Draws nothing."""
    drug_id = str(entry.get("drug_id") or "")
    if dose_reduction_rule(drug_id) is None:
        return entry
    reduced = reduced_dose(
        drug_id,
        weight_kg(),
        active_drugs,
        protocol=protocol,
        patient=patient,
        admission_datetime=admission_datetime,
        results=results,
        at=at,
    )
    if reduced is None:
        return entry
    return {**{key: value for key, value in entry.items() if key != "dose_text"}, "dose": reduced}


def reduced_home_dose(
    med: Any,
    weight_kg: Callable[[], float | None],
    active_drugs: Iterable[str],
    *,
    protocol: str | None,
    patient: Any,
    admission_datetime: datetime | None,
    home_creatinine: Callable[[], float | None],
    results: Iterable[Any] = (),
    at: datetime | None = None,
) -> str | None:
    """The dose of ``dose_reductions`` a continued home medication ``med`` (a
    ``HomeMedication``) is ordered or prescribed at (Issue #4303), else
    ``None``: :func:`reduced_dose` with the stay's ``protocol`` and the
    patient's chronic condition codes as the indication, the creatinine of
    ``results`` resulted by ``at`` and else the patient's usual creatinine
    (``home_creatinine``). A rule's dose that is not below the home dose (the
    same unit) is not applied: the rule never raises a home dose, and a home
    dose already at the rule's dose stays as recorded. ``weight_kg`` and
    ``home_creatinine`` are called only for a drug with a rule. Draws
    nothing."""
    from clinosim.codes.drugs import drug_key
    from clinosim.modules.order.engine import parse_dose_string

    drug_id = str(getattr(med, "drug_id", "") or "") or drug_key(str(getattr(med, "drug_name", "") or ""))
    if dose_reduction_rule(drug_id) is None:
        return None
    reduced = reduced_dose(
        drug_id,
        weight_kg(),
        active_drugs,
        protocol=protocol,
        patient=patient,
        admission_datetime=admission_datetime,
        results=results,
        at=at,
        conditions=[c.code for c in getattr(patient, "chronic_conditions", None) or []],
        home_creatinine=home_creatinine(),
    )
    if reduced is None:
        return None
    to, home = parse_dose_string(reduced), parse_dose_string(str(getattr(med, "dose", "") or ""))
    if (
        home.get("dose_quantity") is not None
        and home.get("dose_unit") == to.get("dose_unit")
        and float(home["dose_quantity"]) <= float(to.get("dose_quantity") or 0)
    ):
        return None
    return reduced


def step_down_candidates(action: str, country_key: str) -> list[dict[str, Any]]:
    """The oral step-down entry of a treatment action with a ``step_down``
    (Issue #3896): the first entry of the action's block for the country whose
    drug is of the action's class, of the step-down route and given without a
    draw; ``[]`` when the action has no step-down or the block has no such
    entry."""
    from clinosim.modules.disease.protocol import load_disease_protocol

    spec = load_complication_action_rules().treatment_actions[action]
    if spec.step_down is None or spec.protocol is None or spec.block is None:
        return []
    entries = candidates_in(load_disease_protocol(spec.protocol).drugs.get(spec.block), country_key)
    return [
        e
        for e in entries
        if e.get("probability") is None
        and spec.drug_class in drug_classes(str(e.get("drug_id") or e.get("drug_name") or ""))
        and str(e.get("route", "")).upper() == spec.step_down.route.upper()
    ][:1]


def is_therapeutic_anticoagulant_order(order: Order) -> bool:
    """Whether a medication order gives a therapeutic anticoagulant: an oral
    anticoagulant, or a heparin as a continuous infusion (prophylactic SC
    heparin and enoxaparin are not; the rule of ``prophylaxis_rules.yaml``)."""
    from clinosim.modules.order.absolute_dose import is_continuous_infusion

    classes = drug_classes(order.drug_id or order.display_name or "")
    if "anticoagulant.vka" in classes or "anticoagulant.doac" in classes:
        return True
    return "anticoagulant.heparin" in classes and is_continuous_infusion(
        order.frequency or "", order.display_name or ""
    )


def oral_switch_start(
    parenteral: Iterable[Order], course_end: datetime, *, after_stop_hours: float | None = None
) -> datetime:
    """When the oral drug that follows a parenteral course is first given (the
    switch of a complication treatment, Issues #4088 and #4104). The
    parenteral course stops at ``course_end`` (:func:`stop_parenteral_course_at`).

    ``after_stop_hours``: the interval the oral drug's label states after the
    parenteral drug stops (``oral_switch``, edoxaban after an unfractionated
    heparin infusion). Without one, the oral drug is due when the course ends:
    a continuous infusion stops then, so the oral drug starts at that time.
    The next dose of an intermittent course is due one dosing interval after
    its last dose, which this rule does not derive; such a course raises.
    Draws nothing."""
    if after_stop_hours is not None:
        return course_end + timedelta(hours=after_stop_hours)
    from clinosim.modules.order.absolute_dose import is_continuous_infusion

    course = [o for o in parenteral if not o.single_dose]
    if not course or not all(is_continuous_infusion(o.frequency or "", o.display_name or "") for o in course):
        raise ValueError(f"no oral switch rule for an intermittent parenteral course: {[o.order_id for o in course]}")
    return course_end


def stop_parenteral_course_at(parenteral: Iterable[Order], course_end: datetime) -> None:
    """The parenteral course before an oral switch runs until its stated end
    (Issues #4088 and #4104): every order of it but a one-time dose carries
    ``administration_end``, so the MAR gives its slots until that time on its last
    day too and the order ends then (``close_orders_at_discharge``). Draws
    nothing."""
    for order in parenteral:
        if not order.single_dose:
            order.administration_end = course_end


def complication_discharge_specs(
    orders: Iterable[Order],
    country_key: str,
    *,
    discharge_datetime: datetime | None = None,
    weight_kg: float | None = None,
    active_drugs: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """The discharge prescription entries for the treatment a complication
    started and that still runs at discharge (Issue #3864): the anticoagulant
    (:func:`_anticoagulant_discharge_specs`) and the rest of an oral antibiotic
    (C. difficile) or PPI (step-down, Issue #3896) course, which ends
    ``duration_days`` after it starts (``discharge_datetime`` is needed for it); a held (stopped) order is not
    continued: an order whose course a stop marker ended (``_running_order_ids``), read before the post-stay
    status flip (Issue #4294)."""
    orders = list(orders)
    out = _anticoagulant_discharge_specs(orders, country_key, weight_kg, active_drugs)
    if discharge_datetime is not None:
        running = _running_order_ids(orders)
        for o in orders:
            if (
                o.order_type == OrderType.MEDICATION
                and COMPLICATION_TREATMENT_ORDER_ID_MARKER in o.order_id
                and o.order_id in running
                and o.duration_days
                and o.route.upper() == "PO"
                and {"antibiotic", "ppi"} & set(drug_classes(o.drug_id or o.display_name or ""))
            ):
                started = max(o.ordered_datetime, o.administration_start or o.ordered_datetime)
                remaining = math.ceil(
                    (started + timedelta(days=o.duration_days) - discharge_datetime).total_seconds() / 86400
                )
                if remaining > 0:
                    out.append(
                        {
                            "drug_id": o.drug_id,
                            "dose": f"{o.dose_quantity:g}{o.dose_unit} {o.route} {o.frequency}".strip(),
                            "route": o.route,
                            "duration_days": remaining,
                            "from_complication": True,
                        }
                    )
    return out


def held_home_anticoagulants(orders: Iterable[Order], patient: Any) -> list[str]:
    """The home anticoagulants a complication held (Issue #3896): the drugs of
    the ``hold_anticoagulation`` stop markers that the patient takes at home
    (the stay's own prophylaxis is not a home medication). Each needs an
    explicit discharge decision (``ComplicationDischargeEffects.held_anticoagulants``).
    In marker order, without repeats; draws nothing."""
    from clinosim.codes.drugs import drug_key

    home = {
        drug_key(m.drug_name)
        for m in [*(patient.baseline_chronic_medications or []), *(patient.current_medications or [])]
        if m.drug_name
    }
    out: dict[str, str] = {}
    for o in orders:
        name = stopped_drug(o)
        if (
            o.order_type == OrderType.MEDICATION
            and is_complication_hold(o)
            and is_stop_marker(o)
            and "anticoagulant" in drug_classes(name)
            and drug_key(name) in home
        ):
            count("stop_marker.held_home_anticoagulants.held")
            out.setdefault(drug_key(name), name)
    return list(out.values())


def _running_order_ids(orders: list[Order]) -> frozenset[str]:
    """The ids of the orders whose medication course no stop marker ended
    (``medication_courses_in_time_order``, the courses the post-stay stop flip
    ends): the orders still giving their drug at discharge, before that flip
    sets the status of a stopped order (Issue #4294)."""
    from clinosim.modules.order.medication_course import medication_courses_in_time_order

    return frozenset(
        order_id
        for course in medication_courses_in_time_order(orders)
        if course.stop_datetime is None
        for order_id in course.order_ids
    )


def held_antithrombotics(orders: Iterable[Order]) -> list[str]:
    """The anticoagulants and antiplatelets a bleed complication held in the
    stay and that no order gives again by its end (Issue #4294): the drug of each
    stop marker that holds for a bleed (:func:`is_hold_marker`: the typed reason
    ``complication_hold``, Issue #4180, or an archetype's stop that names such a
    stop action, Issue #4429) and that names the order it stopped, an oral
    order (a discharge prescription is oral only: an in-hospital heparin or enoxaparin infusion or
    injection is not a drug to restart at home) or a complication's treatment
    (its anticoagulation would have continued at discharge, Issue #3864), of the
    classes of the
    ``hold_antithrombotics`` stop action, whose course no later order of the stay
    restarted. The planned VTE prophylaxis a bleed holds before it is ordered
    names no order and is not read. In marker order, without repeats; draws
    nothing."""
    from clinosim.codes.drugs import drug_key

    orders = list(orders)
    classes = set(load_complication_action_rules().stop_actions["hold_antithrombotics"].classes)
    running_ids = _running_order_ids(orders)
    running = {drug_key(o.drug_id or o.display_name or "") for o in orders if o.order_id in running_ids}
    readable = {
        o.order_id
        for o in orders
        if (o.route or "").upper() == "PO" or COMPLICATION_TREATMENT_ORDER_ID_MARKER in o.order_id
    }
    out: dict[str, str] = {}
    for o in orders:
        name = stopped_drug(o)
        if (
            o.order_type == OrderType.MEDICATION
            and o.status == OrderStatus.PLACED
            and is_hold_marker(o)
            and o.stops_order_id in readable
            and classes & set(drug_classes(o.drug_id or name))
            and drug_key(o.drug_id or name) not in running
        ):
            count("stop_marker.held_antithrombotics.held")
            out.setdefault(drug_key(o.drug_id or name), name)
    return list(out.values())


def stop_action_of_marker(order: Order) -> str | None:
    """The stop action (a key of ``stop_actions``) whose stop marker ``order``
    is (Issue #4337: the markers of the bleed holds share their stop reason):
    ``Order.stop_action``, which ``complication_stop_orders`` writes on each
    marker; ``None`` for an order that is not the marker of a stop action.
    Draws nothing."""
    if not is_stop_marker(order) or order.stop_action not in load_complication_action_rules().stop_actions:
        return None
    return order.stop_action


def is_hold_marker(order: Order) -> bool:
    """Whether ``order`` is a stop marker that holds its drug for a bleed: its typed
    reason is ``complication_hold`` (Issue #4180), or it names a stop action whose
    markers hold (Issue #4429: an archetype's stop that is a complication's
    ``hold_antithrombotics``, the sudden decline of a cerebral infarction, keeps its
    ``archetype_switch`` reason and carries the action). Draws nothing."""
    if not is_stop_marker(order):
        return False
    if order.stop_reason == STOP_REASON_COMPLICATION_HOLD:
        return True
    action = stop_action_of_marker(order)
    return action is not None and load_complication_action_rules().stop_actions[action].stop_reason == (
        STOP_REASON_COMPLICATION_HOLD
    )


def complication_held_classes(marker: Order) -> tuple[frozenset[str], frozenset[str]]:
    """``(held classes, spared classes)`` of a complication's stop marker (Issue #4385):
    the classes of the drug the marker stops that its stop action lists, and that
    action's ``spared_classes``. The action is the marker's ``Order.stop_action``; a
    marker without one (the CIF reader's view) takes the stop action of its
    ``stop_reason`` (``complication_hold`` / ``complication_stop``) that lists a class
    of the drug. Both empty for any other order. Draws nothing."""
    if not is_stop_marker(marker) or marker.stop_reason not in (
        STOP_REASON_COMPLICATION_HOLD,
        STOP_REASON_COMPLICATION_STOP,
    ):
        return frozenset(), frozenset()
    stops = load_complication_action_rules().stop_actions
    classes = set(drug_classes(marker.drug_id or stopped_drug(marker)))
    named = stop_action_of_marker(marker)
    candidates = [stops[named]] if named is not None else list(stops.values())
    for spec in candidates:
        if spec.stop_reason == marker.stop_reason and set(spec.classes) & classes:
            return frozenset(set(spec.classes) & classes), frozenset(spec.spared_classes)
    return frozenset(), frozenset()


def has_complication_hold_on(orders: Iterable[Order], order: Order, bleed_hold: StayBleedHold | None = None) -> bool:
    """Whether a complication's hold or stop rules the medication ``order`` out
    (Issue #4385): a complication stop marker among ``orders`` dated before it holds
    its drug class, or (Issue #4457) the stay's intracranial-bleed hold ``bleed_hold``
    rules its class out at its time (:func:`classes_held_for_stay`; the hold of a
    course archetype's stop, the sudden decline of a cerebral infarction, included,
    also when no order was there to hold).

    A complication's hold or stop (``complication_hold`` / ``complication_stop``, e.g.
    a bleed's ``hold_anticoagulation``, a C. difficile colitis's
    ``stop_offending_antibiotic``) holds each class of
    :func:`complication_held_classes` for the rest of the stay: an order of a drug of
    such a class that is not of the action's spared classes, dated after the marker,
    would start the held drug again. No in-stay restart rule names such a drug; a
    complication's own treatment (its treatment action, with its ``blocked_by``) is
    ordered by the complication handlers, not through this check. Draws nothing."""
    if order.order_type != OrderType.MEDICATION or is_stop_marker(order):
        return False
    classes = set(drug_classes(order.drug_id or order.display_name or ""))
    if not classes:
        return False
    for marker in orders:
        if marker.ordered_datetime >= order.ordered_datetime or marker.status != OrderStatus.PLACED:
            continue
        held, spared = complication_held_classes(marker)
        if classes & held and not classes & spared:
            return True
    return bool(classes & classes_held_for_stay(bleed_hold, order.ordered_datetime))


def discharge_held_antithrombotics(orders: Iterable[Order]) -> list[tuple[str, str]]:
    """``(drug, reason phrase)`` of each antithrombotic of ``held_antithrombotics``
    whose hold is kept at discharge (Issue #4337): a hold marker
    (:func:`is_hold_marker`, an archetype's stop included, Issue #4429) of a
    stop action that declares a ``discharge_hold`` (the intracranial bleed's
    ``hold_antithrombotics``) held it; the phrase is that
    ``discharge_hold``. The discharge prescription leaves such a home medication
    off instead of resuming it. In the order of ``held_antithrombotics``; draws
    nothing."""
    from clinosim.codes.drugs import drug_key

    orders = list(orders)
    stops = load_complication_action_rules().stop_actions
    reasons: dict[str, str] = {}
    for o in orders:
        if o.order_type != OrderType.MEDICATION or not is_hold_marker(o):
            continue
        action = stop_action_of_marker(o)
        reason = stops[action].discharge_hold if action is not None else None
        if reason:
            reasons.setdefault(drug_key(o.drug_id or stopped_drug(o)), reason)
    out = [(name, reasons[drug_key(name)]) for name in held_antithrombotics(orders) if drug_key(name) in reasons]
    count("stop_marker.discharge_held_antithrombotics.held", len(out))
    return out


def record_stay_bleed_hold(current: StayBleedHold | None, stop_action: str, at: datetime) -> StayBleedHold | None:
    """The stay's bleed hold once the stop action ``stop_action`` took effect at ``at`` (Issue
    #4457): ``current`` when the stay already recorded one (the first hold is the stay's), else
    the hold of an action that keeps its hold at discharge (``discharge_hold``: the intracranial
    bleed's ``hold_antithrombotics``, a complication's or a course archetype's stop), which
    therefore holds its ``classes`` for the rest of the stay too, else ``None``. It is recorded
    whether or not a running order was there to hold. The complication handlers
    (``ComplicationActionContext.record_bleed_hold``) and the archetype stop of the day loop are
    its writers. Draws nothing."""
    if current is not None:
        return current
    spec = load_complication_action_rules().stop_actions.get(stop_action)
    if spec is None or not spec.discharge_hold:
        return None
    count("complication.stay_bleed_hold.recorded")
    return StayBleedHold(
        stop_action=stop_action, hold_datetime=at, classes=frozenset(spec.classes), discharge_reason=spec.discharge_hold
    )


def classes_held_for_stay(hold: StayBleedHold | None, at: datetime | None = None) -> frozenset[str]:
    """The drug classes the stay's bleed hold rules out at ``at`` (Issue #4457; ``None``: at
    discharge): the hold's classes once it took effect, else none. The one reader of the hold: a
    complication's treatment of such a class is blocked and recorded as withheld
    (``complication_handlers.treatment``), the stroke plan starts none of its agents in the stay or
    at discharge, and the discharge leaves a home medication of such a class off with the hold's
    reason. No anticoagulant or antiplatelet is given for the rest of the stay and the decision is
    left to the follow-up: a modelling choice (the source read for the hold, the 2022 AHA/ASA
    intracerebral hemorrhage guideline, is limited to spontaneous hemorrhage; see
    ``complication_actions.yaml`` ``hold_antithrombotics``). Draws nothing."""
    held = hold.classes if hold is not None and (at is None or hold.hold_datetime <= at) else frozenset()
    count("complication.stay_bleed_hold.rules_out", when=bool(held))
    return held


def complication_stopped_antibiotic_classes(orders: Iterable[Order]) -> tuple[frozenset[str], frozenset[str]]:
    """``(excluded classes, spared classes)`` of the discharge prescription of
    a stay in which a complication stopped the inciting antibiotic (a
    ``stop_offending_antibiotic`` marker, Issue #3864): the patient does not go
    home on another systemic antibiotic (the classes the action stops, less
    those it spares); the C. difficile course itself is a discharge spec of its
    own. Empty when no antibiotic was stopped."""
    for o in orders:
        if (
            o.order_type == OrderType.MEDICATION
            and is_complication_hold(o)
            and is_stop_marker(o)
            and "antibiotic" in drug_classes(stopped_drug(o))
        ):
            spec = load_complication_action_rules().stop_actions["stop_offending_antibiotic"]
            count("stop_marker.complication_stopped_antibiotic_classes.found")
            return frozenset(spec.classes), frozenset(spec.spared_classes)
    return frozenset(), frozenset()


def _anticoagulant_discharge_specs(
    orders: list[Order], country_key: str, weight_kg: float | None = None, active_drugs: Iterable[str] = ()
) -> list[dict[str, Any]]:
    """The discharge prescription entries for the anticoagulant a complication
    started and that still runs at discharge (Issue #3864): the protocol's
    ``discharge_block`` entry of the same drug class, in the order's own
    regimen text when it is the drug the stay started on (rivaroxaban "15mg
    BID x21 days, then 20mg daily": the course is not complete at discharge),
    the entry's own dose otherwise (heparin in hospital, edoxaban at home).
    The entry's ``renal_adjustment`` is applied with the clearance the order was
    decided on. A held (stopped) order is not continued: one whose course a stop
    marker ended (a bleed's hold, Issue #4294). Draws nothing."""
    from clinosim.modules.disease.protocol import load_disease_protocol

    spec = load_complication_action_rules().treatment_actions["start_anticoagulation"]
    running = _running_order_ids(orders)
    started = [
        o
        for o in orders
        if o.order_type == OrderType.MEDICATION
        and COMPLICATION_TREATMENT_ORDER_ID_MARKER in o.order_id
        and o.order_id in running
        and "anticoagulant" in drug_classes(o.drug_id or o.display_name or "")
    ]
    if not started or spec.discharge_block is None or spec.protocol is None or spec.block is None:
        return []
    protocol = load_disease_protocol(spec.protocol)
    stay_drugs = {o.drug_id for o in started}
    crcl = next((o.renal_crcl_ml_per_minute for o in started if o.renal_crcl_ml_per_minute is not None), None)
    first_line = {e.get("drug_id"): e for e in candidates_in(protocol.drugs.get(spec.block), country_key)}
    for entry in candidates_in(protocol.drugs.get(spec.discharge_block), country_key):
        if spec.drug_class not in drug_classes(str(entry.get("drug_id") or "")):
            continue
        decision = renal_decision(entry.get("renal_adjustment"), crcl)
        if decision == "avoid":
            continue
        out = dict(entry)
        started_dose = str(first_line.get(entry.get("drug_id"), {}).get("dose", ""))
        if entry.get("drug_id") in stay_drugs and re.search(r"\bthen\b", started_dose, re.IGNORECASE):
            out["dose"] = started_dose
            # Issue #4899: the phases count from the day the stay started the drug.
            out["regimen_start"] = min(o.ordered_datetime for o in started).date().isoformat()
        elif decision:
            out["dose"] = decision
        elif reduction := reduced_dose(str(entry.get("drug_id")), weight_kg, active_drugs):
            out["dose"] = reduction  # Issue #3896: the weight / interaction dose of the label
        return [out]
    return []


def candidates_in(block: Any, country_key: str) -> list[dict[str, Any]]:
    """The dict entries of a protocol drug block for ``country_key``."""
    entries = block.get(country_key, []) if isinstance(block, dict) else []
    if isinstance(entries, dict):
        entries = [entries]
    return [e for e in entries if isinstance(e, dict)]


def declares_withheld_anticoagulation(complication: dict[str, Any]) -> bool:
    """Issue #3972: whether the complication declares an anticoagulation action that
    is not executed and that a principal intracranial hemorrhage withholds. Pure."""
    rule = load_complication_action_rules().intracranial_hemorrhage_withhold
    return any(isinstance(a, str) and canonical_action(a) in rule.actions for a in complication.get("actions") or [])


def is_intracranial_hemorrhage(principal_icd: str) -> bool:
    """Issue #3972: whether the stay's principal diagnosis code is an intracranial
    hemorrhage (``intracranial_hemorrhage_withhold.principal_icd_prefixes``)."""
    return principal_icd.startswith(
        load_complication_action_rules().intracranial_hemorrhage_withhold.principal_icd_prefixes
    )


def complication_note_entry(
    *,
    event_type: str,
    rule_id: str,
    matched_classes: tuple[str, str],
    encounter_id: str,
    drug: str,
    drug_ja: str,
    reason_key: str,
    complication: dict[str, str],
    stopped_on_day: int | None,
    timestamp: datetime,
    matched_active_drug: str | None = None,
) -> Any:
    """The safety-skip entry that states a complication decision in the notes
    (Issue #3960): an NSAID stopped because a therapeutic anticoagulant started
    (``event_type="switch"``, "X was discontinued on day N (reason)"), or the
    anticoagulant withheld for an active bleed (``event_type="hold"``). The
    reason is the ``safety_text`` phrase ``reason_key`` in both languages;
    ``complication`` maps ``en`` / ``ja`` to the complication's name."""
    from clinosim.locale.i18n import t
    from clinosim.types.drug_safety import SafetySkipEntry, SafetyVerdict

    reason_en = t(f"safety_text.{reason_key}", "en", complication=complication["en"])
    reason_ja = t(f"safety_text.{reason_key}", "ja", complication=complication["ja"])
    verdict = SafetyVerdict(
        severity="contraindicated",
        rule_id=rule_id,
        matched_classes=matched_classes,
        matched_active_drug=matched_active_drug,
        rationale_en=reason_en,
        rationale_ja=reason_ja,
        substitution_hint=None,
    )
    return SafetySkipEntry(
        encounter_id=encounter_id,
        candidate_drug=drug,
        candidate_drug_ja=drug_ja,
        active_conflict=reason_en,
        active_conflict_ja=reason_ja,
        verdict=verdict,
        substituted_with=None,
        substituted_with_ja=None,
        context_hint=reason_en,
        timestamp=timestamp.isoformat(),
        event_type=event_type,  # type: ignore[arg-type]
        stopped_on_day=stopped_on_day,
    )
