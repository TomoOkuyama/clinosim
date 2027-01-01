"""Event one-shot ICD-onset pattern.

Third pattern of the longitudinal engine (§4.2.3 of the spec). An
event attribute fires at most once per patient (``one_shot: true``,
the default) and emits an ICD onto
``YearSnapshot.new_complications`` + ``person.chronic_conditions``
through the engine dispatch. Rate = ``base_annual_rate`` times the
multiplier of every line of ``risk_factors`` that holds, clamped to
``[0.0, 1.0]``.

A risk factor names a condition of the person in the year of the draw
(``docs/design-guides/decision-points-spec.md`` section 3): a name of
the person vocabulary (``diabetes``, ``heart_failure``, ``age >= 75``)
or a comparison on a latent value of the same year (``hba1c > 9.0``;
the engine fills ``context["continuous"]`` before it dispatches an
event, so the same-year AR(1) latents are visible). A comparison on a
latent the person does not have does not hold — not an error, not a
zero multiplier — so a person without diabetes falls through to the
base rate of a file with an HbA1c line.

Spec: docs/superpowers/specs/2026-10-20-longitudinal-state-evolution-design.md §4.2.3
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, NamedTuple

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from clinosim.modules.clinical_course.person_attributes import load_person_attributes, person_attribute
from clinosim.modules.clinical_course.predicates import Predicate, compare, parse_comparison
from clinosim.modules.clinical_course.risk_factors import (
    RiskFactor,
    RiskFactors,
    compile_risk_factors,
    resolve_person_risk_condition,
)

CHRONIC_ONSET = "chronic_onset"
"""Name of this decision point (``clinical_course.decision_points.DECISION_POINTS``)."""

LATENT_COMPARISON = "latent_comparison"
"""Kind of a risk-factor condition that compares a latent value of the year (``hba1c > 9.0``)."""

LATENT_COMPARISON_OPS: tuple[str, ...] = ("<=", ">=", "<", ">")
"""Operators of the comparison on a latent value."""

_LATENT_NAME = r"[a-z][a-z0-9_]*"


class EventResult(NamedTuple):
    """Outcome of one event step. ``fired=False`` leaves med/complication lists empty."""

    fired: bool
    emits_icd: str
    med_additions: list[str]
    med_removals: list[str]


def _chronic_codes(chronic: Any) -> set[str]:
    """Normalise a chronic-conditions container to a set of ICD code
    strings. Accepts either bare ``str`` entries (the shape
    ``PersonRecord.chronic_conditions`` carries) or ``ChronicCondition``-
    shaped objects with a ``.code`` attribute (the shape
    ``PatientProfile.chronic_conditions`` carries). Issue #1757: the
    one_shot dedup and the risk-factor conditions must
    accept both shapes so that a caller passing the Patient-side view by
    mistake, or a mixed list, cannot silently bypass the self-ICD guard.
    """
    out: set[str] = set()
    for entry in chronic or ():
        if entry is None:
            continue
        code = getattr(entry, "code", None)
        if code:
            out.add(str(code))
        else:
            out.add(str(entry))
    return out


class OnsetFacts:
    """What a risk factor of this decision point is evaluated on: the person in the year of the draw.

    ``age`` is the age in that year, ``chronic_conditions`` the problem list as plain codes and
    ``continuous`` the latent values of the year; any other attribute (``bmi``, ``smoking_status``, ...) is
    read from the person record when the caller gave one.
    """

    __slots__ = ("_person", "age", "chronic_conditions", "continuous")

    def __init__(self, context: dict[str, Any]) -> None:
        self._person = context.get("person")
        self.continuous: dict[str, Any] = context.get("continuous") or {}
        self.chronic_conditions: list[str] = sorted(_chronic_codes(context.get("chronic_conditions")))
        if "age" in context:
            self.age = context["age"]

    def __getattr__(self, name: str) -> Any:
        # Reached only for an attribute this object does not hold itself.
        return getattr(self._person, name)


def latent_of(condition: str) -> str | None:
    """The latent a risk-factor condition compares (``"hba1c > 9.0"`` gives ``"hba1c"``), or None when the
    condition is a name of the person vocabulary or not a comparison."""
    if resolve_person_risk_condition(condition) is not None:
        return None
    comparison = parse_comparison(condition, allowed_vars=_LATENT_NAME, allowed_ops=LATENT_COMPARISON_OPS)
    return None if comparison is None else comparison.var


def resolve_onset_condition(name: str) -> Predicate[Any] | None:
    """The predicate of a risk-factor condition of this decision point: a name of the person vocabulary,
    or a comparison on a latent value of the year. The loader checks that the latent exists
    (``longitudinal.loader.load_attribute_specs``)."""
    predicate = resolve_person_risk_condition(name)
    if predicate is not None:
        return predicate
    comparison = parse_comparison(name, allowed_vars=_LATENT_NAME, allowed_ops=LATENT_COMPARISON_OPS)
    if comparison is None:
        return None
    latent, op, limit = comparison

    def holds(facts: Any) -> bool:
        value = facts.continuous.get(latent)
        return value is not None and compare(op, float(value), limit)

    return Predicate(name, LATENT_COMPARISON, holds)


class AgeBandRate(BaseModel):
    """One per-age-band Bernoulli rate.

    Used by events whose base annual rate varies by age — e.g. chronic
    onset incidence that climbs from ``[18, 44]: 0.001`` to
    ``[65, 120]: 0.015``. The band is inclusive at both ends; age
    outside every band yields rate 0 (no fire).
    """

    model_config = ConfigDict(extra="forbid")

    min_age: int = Field(..., ge=0)
    max_age: int = Field(..., ge=0)
    rate: float = Field(..., ge=0.0, le=1.0)

    def model_post_init(self, _ctx: Any) -> None:
        if self.max_age < self.min_age:
            raise ValueError(f"AgeBandRate: max_age {self.max_age} < min_age {self.min_age}")


class LatentEffect(BaseModel):
    """The change a fired treatment event makes to an AR(1) latent in the
    years after it (Issue #4550): ``delta`` is added to the latent the year
    after the event and to its mean-reversion target from then on, so the
    effect persists while the drug is taken."""

    model_config = ConfigDict(extra="forbid")

    latent: str
    delta: float


class EventSpec(BaseModel):
    """Parameters for a one-shot ICD-onset or med-emitting event attribute.

    #1754 added ``removes_meds``: a parallel list of drug names that are
    retracted from ``person.current_medications`` when the event fires.
    Used by substitution events (statin-intensity switch, pregnancy HTN
    swap, etc.) so a therapeutic substitution does not stack with the
    baseline agent. Empty by default — purely additive events (new ICD
    with its own base regimen, PRN rescue, …) remain unchanged.
    """

    model_config = ConfigDict(extra="forbid")

    event_name: str
    emits_icd: str
    emits_meds: list[str] = Field(default_factory=list)
    removes_meds: list[str] = Field(default_factory=list)
    fire_marker: str = ""
    base_annual_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    base_rate_by_age_band: list[AgeBandRate] = Field(default_factory=list)
    # Issue #5361: the conditions that multiply the rate, in the order written
    # (docs/design-guides/decision-points-spec.md section 3).
    risk_factors: list[RiskFactor] = Field(default_factory=list)
    one_shot: bool = True
    # Issue #4550: the effect of the event's drug on an AR(1) latent.
    latent_effect: LatentEffect | None = None
    # None while a line still names a country table (``multipliers_from``): ``of_country`` compiles the list.
    _risk_factors: RiskFactors | None = PrivateAttr(default=None)

    def model_post_init(self, _ctx: Any) -> None:
        """Check after loading that the event emits a diagnosis or a medication, and that every drug
        it adds or removes is a known catalog drug (stored under its catalog English name); an
        unknown drug fails at load.
        """
        if self.emits_icd == "" and not self.emits_meds:
            raise ValueError(f"EventSpec {self.event_name!r}: emits_icd and emits_meds cannot both be empty")
        where = f"longitudinal event {self.event_name}: risk_factors"
        # Checked here without a country (a line that names a country table is left out of this compilation).
        checked = self._compiled(lambda key: {})
        self._risk_factors = None if self.has_country_multipliers else checked
        for entry in self.risk_factors:
            if entry.multipliers_from is not None and not self.emits_icd:
                raise ValueError(f"{where}: 'multipliers_from' needs emits_icd, the code the country table lists")
            if entry.condition is not None and entry.keeps_overall_rate:
                raise ValueError(
                    f"{where}: 'keeps_overall_rate' is read on a 'by' line only; the yearly onset divides by the "
                    f"multiplier expected from the country's table of the attribute"
                )
            if entry.by is not None and person_attribute(entry.by).distribution.form != "by_sex":
                raise ValueError(f"{where}: by {entry.by!r} is not read here; the attribute has no table by sex")
        # Issue #2292: drugs are referenced by catalog drug_id and stored as
        # the catalog English name, which is what HomeMedication.drug_name
        # carries; an unknown drug fails here, at load.
        from clinosim.codes.drugs import find_drug

        for field_name in ("emits_meds", "removes_meds"):
            names: list[str] = []
            for ref in getattr(self, field_name):
                rec = find_drug(ref)
                if rec is None:
                    raise ValueError(f"EventSpec {self.event_name!r}: {field_name} {ref!r} is not in the drug catalog")
                names.append(rec.names.get("en", "") or ref)
            setattr(self, field_name, names)
        # base_annual_rate=0.0 with no band is a legitimate "zero-fire"
        # shape (e.g. a med-emitting event parked at 0 for activation-sampling
        # purposes). The resolution precedence is: band + age-in-context first,
        # then scalar base_annual_rate.

    def _compiled(self, multipliers_of: Callable[[str], Mapping[str, float]]) -> RiskFactors:
        return compile_risk_factors(
            CHRONIC_ONSET,
            self.risk_factors,
            f"longitudinal event {self.event_name}: risk_factors",
            levels={attribute.id: attribute.levels for attribute in load_person_attributes().values()},
            resolve=resolve_onset_condition,
            multipliers_of=multipliers_of,
        )

    @property
    def has_country_multipliers(self) -> bool:
        """True when a line takes its multipliers from a table of the country (``multipliers_from``)."""
        return any(entry.multipliers_from is not None for entry in self.risk_factors)

    def of_country(self, multipliers_of: Callable[[str, str], Mapping[str, float]]) -> EventSpec:
        """This event with the lines that name a country table compiled for one country:
        ``multipliers_of(key, code)`` gives the multiplier of each level for ``code`` in the country's table at
        ``key`` (``risk_factors.country_multipliers``). The event itself when no line names a table."""
        if not self.has_country_multipliers:
            return self
        body = self.model_copy()
        body._risk_factors = self._compiled(lambda key: multipliers_of(key, self.emits_icd))
        return body

    def _country_risk_factors(self) -> RiskFactors:
        if self._risk_factors is None:
            raise ValueError(
                f"longitudinal event {self.event_name}: a risk factor takes its multipliers from the country "
                f"(multipliers_from); the event is drawn after 'of_country'"
            )
        return self._risk_factors

    def multiplied_rate(self, rate: float, facts: OnsetFacts) -> float:
        """``rate`` times the multiplier of every risk factor that holds on ``facts``, in the order written.

        Every condition is evaluated afresh: an earlier event of the same year may have added a code to
        the problem list.
        """
        return self._country_risk_factors().apply(rate, facts, {})

    def expected_multiplier(self, probabilities: Callable[[str], Mapping[str, float]] | None) -> float:
        """What the lines with ``keeps_overall_rate: true`` are expected to multiply the rate by for a person of
        the same country, sex and age (``probabilities(attribute)`` gives the probability of each level); 1.0
        when no line keeps the overall rate. The rate is divided by it, so the yearly onsets of the country
        stay where the base rate puts them."""
        risk_factors = self._country_risk_factors()
        if not risk_factors.has_rescaled_entries:
            return 1.0
        if probabilities is None:
            raise ValueError(
                f"longitudinal event {self.event_name}: a line keeps the overall rate, but the caller "
                f"gave no level probabilities"
            )
        return risk_factors.expected_rescaled_product(probabilities)

    def latents_read(self) -> set[str]:
        """The latents the risk factors of this event compare."""
        names = (latent_of(entry.condition) for entry in self.risk_factors if entry.condition)
        return {name for name in names if name is not None}


def step(
    person_chronic: list[str],
    prev_history: list,
    rng: np.random.Generator,
    spec: EventSpec,
    *,
    context: dict[str, Any] | None = None,
) -> EventResult:
    """Decide whether the event fires this year.

    ``person_chronic`` is the person's current ``chronic_conditions`` list.
    ``prev_history`` is the person's ``longitudinal_history`` prior to the
    current year (used to enforce ``one_shot`` against re-fires in a
    later year). ``context`` carries what the risk factors are evaluated on
    (:class:`OnsetFacts`): ``continuous`` (the latents of the year), ``age``,
    ``chronic_conditions`` and, from the engine, ``person``.
    """
    if spec.one_shot:
        # ICD-emitting event: dedup against chronic_conditions + prior new_complications.
        # Issue #1757: normalise via _chronic_codes so a ``ChronicCondition``-
        # shaped list element (``.code`` attribute) matches the bare-string
        # emits_icd — a plain ``in`` test would silently miss it.
        if spec.emits_icd:
            chronic_codes = _chronic_codes(person_chronic)
            if spec.emits_icd in chronic_codes:
                return EventResult(False, spec.emits_icd, [], [])
            for snap in prev_history or []:
                prior_complications = _chronic_codes(getattr(snap, "new_complications", []))
                if spec.emits_icd in prior_complications:
                    return EventResult(False, spec.emits_icd, [], [])
        # Med-emitting event: dedup against prior med_additions via fire_marker.
        if spec.fire_marker:
            for snap in prev_history or []:
                if spec.fire_marker in getattr(snap, "med_additions", []):
                    return EventResult(False, spec.emits_icd, [], [])
    rate = _resolve_base_rate(spec, context or {})
    rate = spec.multiplied_rate(rate, OnsetFacts(context or {}))
    expected = spec.expected_multiplier((context or {}).get("level_probabilities"))
    if expected > 0.0:
        rate /= expected
    rate = min(1.0, max(0.0, rate))
    fired = float(rng.random()) < rate
    if fired:
        return EventResult(True, spec.emits_icd, list(spec.emits_meds), list(spec.removes_meds))
    return EventResult(False, spec.emits_icd, [], [])


def _resolve_base_rate(spec: EventSpec, context: dict[str, Any]) -> float:
    """Pick the base annual rate for this event-year.

    When ``base_rate_by_age_band`` is populated AND ``context["age"]``
    is present, the band whose ``[min_age, max_age]`` includes the age
    wins; age outside every band yields 0 (no fire). Otherwise falls
    through to the scalar ``base_annual_rate`` for backwards compat.
    """
    if spec.base_rate_by_age_band and "age" in context:
        age = int(context["age"])
        for band in spec.base_rate_by_age_band:
            if band.min_age <= age <= band.max_age:
                return float(band.rate)
        return 0.0
    return float(spec.base_annual_rate)
