"""Vocabularies of the severity-modifier and archetype-modifier conditions of disease YAMLs (Issue #4489).

``severity.modifiers[].condition`` and ``archetype_modifiers[].condition`` are
named-predicate registries (``predicates.py``), like the complication risk
factors (``complication_risk_conditions.py``):

- :data:`SEVERITY_MODIFIER_PREDICATES` reads one person record (a
  ``PersonRecord`` at population time, a patient at admission). In resolution
  order: the patient-level names (``age_over_65`` / ``_75`` / ``_80`` / ``_85``,
  ``age_under_5``, ``obesity`` / ``obesity_bmi_over_30``, ``smoking_current``,
  ``multiple_comorbidities``), the patient value sets of
  ``codes/data/valuesets.yaml`` (:data:`PATIENT_CONDITIONS`), and
  :data:`RESERVED_INTRINSIC_CONDITIONS` as ``planned``. The non-planned names
  are :data:`PERSON_CONDITIONS`, the patient-level vocabulary the complication
  risk factors also resolve.
- :data:`ARCHETYPE_MODIFIER_PREDICATES` reads :class:`ArchetypeFacts` (the
  patient's physiological profile and the patient). In resolution order: the
  comparison ``<variable> <op> <number>`` on ``age`` (patient) or
  ``immune_reactivity`` / ``treatment_sensitivity`` (profile); the same form on
  :data:`ARCHETYPE_PLANNED_VARS`, variables the simulator does not model, as
  ``planned``; :data:`PERSON_CONDITIONS`; and
  :data:`ARCHETYPE_RESERVED_CONDITIONS` together with
  :data:`RESERVED_INTRINSIC_CONDITIONS` as ``planned``.

A ``planned`` name is accepted at load and evaluates False; any other name is
unknown and the disease-protocol loader rejects it naming the file and the key
path. ``clinosim.modules.disease.severity`` evaluates the severity modifiers
through this module (dependency direction disease -> clinical_course), so the
vocabulary does not import the disease module.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict

from clinosim.codes.drugs import medication_matches
from clinosim.codes.valuesets import has_condition, patient_condition_names
from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.predicates import PLANNED, PredicateRegistry, compare, parse_comparison

PATIENT_CONDITIONS: frozenset[str] = patient_condition_names()
"""Named patient conditions (diabetes, CKD, dementia, immunosuppressed, ...): the
internal value sets in ``codes/data/valuesets.yaml``, shared with the
complication risk factors (Issues #2280, #2285)."""

AGE_OVER_THRESHOLDS: dict[str, int] = {
    "age_over_65": 65,
    "age_over_75": 75,
    "age_over_80": 80,
    "age_over_85": 85,
}
"""``age_over_<N>`` names of the severity vocabulary: age >= N."""


RESERVED_INTRINSIC_CONDITIONS: frozenset[str] = frozenset(
    {
        "anterior_wall_MI",
        "saddle_embolus",
        "iliofemoral_location",
        "bilateral_dvt",
        "phlegmasia_signs",
        "intraventricular_hemorrhage",
        "acalculous",
        "gcs_below_8",
        "APACHE_II_above_8",
        "FEV1_below_30",
        "hypercapnia_baseline",
        "first_presentation_T1DM",
        "delayed_presentation",
        "coagulopathy",
        "multiple_levels",
        "neurological_deficit",
        "hernia_incarcerated",
        "WPW_syndrome",
        "sepsis",
        "prior_abdominal_surgery",
        "urinary_obstruction",
        "urinary_catheter",
        "symptom_duration_over_48h",
        "symptom_duration_over_72h",
        "anticoagulant_use",
        "chronic_steroid_use",
        "home_oxygen_use",
        "pregnancy",
        "medication_noncompliance",
        "poor_functional_status",
        "prior_icu_admission",
        "prior_icu_for_asthma",
    }
)
"""Disease sub-type / scenario conditions not derivable from the person record:
``planned`` entries of both modifier vocabularies (accepted, always False) until
the scenario-flag mechanism provides them."""

ARCHETYPE_RESERVED_CONDITIONS: frozenset[str] = frozenset(
    {
        "dysphagia_known",
        "troponin_elevated_and_rv_dysfunction",
        "tpa_received",
        "injection_drug_use",
        "antiviral_within_48h",
        "prerenal_etiology",
        "active_infection",
        "hematoma_volume_above_30mL",
        "acalculous_cholecystitis",
        "prior_vte",
        "iliofemoral_location",
        "symptom_duration_over_72h",
        "symptom_duration_over_48h",
        "prior_stroke",
        "peptic_ulcer_history",
        "anterior_wall_MI",
        "prior_abdominal_surgery",
        "hernia_incarcerated",
        "medication_noncompliance",
        "sepsis",
        "prior_icu_admission",
        "prior_icu_for_asthma",
    }
)
"""Scenario conditions used only in ``archetype_modifiers``, not derivable from
the patient or the profile: ``planned`` entries (accepted, always False)."""

HOME_ANTICOAGULANT_CLASSES: tuple[str, ...] = ("anticoagulant.doac", "anticoagulant.vka")
"""``anticoagulant_use`` (archetype modifiers): the patient takes an oral anticoagulant at home (a direct
oral anticoagulant or a vitamin K antagonist), the drug classes of ``codes/data/drugs.yaml`` (Issue #4554)."""

ARCHETYPE_STAY_CONDITIONS: frozenset[str] = frozenset({"anticoagulant_use"})
"""Archetype-modifier names the patient record decides at admission (Issue #4554); their expected share per
disease is in ``reference_data/archetype_modifier_prevalence.yaml`` and the archetype selection centres their
effect on it, so the archetype mix of the disease is the authored one."""

ARCHETYPE_COMPARISON_VARS: str = r"\w+"
"""Variable names of the archetype comparison form (letters, digits, ``_``)."""

ARCHETYPE_COMPARISON_OPS: tuple[str, ...] = ("<=", ">=", "<", ">", "==")
"""Operators of the archetype comparison form."""

ARCHETYPE_PATIENT_VARS: tuple[str, ...] = ("age",)
ARCHETYPE_PROFILE_VARS: tuple[str, ...] = ("immune_reactivity", "treatment_sensitivity")
ARCHETYPE_PLANNED_VARS: tuple[str, ...] = ("prior_dka_episodes", "prior_abdominal_surgery")
"""Comparison variables the simulator does not model: a comparison on them is ``planned``."""

ARCHETYPE_EXPRESSION_VARS: frozenset[str] = frozenset(
    ARCHETYPE_PATIENT_VARS + ARCHETYPE_PROFILE_VARS + ARCHETYPE_PLANNED_VARS
)
"""Every variable the archetype comparison form accepts at load."""


class ArchetypeFacts(NamedTuple):
    """What an archetype-modifier predicate reads."""

    profile: Any
    patient: Any


PersonEvaluate = Callable[[Any], bool]


def _age_over(name: str) -> PersonEvaluate:
    threshold = AGE_OVER_THRESHOLDS[name]
    return lambda person: int(getattr(person, "age", 0)) >= threshold


def build_severity_modifier_registry() -> PredicateRegistry[Any]:
    """The severity-modifier vocabulary in resolution order (facts: one person record)."""
    registry: PredicateRegistry[Any] = PredicateRegistry("severity modifiers")
    registry.add_names("age", AGE_OVER_THRESHOLDS, _age_over)
    registry.add_names("age", ["age_under_5"], lambda _n: lambda person: int(getattr(person, "age", 999)) < 5)
    registry.add_names(
        "bmi",
        ["obesity", "obesity_bmi_over_30"],
        lambda _n: lambda person: float(getattr(person, "bmi", 0.0)) >= 30.0,
    )
    registry.add_names(
        "smoking",
        ["smoking_current"],
        lambda _n: lambda person: getattr(person, "smoking_status", "never") == "current",
    )
    registry.add_names(
        "comorbidity_count",
        ["multiple_comorbidities"],
        lambda _n: lambda person: len(getattr(person, "chronic_conditions", []) or []) >= 3,
    )
    registry.add_names("patient_condition", PATIENT_CONDITIONS, lambda n: lambda person: has_condition(person, n))
    registry.add_names(PLANNED, RESERVED_INTRINSIC_CONDITIONS, lambda _n: lambda _person: False)
    return registry


SEVERITY_MODIFIER_PREDICATES: PredicateRegistry[Any] = build_severity_modifier_registry()
"""Every severity-modifier name, in resolution order (Issue #4489)."""

PERSON_CONDITIONS: frozenset[str] = frozenset(
    name for name in SEVERITY_MODIFIER_PREDICATES.exact_names() if name not in RESERVED_INTRINSIC_CONDITIONS
)
"""The patient-level names that evaluate on a person record (the non-planned severity-modifier names)."""


def evaluate_person_condition(condition: str, person: object) -> bool:
    """True iff the patient-level ``condition`` holds for ``person``; ``planned`` and unknown names are False."""
    predicate = SEVERITY_MODIFIER_PREDICATES.resolve(condition)
    return predicate is not None and bool(predicate.evaluate(person))


def _archetype_comparison(
    variables: tuple[str, ...], read: Callable[[ArchetypeFacts, str], float]
) -> Callable[[str], Callable[[ArchetypeFacts], bool] | None]:
    def resolve(name: str) -> Callable[[ArchetypeFacts], bool] | None:
        c = parse_comparison(name, allowed_vars=ARCHETYPE_COMPARISON_VARS, allowed_ops=ARCHETYPE_COMPARISON_OPS)
        if c is None or c.var not in variables:
            return None
        var, op, value = c
        return lambda f: compare(op, read(f, var), value)

    return resolve


def _planned_comparison(name: str) -> Callable[[ArchetypeFacts], bool] | None:
    c = parse_comparison(name, allowed_vars=ARCHETYPE_COMPARISON_VARS, allowed_ops=ARCHETYPE_COMPARISON_OPS)
    if c is None or c.var not in ARCHETYPE_PLANNED_VARS:
        return None
    return lambda _f: False


def _home_anticoagulant(f: ArchetypeFacts) -> bool:
    """The patient's home medications include an oral anticoagulant."""
    return any(
        medication_matches(str(getattr(m, "drug_name", "") or ""), (), HOME_ANTICOAGULANT_CLASSES)
        for m in getattr(f.patient, "current_medications", None) or []
    )


class ArchetypeModifierPrevalence(BaseModel):
    """Schema of ``reference_data/archetype_modifier_prevalence.yaml``: disease -> condition -> share."""

    model_config = ConfigDict(extra="forbid")
    prevalence: dict[str, dict[str, float]]


@functools.cache
def _prevalence() -> ArchetypeModifierPrevalence:
    return ArchetypeModifierPrevalence.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "archetype_modifier_prevalence.yaml")
    )


