"""Defines the condition names that disease protocols may use for severity modifiers and archetype
modifiers (age thresholds, obesity, smoking, comorbidity count, patient code groups and so on) and
how each name is evaluated. It decides which patients get a more severe or different course in the
generated data.

``severity.modifiers[].condition`` and ``archetype_modifiers[].condition`` are
named-predicate registries (``predicates.py``), like the complication risk
factors (``complication_risk_conditions.py``):

- :data:`SEVERITY_MODIFIER_PREDICATES` reads one person record (a
  ``PersonRecord`` at population time, a patient at admission). In resolution
  order: the comparison ``age <op> <number>`` (``age >= 75``, ``age < 5``), the
  patient-level names (``obesity``, ``smoking_current``,
  ``multiple_comorbidities``), the patient value sets of
  ``codes/data/valuesets.yaml`` (:data:`PATIENT_CONDITIONS`), and
  :data:`RESERVED_INTRINSIC_CONDITIONS` as ``planned``. The non-planned names
  are :data:`PERSON_CONDITIONS`, the patient-level vocabulary the complication
  risk factors also resolve.
- :data:`ARCHETYPE_MODIFIER_PREDICATES` reads :class:`ArchetypeFacts` (the
  patient's physiological profile, the patient and the day of the admission).
  In resolution order: the comparison ``<variable> <op> <number>`` on ``age``
  (patient), ``immune_reactivity`` / ``treatment_sensitivity`` (profile) or
  the number of earlier stays of a disease (``prior_dka_episodes``);
  :data:`PERSON_CONDITIONS`; the home-medication names; and the history names
  of ``reference_data/archetype_history_conditions.yaml`` (the problem list
  and the person's earlier stays). Every name evaluates from what the record
  holds at admission; a condition that is decided later (a treatment given, a
  finding, a sub-type) is not a name of this vocabulary, so a disease YAML
  that writes one is rejected (Issue #4641).

A ``planned`` name of the severity vocabulary is accepted at load and evaluates
False; any other name is unknown and the disease-protocol loader rejects it
naming the file and the key path. ``clinosim.modules.disease.severity`` evaluates the severity modifiers
through this module (dependency direction disease -> clinical_course), so the
vocabulary does not import the disease module.

See Issue #4489.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import fields
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.codes.drugs import medication_matches
from clinosim.codes.valuesets import has_condition, has_icd_prefix, patient_condition_names
from clinosim.datafiles import load_data_yaml, load_validated_yaml
from clinosim.modules.clinical_course.person_attributes import attribute_condition_evaluators
from clinosim.modules.clinical_course.predicates import PLANNED, PredicateRegistry, compare, parse_comparison
from clinosim.types.clinical import PhysiologicalState

_THRESHOLDS_YAML = Path(__file__).resolve().parent / "reference_data" / "condition_thresholds.yaml"


class _ThresholdBlock(BaseModel):
    """No unknown key, no type coercion, read-only."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _StateAlias(_ThresholdBlock):
    """One named condition on the day's physiological state: ``variable operator value``."""

    variable: str
    operator: Literal["<=", ">=", "<", ">"]
    value: float

    @field_validator("variable")
    @classmethod
    def _known_variable(cls, name: str) -> str:
        if name not in {f.name for f in fields(PhysiologicalState)}:
            raise ValueError(f"condition_thresholds.yaml: unknown state variable {name!r}")
        return name


class _DrugClass(_ThresholdBlock):
    """Catalog selectors of one kind of drug (``codes/data/drugs.yaml``)."""

    drugs: list[str] = []
    classes: list[str] = []
    exclude_classes: list[str] = []


class ConditionThresholds(_ThresholdBlock):
    """Shape of ``reference_data/condition_thresholds.yaml``."""

    immobility_default_days: int = Field(ge=0)
    malnutrition_bmi_below: float = Field(gt=0)
    obesity_bmi_from: float = Field(gt=0)
    multiple_comorbidities_from: int = Field(ge=1)
    state_aliases: dict[str, _StateAlias] = Field(min_length=1)
    severity_aliases: list[str]
    drug_classes: dict[str, _DrugClass] = Field(min_length=1)
    home_anticoagulant_classes: list[str] = Field(min_length=1)


