"""Defines the condition names a disease protocol may use for the risk factors of a complication (age
thresholds, severity, sex, immobility days, lab comparisons and so on) and how each name is
resolved. It decides which patients are at higher risk of a complication in the generated data.

Vocabulary for disease-YAML ``complications[].risk_factors[].condition`` (Issues #2093, #4488).

Every name is an entry of the named-predicate registry (``predicates.py``)
that :func:`build_risk_factor_registry` builds and ``engine.RISK_FACTOR_PREDICATES``
holds. A name resolves to the first step that knows it,
in this order:

1. ``age_over_<N>`` / ``age_under_<N>``; ``severity_severe`` and
   :data:`SEVERITY_ALIASES`; ``female``; ``immobility`` and
   ``immobility_days > <n>`` (``<N>`` / ``<n>`` a whole number, the name matched
   in full, Issue #4490);
2. ``<variable> <op> <number>`` (:data:`RISK_FACTOR_COMPARISON_VARS`,
   :data:`RISK_FACTOR_COMPARISON_OPS`) for ``delirium_susceptibility`` /
   ``dvt_susceptibility`` of the patient's profile, then for any canonical
   physiology state variable;
3. :data:`STATE_ALIASES`, :data:`CONTEXT_RESOLVED`, :data:`PATIENT_CONDITIONS`,
   ``malnutrition`` / ``baseline_malnutrition``;
4. the patient-level vocabulary shared with the severity and archetype
   modifiers (``modifier_conditions.PERSON_CONDITIONS``: ``obesity``,
   ``smoking_current``, ``multiple_comorbidities``, ...);
5. the names of ``reference_data/stay_risk_factors.yaml`` (:mod:`stay_risk_conditions`): the stay's laboratory
   results and medications decide them (kinds ``stay_lab`` and ``stay_medication``, Issue #4555);
6. the history names of ``reference_data/archetype_history_conditions.yaml`` and the comparison on the number of
   earlier stays (:mod:`modifier_conditions`, Issue #4676): the problem list and the person's earlier stays, read
   the way the severity and archetype modifiers read them;
7. :data:`CONTEXT_CONDITIONS`, registered as ``planned``: names that need stay
   or scenario context the complication evaluator does not have yet (drug
   exposure, devices, procedures, imaging findings, disease sub-types). They
   evaluate False and are listed by ``engine.planned_risk_factor_report``.

Any other name is unknown: the disease-protocol loader rejects it naming the
file and the key path, so a typo can no longer silently disable a risk factor.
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
    stay_risk_factors,
)

PATIENT_CONDITIONS: frozenset[str] = patient_condition_names()
"""Condition names resolved from the patient's chronic problem list: the
internal value sets in ``codes/data/valuesets.yaml``, the same table the
severity modifiers use (Issue #2285)."""

IMMOBILITY_DEFAULT_DAYS: int = 2
"""Bare ``immobility``: bed-bound beyond the first two hospital days (same as
``immobility_days > 2``, the most common explicit form in the YAMLs)."""

MALNUTRITION_BMI_MAX: float = 18.5
"""``malnutrition`` / ``baseline_malnutrition``: BMI below the WHO underweight cut-off."""

STATE_ALIASES: dict[str, tuple[str, str, float]] = {
    "altered_consciousness": ("consciousness_impairment", ">=", 0.25),
    "reduced_consciousness": ("consciousness_impairment", ">=", 0.25),
    "decreased_consciousness": ("consciousness_impairment", ">=", 0.25),
    "GCS_below_10": ("consciousness_impairment", ">=", 0.5),
    "hypoxemia_severe": ("oxygenation_impairment", ">=", 0.35),
    "severe_dehydration": ("volume_status", "<=", -0.4),
    "volume_depleted": ("volume_status", "<=", -0.2),
    "renal_impairment": ("renal_function", "<", 0.6),
    "severe_inflammation": ("inflammation_level", ">", 0.6),
    "cardiogenic_shock": ("perfusion_status", "<", 0.3),
    "hyperglycemia": ("glucose_status", ">", 0.3),
}
"""Named conditions resolved from the day's physiological state. Consciousness
thresholds match the AVPU cut-offs (V at 0.25, P at 0.5)."""

SEVERITY_ALIASES: frozenset[str] = frozenset({"severe_DKA"})
"""Named conditions equivalent to ``severity_severe`` for the owning disease."""

CONTEXT_CONDITIONS: frozenset[str] = frozenset(
    {
        # drug exposure / treatment
        "tpa_received",
        "aggressive_insulin_without_K_monitoring",
        "contrast_volume_high",
        "delayed_antibiotic",
        "excessive_IV_fluid",
        "excessive_diuresis",
        "high_vasopressor_dose",
        "massive_fluid_resuscitation",
        "multiple_transfusions",
        "nephrotoxic_drugs",
        "no_reperfusion",
        "not_switched_to_D5_timely",
        "subtherapeutic_anticoagulation",
        # devices / procedures / setting
        "cbd_exploration",
        "conversion_to_open",
        "ercp_performed",
        "ng_tube_high_output",
        "open_surgery",
        "procedure_recent",
        "prolonged_NPO",
        "no_preoperative_mrcp",
        "incomplete_appendectomy",
        "prior_vertebroplasty",
        # disease sub-type / imaging / exam findings
        "anterior_wall_MI",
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
        "spot_sign_on_CTA",
        "transmural_MI",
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
        "SBP",
        "infection",
        "hepatic_encephalopathy",
        "alcohol_withdrawal",
        "GI_bleeding",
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
        "new_onset_T1DM",
        "first_MI",
        "EF_below_30",
        "EF_below_40",
        # lab-value thresholds not tied to a state variable (held in no draw of the measured cohorts, Issue #4555)
        "Plt_below_50",
        "admission_K_below_4",
        "baseline_K_low",
        "hypokalemia",
        "hypomagnesemia",
        "hyponatremia_below_125",
        "pH_below_7.0",
        "severe_acidosis_pH_below_7.0",
        "ascitic_protein_below_1",
        "hypophosphatemia",
        "rapid_glucose_drop_over_100_per_hour",
        # history / social
        "CHA2DS2_VASc_high",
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
# ancestors), unless it also has one of ``exclude_classes``. Replaces the
# upper-case name-substring tuples.
DRUG_CLASSES: dict[str, dict[str, tuple[str, ...]]] = {
    "opioid": {"classes": ("opioid",)},
    # Analgesic NSAIDs; low-dose aspirin is an antiplatelet, not an NSAID exposure.
    "nsaid": {"classes": ("nsaid",), "exclude_classes": ("antiplatelet",)},
    "fluoroquinolone": {"classes": ("antibiotic.fluoroquinolone",)},
    "clindamycin": {"drugs": ("clindamycin",)},
    # VTE prophylaxis / treatment; nafamostat anticoagulates a dialysis circuit only.
    "anticoagulant": {"classes": ("anticoagulant",), "exclude_classes": ("anticoagulant.serine_protease",)},
    "therapeutic_anticoagulant": {"classes": ("anticoagulant.doac", "anticoagulant.vka")},
    "heparin": {"drugs": ("heparin",)},
    "steroid": {"classes": ("corticosteroid",)},
    "ppi": {"classes": ("ppi",)},
    "benzodiazepine": {"classes": ("benzodiazepine",)},
    "antiplatelet": {"classes": ("antiplatelet",)},
    "aspirin": {"classes": ("antiplatelet.cox_inhibitor",)},
    "p2y12_inhibitor": {"classes": ("antiplatelet.p2y12",)},
    "thrombolytic": {"classes": ("thrombolytic",)},
    "beta_blocker": {"classes": ("beta_blocker",)},
    "calcium_channel_blocker": {"classes": ("ccb",)},
    "diuretic": {"classes": ("diuretic",)},
    "ace_inhibitor": {"classes": ("acei",)},
    "antibiotic": {"classes": ("antibiotic",)},
}


def in_drug_class(name: str, drug_class: str) -> bool:
    """True when the medication ``name`` belongs to the context drug class."""
    sel = DRUG_CLASSES[drug_class]
    if not medication_matches(name, sel.get("drugs", ()), sel.get("classes", ())):
        return False
    return not set(sel.get("exclude_classes", ())) & set(drug_classes(name))


"""Drug-name substrings per class for medication-exposure risk factors."""

# condition -> (kind, argument)
CONTEXT_RESOLVED: dict[str, tuple[str, str]] = {
    "icu_stay": ("since", "icu_day"),
    "icu_stay_over_7_days": ("over7", "icu_day"),
    "mechanical_ventilation": ("since", "intubated_day"),
    "intubation": ("since", "intubated_day"),
    "mechanical_ventilation_over_7_days": ("over7", "intubated_day"),
    "surgical_patient": ("since", "surgery_day"),
    "recent_surgery": ("since", "surgery_day"),
    "antibiotic_duration_over_7_days": ("over7", "antibiotic_start_day"),
    "broad_spectrum_antibiotic_over_7_days": ("over7", "antibiotic_start_day"),
    "opioid_use": ("drug", "opioid"),
    "NSAID_use": ("drug", "nsaid"),
    "fluoroquinolone_use": ("drug", "fluoroquinolone"),
    "clindamycin_use": ("drug", "clindamycin"),
    "anticoagulation": ("drug", "therapeutic_anticoagulant"),
    "anticoagulant_use": ("drug", "therapeutic_anticoagulant"),
    "unfractionated_heparin_use": ("drug", "heparin"),
    "corticosteroid_use": ("drug", "steroid"),
    "steroid_use": ("drug", "steroid"),
    "chronic_steroid_use": ("home_drug", "steroid"),
    "PPI_use": ("drug", "ppi"),
    "benzodiazepine_use": ("drug", "benzodiazepine"),
    "diuretic_use": ("drug", "diuretic"),
    "ACE_inhibitor_use": ("drug", "ace_inhibitor"),
    "no_dvt_prophylaxis": ("no_drug", "anticoagulant"),
    "no_pharmacologic_dvt_prophylaxis": ("no_drug", "anticoagulant"),
    "no_anticoagulation": ("no_drug", "anticoagulant"),
    "urinary_catheter": ("procedure", "urinary_catheter"),
    "indwelling_catheter": ("procedure", "urinary_catheter"),
    "central_line_present": ("procedure", "central_line"),
}
"""Context conditions resolved from :class:`ComplicationContext` (Issue #2101)."""


def resolve_context_condition(condition: str, ctx: ComplicationContext | None, day: int) -> bool:
    """Evaluate a :data:`CONTEXT_RESOLVED` condition; False without context."""
    if ctx is None:
        return False
    kind, arg = CONTEXT_RESOLVED[condition]
    if kind in ("since", "over7"):
        start = getattr(ctx, arg)
        if start is None:
            return False
        return day >= start if kind == "since" else day - start > 7
    if kind in ("drug", "no_drug", "home_drug"):
        names = ctx.home_medications if kind == "home_drug" else ctx.medications | ctx.home_medications
        present = any(in_drug_class(name, arg) for name in names)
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
    return all(any(in_drug_class(n, c) for n in names) for c in spec.all) and not any(
        in_drug_class(n, c) for c in spec.none for n in names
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


_AGE_OVER = re.compile(r"age_over_([0-9]+)")
_AGE_UNDER = re.compile(r"age_under_([0-9]+)")
_IMMOBILITY_DAYS = re.compile(r"immobility_days\s*>\s*([0-9]+)\s*")
"""The name families with a number, matched in full (Issue #4490): a name that only
starts like one (``age_over_x``, ``immobility_days >= 3``) is not of the family, so the
loader rejects it instead of accepting a name that could only evaluate False."""


def _age_over(name: str) -> RiskEvaluate | None:
    m = _AGE_OVER.fullmatch(name)
    if m is None:
        return None
    threshold = int(m.group(1))
    return lambda f: int(getattr(f.patient, "age", 0)) >= threshold


def _age_under(name: str) -> RiskEvaluate | None:
    m = _AGE_UNDER.fullmatch(name)
    if m is None:
        return None
    threshold = int(m.group(1))
    return lambda f: int(getattr(f.patient, "age", 999)) < threshold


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
    registry.add_family("age_over_<N>", "age", _age_over)
    registry.add_family("age_under_<N>", "age", _age_under)
    registry.add_names("severity", {"severity_severe"} | SEVERITY_ALIASES, lambda _n: lambda f: f.severity == "severe")
    registry.add_names("sex", ["female"], lambda _n: lambda f: getattr(f.patient, "sex", "") == "F")
    registry.add_names("immobility", ["immobility"], lambda _n: lambda f: f.day > IMMOBILITY_DEFAULT_DAYS)
    registry.add_family("immobility_days > <n>", "immobility", _immobility_days)
    registry.add_family("<profile susceptibility> <op> <number>", "profile_threshold", _profile_comparison)
    registry.add_family("<state variable> <op> <number>", "state_threshold", _state_comparison(state_vars))
    registry.add_names("state_alias", STATE_ALIASES, _state_alias)
    stay = stay_risk_factors()
    registry.add_names(
        STAY_LAB,
        stay.labs,
        lambda n: lambda f: f.context is not None and lab_holds(stay.labs[n], f.context.lab_results),
    )
    registry.add_names(
        STAY_MEDICATION, stay.medications, lambda n: lambda f: stay_medication_holds(stay.medications[n], f.context)
    )
    registry.add_names("context", CONTEXT_RESOLVED, lambda n: lambda f: resolve_context_condition(n, f.context, f.day))
    registry.add_names("patient_condition", PATIENT_CONDITIONS, lambda n: lambda f: has_condition(f.patient, n))
    registry.add_names(
        "malnutrition",
        ["malnutrition", "baseline_malnutrition"],
        lambda _n: lambda f: 0 < float(getattr(f.patient, "bmi", 0.0) or 0.0) < MALNUTRITION_BMI_MAX,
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
    return registry