def archetype_modifier_prevalence(disease_id: str) -> dict[str, float]:
    """The share of the admitted patients of ``disease_id`` for whom each stay-decided archetype-modifier
    condition holds (an empty dict when the disease has none)."""
    return dict(_prevalence().prevalence.get(disease_id, {}))


def build_archetype_modifier_registry() -> PredicateRegistry[ArchetypeFacts]:
    """The archetype-modifier vocabulary in resolution order (facts: :class:`ArchetypeFacts`)."""
    registry: PredicateRegistry[ArchetypeFacts] = PredicateRegistry("archetype modifiers")
    registry.add_family(
        "age <op> <number>",
        "age",
        _archetype_comparison(ARCHETYPE_PATIENT_VARS, lambda f, var: float(getattr(f.patient, var, 0))),
    )
    registry.add_family(
        "<profile variable> <op> <number>",
        "profile_threshold",
        _archetype_comparison(ARCHETYPE_PROFILE_VARS, lambda f, var: float(getattr(f.profile, var, 0.0))),
    )
    registry.add_family("<unmodelled variable> <op> <number>", PLANNED, _planned_comparison)
    registry.add_names("person", PERSON_CONDITIONS, lambda n: lambda f: evaluate_person_condition(n, f.patient))
    registry.add_names("home_medication", ARCHETYPE_STAY_CONDITIONS, lambda _n: _home_anticoagulant)
    registry.add_names(
        PLANNED,
        (ARCHETYPE_RESERVED_CONDITIONS | RESERVED_INTRINSIC_CONDITIONS) - ARCHETYPE_STAY_CONDITIONS,
        lambda _n: lambda _f: False,
    )
    return registry


ARCHETYPE_MODIFIER_PREDICATES: PredicateRegistry[ArchetypeFacts] = build_archetype_modifier_registry()
"""Every archetype-modifier name, in resolution order (Issue #4489)."""