@cache
def load_condition_thresholds() -> ConditionThresholds:
    """The checked content of ``condition_thresholds.yaml``."""
    return ConditionThresholds.model_validate(load_validated_yaml(_THRESHOLDS_YAML, ConditionThresholds))


PATIENT_CONDITIONS: frozenset[str] = patient_condition_names()
"""Named patient conditions (diabetes, CKD, dementia, immunosuppressed, ...): the
internal value sets in ``codes/data/valuesets.yaml``, shared with the
complication risk factors (Issues #2280, #2285)."""

PERSON_AGE_COMPARISON_OPS: tuple[str, ...] = ("<=", ">=", "<", ">")
"""Operators of the comparison on the person's age (``age >= 75``, ``age < 5``), the one form of an age
threshold in the severity-modifier and complication risk-factor vocabularies (naming-spec section 4)."""


RESERVED_INTRINSIC_CONDITIONS: frozenset[str] = frozenset(
    {
        "anterior_wall_mi",
        "saddle_embolus",
        "iliofemoral_location",
        "bilateral_dvt",
        "phlegmasia_signs",
        "intraventricular_hemorrhage",
        "acalculous",
        "hypercapnia_baseline",
        "first_presentation_t1dm",
        "delayed_presentation",
        "coagulopathy",
        "multiple_levels",
        "neurological_deficit",
        "hernia_incarcerated",
        "wpw_syndrome",
        "sepsis",
        "prior_abdominal_surgery",
        "urinary_obstruction",
        "urinary_catheter",
        "anticoagulant_use",
        "chronic_steroid_use",
        "home_oxygen_use",
        "pregnancy",
        "medication_noncompliance",
        "poor_functional_status",
    }
)
"""Disease sub-type / scenario conditions not derivable from the person record:
``planned`` entries of both modifier vocabularies (accepted, always False) until
the scenario-flag mechanism provides them."""

HOME_ANTICOAGULANT_CLASSES: tuple[str, ...] = tuple(load_condition_thresholds().home_anticoagulant_classes)
"""``anticoagulant_use`` (archetype modifiers): the patient takes an oral anticoagulant at home (a direct
oral anticoagulant or a vitamin K antagonist), the drug classes of ``codes/data/drugs.yaml`` listed in
``condition_thresholds.yaml`` (Issue #4554)."""

ARCHETYPE_COMPARISON_VARS: str = r"\w+"
"""Variable names of the archetype comparison form (letters, digits, ``_``)."""

ARCHETYPE_COMPARISON_OPS: tuple[str, ...] = ("<=", ">=", "<", ">", "==")
"""Operators of the archetype comparison form."""

ARCHETYPE_PATIENT_VARS: tuple[str, ...] = ("age",)
ARCHETYPE_PROFILE_VARS: tuple[str, ...] = ("immune_reactivity", "treatment_sensitivity")


class ArchetypeFacts(NamedTuple):
    """What an archetype-modifier predicate reads: the physiological profile, the patient and the day of the
    admission (the earlier stays a history name reads are those discharged on or before it; ``None`` reads none)."""

    profile: Any
    patient: Any
    admission_date: date | None = None


class ChronicStageSpec(BaseModel):
    """A chronic condition of an ICD prefix at a named stage (``ChronicCondition.stage``)."""

    model_config = ConfigDict(extra="forbid")
    icd_prefix: str
    stage: str


class StayHistorySpec(BaseModel):
    """What an earlier stay must hold; every key given must hold for the same stay."""

    model_config = ConfigDict(extra="forbid")
    stay_disease_ids: list[str] = []
    stay_discharge_icd_prefixes: list[str] = []
    stay_icu: bool = False


class HistoryConditionSpec(StayHistorySpec):
    """One alternative of a history name: a chronic-condition source, an earlier-stay source, or both (all must
    hold). A name given as a list holds when any alternative holds."""

    chronic_icd_prefixes: list[str] = []
    chronic_stage: ChronicStageSpec | None = None


class ArchetypeHistoryConditions(BaseModel):
    """Schema of ``reference_data/archetype_history_conditions.yaml``."""

    model_config = ConfigDict(extra="forbid")
    names: dict[str, HistoryConditionSpec | list[HistoryConditionSpec]]
    counts: dict[str, StayHistorySpec]


