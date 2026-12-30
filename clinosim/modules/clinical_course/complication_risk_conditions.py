"""Defines the condition names a disease protocol may use for the risk factors of a complication (age
thresholds, severity, sex, immobility days, lab comparisons and so on) and how each name is
resolved. It decides which patients are at higher risk of a complication in the generated data.

Every name is an entry of the named-predicate registry (``predicates.py``)
that :func:`build_risk_factor_registry` builds and ``engine.RISK_FACTOR_PREDICATES``
holds. A name resolves to the first step that knows it,
in this order:

1. ``age <op> <number>`` (``age >= 75``); ``severity_severe`` and
   :data:`SEVERITY_ALIASES`; ``female``; ``immobility`` and
   ``immobility_days > <n>`` (``<n>`` a whole number, the name matched
   in full, Issue #4490);
2. ``<variable> <op> <number>`` (:data:`RISK_FACTOR_COMPARISON_VARS`,
   :data:`RISK_FACTOR_COMPARISON_OPS`) for ``delirium_susceptibility`` /
   ``dvt_susceptibility`` of the patient's profile, then for any canonical
   physiology state variable;
3. :data:`STATE_ALIASES`, :data:`CONTEXT_RESOLVED`, the stay durations
   ``<duration> <op> <number>`` (:data:`STAY_DURATION_STARTS`: ``icu_days > 7``),
   :data:`PATIENT_CONDITIONS`, ``malnutrition``;
4. the patient-level vocabulary shared with the severity and archetype
   modifiers (``modifier_conditions.PERSON_CONDITIONS``: ``obesity``,
   ``smoking_current``, ``multiple_comorbidities``, ...);
5. the names of ``reference_data/stay_risk_factors.yaml`` (:mod:`stay_risk_conditions`): the stay's laboratory
   results and medications decide them (kinds ``stay_lab`` and ``stay_medication``, Issue #4555), and the
   comparison ``<reading> <op> <number>`` on a lab reading of that file (``bun > 80``, Issue #5359);
6. the history names of ``reference_data/archetype_history_conditions.yaml`` and the comparison on the number of
   earlier stays (:mod:`modifier_conditions`, Issue #4676): the problem list and the person's earlier stays, read
   the way the severity and archetype modifiers read them;
7. :data:`CONTEXT_CONDITIONS`, registered as ``planned``: names that need stay
   or scenario context the complication evaluator does not have yet (drug
   exposure, devices, procedures, imaging findings, disease sub-types). They
   evaluate False and are listed by ``engine.planned_risk_factor_report``. So is a
   comparison on a variable of :data:`PLANNED_COMPARISON_VARS` (``ejection_fraction < 30``).

Any other name is unknown: the disease-protocol loader rejects it naming the
file and the key path, so a typo can no longer silently disable a risk factor.

See Issue #2093, #4488.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, NamedTuple

from clinosim.codes.drugs import drug_classes, medication_matches
from clinosim.codes.valuesets import has_condition, patient_condition_names
from clinosim.modules.clinical_course.modifier_conditions import (
    ARCHETYPE_HISTORY_NAMES,
    HISTORY,
    PERSON_CONDITIONS,
    STAY_COUNT,
    evaluate_person_condition,
    load_condition_thresholds,
    person_age_comparison,
    person_count_comparison,
    person_history_condition,
)
from clinosim.modules.clinical_course.predicates import (
    PLANNED,
    Comparison,
    PredicateRegistry,
    compare,
    parse_comparison,
)
from clinosim.modules.clinical_course.stay_risk_conditions import (
    STAY_LAB,
    STAY_MEDICATION,
    MedicationCondition,
    lab_holds,
    load_stay_risk_factors,
    stay_lab_comparison,
)

PATIENT_CONDITIONS: frozenset[str] = patient_condition_names()
"""Condition names resolved from the patient's chronic problem list: the
internal value sets in ``codes/data/valuesets.yaml``, the same table the
severity modifiers use (Issue #2285)."""

_THRESHOLDS = load_condition_thresholds()

IMMOBILITY_DEFAULT_DAYS: int = _THRESHOLDS.immobility_default_days
"""Bare ``immobility``: bed-bound beyond this many hospital days (``condition_thresholds.yaml``)."""

MAX_MALNUTRITION_BMI: float = _THRESHOLDS.malnutrition_bmi_below
"""``malnutrition`` / ``malnutrition``: BMI below this (``condition_thresholds.yaml``)."""

STATE_ALIASES: dict[str, tuple[str, str, float]] = {
    name: (alias.variable, alias.operator, alias.value) for name, alias in _THRESHOLDS.state_aliases.items()
}
"""Named conditions resolved from the day's physiological state (``condition_thresholds.yaml``)."""

SEVERITY_ALIASES: frozenset[str] = frozenset(_THRESHOLDS.severity_aliases)
"""Named conditions equivalent to ``severity_severe`` for the owning disease."""

CONTEXT_CONDITIONS: frozenset[str] = frozenset(
    {
        # drug exposure / treatment
        "tpa_received",
        "aggressive_insulin_without_k_monitoring",
        "contrast_volume_high",
        "delayed_antibiotic",
        "excessive_iv_fluid",
        "excessive_diuresis",
        "high_vasopressor_dose",
        "massive_fluid_resuscitation",
        "multiple_transfusions",
        "nephrotoxic_drugs",
        "no_reperfusion",
        "not_switched_to_d5_timely",
        "subtherapeutic_anticoagulation",
        # devices / procedures / setting
        "cbd_exploration",
        "conversion_to_open",
        "ercp_performed",
        "ng_tube_high_output",
        "open_surgery",
        "procedure_recent",
        "prolonged_npo",
        "no_preoperative_mrcp",
        "incomplete_appendectomy",
        "prior_vertebroplasty",
        # disease sub-type / imaging / exam findings
        "anterior_wall_mi",
        "brainstem_infarct",
        "choledocholithiasis",
        "closed_loop_obstruction",
        "cortical_infarct",
        "cortical_location",
        "emphysema_predominant",
        "free_floating_thrombus",
        "frontal_lobe_infarct",
        "gangrenous_cholecystitis",
        "hemiplegia",
        "hemorrhagic_transformation",
        "iliofemoral_dvt",
        "intraventricular_hemorrhage",
        "large_hematoma",
        "large_infarct_volume",
        "large_initial_volume",
        "large_mca_infarct",
        "large_or_bilateral_pe",
        "large_residual_dvt",
        "large_varices",
        "lower_limb_cellulitis",
        "massive_aspiration",
        "necrotizing_pancreatitis",
        "perforated_appendicitis",
        "pneumonia_as_source",
        "portal_hypertension",
        "portal_hypertension_severe",
        "proximal_dvt",
        "right_hemisphere_infarct",
        "right_heart_failure",
        "saddle_embolus",
        "spot_sign_on_cta",
        "transmural_mi",
        "ulcer_with_visible_vessel",
        "unclear_anatomy",
        "variceal_source",
        "dysphagia",
        "severe_dysphagia",
        "thick_secretions",
        "urinary_obstruction",
        "urinary_retention",
        "oliguric",
        "rhabdomyolysis",
        "nephrotic_range_proteinuria",
        "severe_disability",
        "sepsis",
        "spontaneous_bacterial_peritonitis",
        "infection",
        "hepatic_encephalopathy",
        "alcohol_withdrawal",
        "gi_bleeding",
        "hematemesis",
        "constipation",
        "vomiting",
        "vomiting_persistent",
        "active_vomiting",
        "poor_oral_intake",
        "electrolyte_imbalance",
        "hypercapnia_baseline",
        "polycythemia",
        "coagulopathy",
        "cardiogenic_shock_on_arrival",
        "treatment_resistant_archetype",
        "new_onset_t1dm",
        "first_mi",
        # lab-value thresholds not tied to a state variable (held in no draw of the measured cohorts, Issue #4555)
        "baseline_k_low",
        "hypokalemia",
        "hypomagnesemia",
        "hypophosphatemia",
        # history / social
        "cha2ds2_vasc_high",
        "injection_drug_use",
        "poor_dentition",
        "prior_cellulitis",
        "prior_gi_bleed",
        "prior_sbp",
        "prior_transfusion_reaction",
        "recurrent_dvt",
        "recurrent_pe",
        "social_isolation",
        "pregnancy",
    }
)
"""Conditions that need stay / scenario context not yet available to the
complication evaluator: the ``planned`` entries of the registry,
False until that context is wired."""


@dataclass
class ComplicationContext:
    """Stay context for complication risk factors (Issue #2101): day indices
    of ICU transfer / intubation / surgery / first antibiotic, active
    medication and home-medication names (upper case), procedure types."""

    icu_day: int | None = None
    intubated_day: int | None = None
    surgery_day: int | None = None
    antibiotic_start_day: int | None = None
    medications: set[str] = field(default_factory=set)
    home_medications: set[str] = field(default_factory=set)
    procedure_types: set[str] = field(default_factory=set)
    dvt_prophylaxis: bool | None = None
    """Planned pharmacologic VTE prophylaxis (the prophylaxis module adds the
    order after the stay, so it is decided up front); None = unknown."""
    lab_results: list[Any] = field(default_factory=list)
    """The stay's laboratory results resulted so far (``OrderResult``), read by the
    ``stay_lab`` risk factors (Issue #4555)."""


# Drug classes used by context risk factors, as catalog selectors
# (codes/data/drugs.yaml; Issue #2372): a medication counts when its catalog
# drug_id is one of ``drugs`` or it has one of ``classes`` (with dotted
# ancestors), unless it also has one of ``exclude_classes``. The lists are data
# (condition_thresholds.yaml).
DRUG_CLASSES: dict[str, dict[str, tuple[str, ...]]] = {
    name: {
        key: tuple(values)
        for key, values in (("drugs", c.drugs), ("classes", c.classes), ("exclude_classes", c.exclude_classes))
        if values
    }
    for name, c in _THRESHOLDS.drug_classes.items()
}


def is_in_drug_class(name: str, drug_class: str) -> bool:
    """True when the medication ``name`` belongs to the context drug class."""
    sel = DRUG_CLASSES[drug_class]
    if not medication_matches(name, sel.get("drugs", ()), sel.get("classes", ())):
        return False
    return not set(sel.get("exclude_classes", ())) & set(drug_classes(name))


# condition -> (kind, argument)
CONTEXT_RESOLVED: dict[str, tuple[str, str]] = {
    "icu_stay": ("since", "icu_day"),
    "mechanical_ventilation": ("since", "intubated_day"),
    "recent_surgery": ("since", "surgery_day"),
    "opioid_use": ("drug", "opioid"),
    "nsaid_use": ("drug", "nsaid"),
    "fluoroquinolone_use": ("drug", "fluoroquinolone"),
    "clindamycin_use": ("drug", "clindamycin"),
    "anticoagulation": ("drug", "therapeutic_anticoagulant"),
    "unfractionated_heparin_use": ("drug", "heparin"),
    "corticosteroid_use": ("drug", "steroid"),
    "chronic_steroid_use": ("home_drug", "steroid"),
    "ppi_use": ("drug", "ppi"),
    "benzodiazepine_use": ("drug", "benzodiazepine"),
    "diuretic_use": ("drug", "diuretic"),
    "ace_inhibitor_use": ("drug", "ace_inhibitor"),
    "no_anticoagulant": ("no_drug", "anticoagulant"),
    "urinary_catheter": ("procedure", "urinary_catheter"),
    "central_line_present": ("procedure", "central_line"),
}
"""Context conditions resolved from :class:`ComplicationContext` (Issue #2101)."""

_MISSING_CLASSES = sorted(
    {arg for kind, arg in CONTEXT_RESOLVED.values() if kind in ("drug", "no_drug", "home_drug")} - set(DRUG_CLASSES)
)
if _MISSING_CLASSES:
    raise ValueError(f"condition_thresholds.yaml: drug_classes lacks {_MISSING_CLASSES}")


def resolve_context_condition(condition: str, ctx: ComplicationContext | None, day: int) -> bool:
    """Evaluate a :data:`CONTEXT_RESOLVED` condition; False without context."""
    if ctx is None:
        return False
    kind, arg = CONTEXT_RESOLVED[condition]
    if kind == "since":
        start = getattr(ctx, arg)
        return start is not None and day >= start
    if kind in ("drug", "no_drug", "home_drug"):
        names = ctx.home_medications if kind == "home_drug" else ctx.medications | ctx.home_medications
        present = any(is_in_drug_class(name, arg) for name in names)
        if arg == "anticoagulant" and kind == "no_drug" and ctx.dvt_prophylaxis:
            present = True  # planned prophylaxis counts only against "no prophylaxis"
        return not present if kind == "no_drug" else present
    return arg in ctx.procedure_types


def stay_medication_holds(spec: MedicationCondition, ctx: ComplicationContext | None) -> bool:
    """Whether the stay has a medication of every class of ``spec.all`` and none of a class of
    ``spec.none``, among the medications in effect and the home medications (Issue #4555); False
    without a stay context."""
    if ctx is None:
        return False
    names = ctx.medications | ctx.home_medications
    return all(any(is_in_drug_class(n, c) for n in names) for c in spec.all) and not any(
        is_in_drug_class(n, c) for c in spec.none for n in names
    )


# --- The risk-factor vocabulary as a named-predicate registry (Issue #4488) ---


class RiskFactorFacts(NamedTuple):
    """What a risk-factor predicate reads: the day's state, the patient, the stay
    day, the stay's severity category and the stay context (None when absent)."""

    state: Any
    patient: Any
    day: int
    severity: str
    context: ComplicationContext | None


RiskEvaluate = Callable[[RiskFactorFacts], bool]

RISK_FACTOR_COMPARISON_VARS: str = r"[a-z_]+"
"""Variable names of the risk-factor comparison form: lower case and ``_`` only."""

RISK_FACTOR_COMPARISON_OPS: tuple[str, ...] = ("<=", ">=", "<", ">")
"""Operators of the risk-factor comparison form (no ``==``)."""

PROFILE_SUSCEPTIBILITIES: tuple[str, ...] = ("delirium_susceptibility", "dvt_susceptibility")
"""Comparison variables read from the patient's physiological profile, not the day's state."""


def _person_view(patient: Any) -> Any:
    """``modifier_conditions.evaluate_person_condition`` expects ICD strings in ``chronic_conditions``;
    inpatient patients carry ``ChronicCondition`` objects."""
    return SimpleNamespace(
        age=getattr(patient, "age", 0),
        sex=getattr(patient, "sex", ""),
        bmi=getattr(patient, "bmi", 0.0),
        smoking_status=getattr(patient, "smoking_status", "never"),
        chronic_conditions=[
            str(getattr(c, "code", c) or "") for c in (getattr(patient, "chronic_conditions", None) or [])
        ],
    )


_IMMOBILITY_DAYS = re.compile(r"immobility_days\s*>\s*([0-9]+)\s*")
"""The name family with a number, matched in full (Issue #4490): a name that only
starts like it (``immobility_days >= 3``) is not of the family, so the loader rejects
it instead of accepting a name that could only evaluate False."""


STAY_DURATION_STARTS: dict[str, str] = {
    "icu_days": "icu_day",
    "mechanical_ventilation_days": "intubated_day",
    "antibiotic_days": "antibiotic_start_day",
}
"""Stay duration a risk factor may compare with a number (``icu_days > 7``) -> the field of
:class:`ComplicationContext` that holds the hospital day it started; the duration is the days since that day."""

PLANNED_COMPARISON_VARS: frozenset[str] = frozenset(
    {
        "ejection_fraction",  # left ventricular ejection fraction, %
        "platelets",  # platelet count, 10^3/uL
        "admission_potassium",  # first potassium of the stay, mmol/L
        "sodium",  # serum sodium, mmol/L
        "ph",  # arterial pH
        "ascitic_protein",  # ascitic fluid protein, g/dL
        "glucose_drop_per_hour",  # fall of blood glucose under insulin, mg/dL per hour
    }
)
"""Variables a risk factor may compare with a number although the complication evaluator does not read them
yet (``ejection_fraction < 30``). Such a comparison is ``planned``: accepted at load, always False, and listed
by ``engine.planned_risk_factor_report``."""


def _stay_duration(name: str) -> RiskEvaluate | None:
    c = _comparison(name)
    if c is None or c.var not in STAY_DURATION_STARTS:
        return None
    var, op, days = c

    def holds(f: RiskFactorFacts) -> bool:
        start = None if f.context is None else getattr(f.context, STAY_DURATION_STARTS[var])
        return start is not None and compare(op, float(f.day - start), days)

    return holds


def _stay_lab(name: str) -> RiskEvaluate | None:
    holds = stay_lab_comparison(name)
    return None if holds is None else lambda f: f.context is not None and holds(f.context.lab_results)


def _planned_comparison(name: str) -> RiskEvaluate | None:
    c = parse_comparison(name, allowed_vars="[a-z_][a-z0-9_]*", allowed_ops=RISK_FACTOR_COMPARISON_OPS)
    return (lambda _f: False) if c is not None and c.var in PLANNED_COMPARISON_VARS else None


def _age_comparison(name: str) -> RiskEvaluate | None:
    holds = person_age_comparison(name)
    return None if holds is None else lambda f: holds(f.patient)


def _immobility_days(name: str) -> RiskEvaluate | None:
    m = _IMMOBILITY_DAYS.fullmatch(name)
    if m is None:
        return None
    days = int(m.group(1))
    return lambda f: f.day > days


def _comparison(name: str) -> Comparison | None:
    return parse_comparison(name, allowed_vars=RISK_FACTOR_COMPARISON_VARS, allowed_ops=RISK_FACTOR_COMPARISON_OPS)


def _profile_comparison(name: str) -> RiskEvaluate | None:
    c = _comparison(name)
    if c is None or c.var not in PROFILE_SUSCEPTIBILITIES:
        return None
    var, op, value = c

    def evaluate(f: RiskFactorFacts) -> bool:
        profile = getattr(f.patient, "physiological_profile", None)
        return profile is not None and compare(op, float(getattr(profile, var)), value)

    return evaluate


def _state_comparison(state_vars: frozenset[str]) -> Callable[[str], RiskEvaluate | None]:
    def resolve(name: str) -> RiskEvaluate | None:
        c = _comparison(name)
        if c is None or c.var not in state_vars:
            return None
        var, op, value = c
        return lambda f: compare(op, float(getattr(f.state, var)), value)

    return resolve


def _state_alias(name: str) -> RiskEvaluate:
    var, op, value = STATE_ALIASES[name]
    return lambda f: compare(op, float(getattr(f.state, var)), value)


def _stay_count_of_patient(name: str) -> RiskEvaluate | None:
    holds = person_count_comparison(name)
    return None if holds is None else lambda f: holds(f.patient)


def build_risk_factor_registry(state_vars: frozenset[str]) -> PredicateRegistry[RiskFactorFacts]:
    """The risk-factor vocabulary in resolution order; ``state_vars`` are the
    physiology state variables the comparison form may name (the physiology
    module's ``canonical_state_vars()``, passed in by the engine so that this
    vocabulary does not import the physiology engine)."""
    registry: PredicateRegistry[RiskFactorFacts] = PredicateRegistry("complication risk factors")
    registry.add_family("age <op> <number>", "age", _age_comparison)
    registry.add_names("severity", {"severity_severe"} | SEVERITY_ALIASES, lambda _n: lambda f: f.severity == "severe")
    registry.add_names("sex", ["female"], lambda _n: lambda f: getattr(f.patient, "sex", "") == "F")
    registry.add_names("immobility", ["immobility"], lambda _n: lambda f: f.day > IMMOBILITY_DEFAULT_DAYS)
    registry.add_family("immobility_days > <n>", "immobility", _immobility_days)
    registry.add_family("<profile susceptibility> <op> <number>", "profile_threshold", _profile_comparison)
    registry.add_family("<state variable> <op> <number>", "state_threshold", _state_comparison(state_vars))
    registry.add_names("state_alias", STATE_ALIASES, _state_alias)
    stay = load_stay_risk_factors()
    registry.add_names(
        STAY_LAB,
        stay.labs,
        lambda n: lambda f: f.context is not None and lab_holds(stay.labs[n], f.context.lab_results),
    )
    registry.add_family("<stay lab reading> <op> <number>", STAY_LAB, _stay_lab)
    registry.add_names(
        STAY_MEDICATION, stay.medications, lambda n: lambda f: stay_medication_holds(stay.medications[n], f.context)
    )
    registry.add_names("context", CONTEXT_RESOLVED, lambda n: lambda f: resolve_context_condition(n, f.context, f.day))
    registry.add_family("<stay duration> <op> <number>", "context", _stay_duration)
    registry.add_names("patient_condition", PATIENT_CONDITIONS, lambda n: lambda f: has_condition(f.patient, n))
    registry.add_names(
        "malnutrition",
        ["malnutrition"],
        lambda _n: lambda f: 0 < float(getattr(f.patient, "bmi", 0.0) or 0.0) < MAX_MALNUTRITION_BMI,
    )
    registry.add_names(
        "person", PERSON_CONDITIONS, lambda n: lambda f: evaluate_person_condition(n, _person_view(f.patient))
    )
    registry.add_names(HISTORY, ARCHETYPE_HISTORY_NAMES, lambda n: lambda f: person_history_condition(n)(f.patient))
    registry.add_family(
        "<earlier-stay count> <op> <number>",
        STAY_COUNT,
        _stay_count_of_patient,
    )
    registry.add_names(PLANNED, CONTEXT_CONDITIONS, lambda _n: lambda _f: False)
    registry.add_family("<planned variable> <op> <number>", PLANNED, _planned_comparison)
    clash = (set(STAY_DURATION_STARTS) | PLANNED_COMPARISON_VARS | set(stay.lab_readings)) & (
        state_vars | set(PROFILE_SUSCEPTIBILITIES)
    )
    if clash:
        raise ValueError(f"comparison variables with two meanings: {sorted(clash)}")
    return registry