@cache
def _load_history_conditions() -> ArchetypeHistoryConditions:
    return ArchetypeHistoryConditions.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "archetype_history_conditions.yaml")
    )


ARCHETYPE_HISTORY_NAMES: frozenset[str] = frozenset(_load_history_conditions().names)
"""Archetype-modifier names read from the problem list or the person's earlier stays (Issue #4641)."""

ARCHETYPE_COUNT_VARS: tuple[str, ...] = tuple(_load_history_conditions().counts)
"""Comparison variables that count the person's earlier stays (``prior_dka_episodes``)."""

ARCHETYPE_EXPRESSION_VARS: frozenset[str] = frozenset(
    ARCHETYPE_PATIENT_VARS + ARCHETYPE_PROFILE_VARS + ARCHETYPE_COUNT_VARS
)
"""Every variable the archetype comparison form accepts at load."""

ARCHETYPE_STAY_KINDS: frozenset[str] = frozenset({"home_medication", "history", "stay_count"})
"""The kinds of archetype-modifier condition the patient record decides at admission (Issues #4554, #4641): a home
medication, a history name and a comparison on the number of earlier stays. Their expected share per disease is in
``reference_data/archetype_modifier_prevalence.yaml``, keyed by the condition text, and the archetype selection
centres their effect on it, so the archetype mix of the disease is the authored one."""


def _earlier_stays(patient: Any, admission_date: date | None, *, dated: bool) -> list[Any]:
    """The person's earlier stays on ``visit_ledger.hospitalizations``. ``dated``: those discharged on or before
    ``admission_date`` (none when the day is not given); otherwise every stay the ledger holds, which is what a
    vocabulary read at a moment when no stay is in progress needs (the severity draw of an onset, a complication
    draw of the stay in progress: the stay is added when it ends)."""
    ledger = getattr(patient, "visit_ledger", None)
    stays = getattr(ledger, "hospitalizations", None) or []
    if not dated:
        return list(stays)
    if admission_date is None:
        return []
    if isinstance(admission_date, datetime):  # a date-time does not compare with the date of a stay
        admission_date = admission_date.date()
    return [h for h in stays if h.discharge_date <= admission_date]


def _stay_matches(stay: Any, spec: StayHistorySpec) -> bool:
    if spec.stay_disease_ids and stay.disease_id not in spec.stay_disease_ids:
        return False
    if spec.stay_discharge_icd_prefixes and not any(
        str(code).startswith(tuple(spec.stay_discharge_icd_prefixes)) for code in stay.discharge_diagnoses
    ):
        return False
    return not spec.stay_icu or bool(stay.icu_transferred)


def _has_stay_source(spec: StayHistorySpec) -> bool:
    return bool(spec.stay_disease_ids or spec.stay_discharge_icd_prefixes or spec.stay_icu)


def _chronic_stage_of(patient: Any, icd_prefix: str) -> str:
    """The stage text of the chronic condition ``icd_prefix``: ``ChronicCondition.stage`` of an encounter profile,
    else (a person record, whose problem list is code strings) the latest stage the longitudinal history holds."""
    for c in getattr(patient, "chronic_conditions", None) or []:
        stage = getattr(c, "stage", "")
        if stage and str(getattr(c, "code", "") or "").startswith(icd_prefix):
            return str(stage)
    for snap in reversed(getattr(patient, "longitudinal_history", None) or []):
        stage = snap.chronic_stages.get(icd_prefix)
        if stage:
            return str(stage)
    return ""


def _alternative_holds(spec: HistoryConditionSpec, patient: Any, stays: list[Any]) -> bool:
    chronic = getattr(patient, "chronic_conditions", None) or []
    if spec.chronic_icd_prefixes and not has_icd_prefix(chronic, tuple(spec.chronic_icd_prefixes)):
        return False
    stage = spec.chronic_stage
    if stage is not None and (
        not has_icd_prefix(chronic, stage.icd_prefix) or _chronic_stage_of(patient, stage.icd_prefix) != stage.stage
    ):
        return False
    return not _has_stay_source(spec) or any(_stay_matches(h, spec) for h in stays)


def _specs(name: str) -> list[HistoryConditionSpec]:
    spec = _load_history_conditions().names[name]
    return spec if isinstance(spec, list) else [spec]


def _history_holds(name: str, patient: Any, stays: list[Any]) -> bool:
    return any(_alternative_holds(spec, patient, stays) for spec in _specs(name))


def _history_condition(name: str) -> Callable[[ArchetypeFacts], bool]:
    return lambda f: _history_holds(name, f.patient, _earlier_stays(f.patient, f.admission_date, dated=True))


def person_history_condition(name: str) -> Callable[[Any], bool]:
    """The history name read from a patient or person record when no stay is in progress (the severity-modifier
    and complication risk-factor vocabularies, Issue #4676)."""
    return lambda patient: _history_holds(name, patient, _earlier_stays(patient, None, dated=False))


HISTORY = "history"
"""Kind of a name read from the problem list or the person's earlier stays (Issues #4641, #4676)."""

STAY_COUNT = "stay_count"
"""Kind of a comparison on the number of the person's earlier stays of a disease (Issues #4641, #4676)."""

HISTORY_KINDS: frozenset[str] = frozenset({HISTORY, STAY_COUNT})
"""The kinds of condition that read the person's history: the draws they change are centred on the measured share
(archetype selection, severity draw, complication draw)."""


def _count_stays(var: str, patient: Any, admission_date: date | None, *, dated: bool) -> float:
    spec = _load_history_conditions().counts[var]
    return float(sum(_stay_matches(h, spec) for h in _earlier_stays(patient, admission_date, dated=dated)))


def person_count_comparison(name: str) -> Callable[[Any], bool] | None:
    """Resolve an archetype-modifier condition written as a comparison of a count of the person's
    stays (for example hospitalizations in the history) with a number. Returns a test on a patient,
    or None when the name is not such a comparison.
    """
    c = parse_comparison(name, allowed_vars=ARCHETYPE_COMPARISON_VARS, allowed_ops=ARCHETYPE_COMPARISON_OPS)
    if c is None or c.var not in ARCHETYPE_COUNT_VARS:
        return None
    var, op, value = c
    return lambda patient: compare(op, _count_stays(var, patient, None, dated=False), value)


PersonEvaluate = Callable[[Any], bool]


def person_age_comparison(name: str) -> PersonEvaluate | None:
    """The test of ``age <op> <number>`` on a person or patient record (whole years; False when the record has
    no age), or None when ``name`` is not that form."""
    c = parse_comparison(name, allowed_vars="age", allowed_ops=PERSON_AGE_COMPARISON_OPS)
    if c is None:
        return None
    _var, op, value = c

    def holds(person: Any) -> bool:
        age = getattr(person, "age", None)
        return age is not None and compare(op, float(int(age)), value)

    return holds


SEVERITY_PLANNED_COMPARISON_VARS: frozenset[str] = frozenset({"gcs", "apache_ii", "symptom_duration_hours"})
"""Variables a severity modifier may compare with a number although the person record does not hold them yet:
the Glasgow Coma Scale at presentation, the APACHE II score, and the hours of symptoms before presentation. Such a
comparison (``gcs < 8``) is ``planned``: accepted at load, always False."""


def _planned_severity_comparison(name: str) -> PersonEvaluate | None:
    c = parse_comparison(name, allowed_vars="[a-z_][a-z0-9_]*", allowed_ops=PERSON_AGE_COMPARISON_OPS)
    return (lambda _person: False) if c is not None and c.var in SEVERITY_PLANNED_COMPARISON_VARS else None


def build_severity_modifier_registry() -> PredicateRegistry[Any]:
    """The severity-modifier vocabulary in resolution order (facts: one person record)."""
    registry: PredicateRegistry[Any] = PredicateRegistry("severity modifiers")
    thresholds = load_condition_thresholds()
    many = thresholds.multiple_comorbidities_from
    registry.add_family("age <op> <number>", "age", person_age_comparison)
    # The condition names of the declared person attributes (obesity, smoking_current, ...), one step per
    # attribute whose kind is the attribute id.
    for attribute_id, evaluators in attribute_condition_evaluators(thresholds).items():
        registry.add_names(attribute_id, list(evaluators), evaluators.__getitem__)
    registry.add_names(
        "comorbidity_count",
        ["multiple_comorbidities"],
        lambda _n: lambda person: len(getattr(person, "chronic_conditions", []) or []) >= many,
    )
    registry.add_names("patient_condition", PATIENT_CONDITIONS, lambda n: lambda person: has_condition(person, n))
    registry.add_names(HISTORY, ARCHETYPE_HISTORY_NAMES, person_history_condition)
    registry.add_family("<earlier-stay count> <op> <number>", STAY_COUNT, person_count_comparison)
    registry.add_names(PLANNED, RESERVED_INTRINSIC_CONDITIONS, lambda _n: lambda _person: False)
    registry.add_family("<planned variable> <op> <number>", PLANNED, _planned_severity_comparison)
    return registry


SEVERITY_MODIFIER_PREDICATES: PredicateRegistry[Any] = build_severity_modifier_registry()
"""Every severity-modifier name, in resolution order (Issue #4489)."""

PERSON_CONDITIONS: frozenset[str] = frozenset(
    name
    for name in SEVERITY_MODIFIER_PREDICATES.exact_names()
    if name not in RESERVED_INTRINSIC_CONDITIONS and name not in ARCHETYPE_HISTORY_NAMES
)
"""The patient-level names that evaluate on a person record (the non-planned severity-modifier names, less the
history names, which the archetype and risk-factor vocabularies read with their own facts)."""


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


def _count_comparison(name: str) -> Callable[[ArchetypeFacts], bool] | None:
    return _archetype_comparison(
        ARCHETYPE_COUNT_VARS,
        lambda f, var: _count_stays(var, f.patient, f.admission_date, dated=True),
    )(name)


def _has_home_anticoagulant(f: ArchetypeFacts) -> bool:
    """The patient's home medications include an oral anticoagulant."""
    return any(
        medication_matches(str(getattr(m, "drug_name", "") or ""), (), HOME_ANTICOAGULANT_CLASSES)
        for m in getattr(f.patient, "current_medications", None) or []
    )


class ArchetypeModifierPrevalence(BaseModel):
    """Schema of ``reference_data/archetype_modifier_prevalence.yaml``: disease -> condition -> share.

    A share given per country is a map of country code to share."""

    model_config = ConfigDict(extra="forbid")
    prevalence: dict[str, dict[str, float | dict[str, float]]]


@cache
def _load_prevalence() -> ArchetypeModifierPrevalence:
    return ArchetypeModifierPrevalence.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "archetype_modifier_prevalence.yaml")
    )


def archetype_modifier_prevalence(disease_id: str, country: str) -> dict[str, float]:
    """The share of the admitted patients of ``disease_id`` in ``country`` for whom each stay-decided
    archetype-modifier condition holds (an empty dict when the disease has none). A country that a per-country
    share does not list has no such patient: share 0."""
    shares = _load_prevalence().prevalence.get(disease_id, {})
    return {c: s.get(country.upper(), 0.0) if isinstance(s, dict) else s for c, s in shares.items()}


class SeverityModifierExpectation(BaseModel):
    """Schema of ``reference_data/severity_modifier_expectation.yaml``: disease -> severity category -> factor."""

    model_config = ConfigDict(extra="forbid")
    expected_multiplier: dict[str, dict[str, float]]


@cache
def _load_severity_expectation() -> SeverityModifierExpectation:
    return SeverityModifierExpectation.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "severity_modifier_expectation.yaml")
    )


def expected_severity_multiplier(disease_id: str) -> dict[str, float]:
    """Per severity category, the mean over the draws of ``disease_id`` of the product of the category multipliers
    of the history-kind modifiers (:data:`HISTORY_KINDS`) that hold (an empty dict when the disease has none); the
    severity draw divides the weight of the category by it, so a history does not move the severity mix of the
    disease (Issue #4676)."""
    return dict(_load_severity_expectation().expected_multiplier.get(disease_id, {}))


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
    registry.add_family("<earlier-stay count> <op> <number>", STAY_COUNT, _count_comparison)
    registry.add_names("person", PERSON_CONDITIONS, lambda n: lambda f: evaluate_person_condition(n, f.patient))
    registry.add_names("home_medication", ["anticoagulant_use"], lambda _n: _has_home_anticoagulant)
    registry.add_names(HISTORY, ARCHETYPE_HISTORY_NAMES, _history_condition)
    return registry


ARCHETYPE_MODIFIER_PREDICATES: PredicateRegistry[ArchetypeFacts] = build_archetype_modifier_registry()
"""Every archetype-modifier name, in resolution order (Issue #4489)."""
