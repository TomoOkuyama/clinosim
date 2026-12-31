"""Risk factors of a decision point: a YAML list that says which people a rate or a weight is multiplied
for, and by how much. A clinician adds a line to the list; no code changes. It decides which people fall
ill, and so who appears in the generated data.

An entry has one of two forms (``docs/design-guides/decision-points-spec.md`` section 3):

- ``{condition: <name>, multiplier: <number>}``: the multiplier applies to a person the condition holds
  for. The name is one of the person vocabulary (``modifier_conditions.SEVERITY_MODIFIER_PREDICATES``:
  ``copd``, ``age >= 75``, ``obesity``, ``prior_stroke``, an ICD-10 code of the problem list such as
  ``E11.9``); a name that is not evaluated yet (``planned``) or unknown stops the load.
- ``{by: <attribute>, multipliers: {<level>: <number>}, otherwise: <number>}``: one multiplier by the
  level of an attribute that has exactly one level per person (:data:`PERSON_CATEGORIES`); a level the
  table does not list takes ``otherwise`` (1.0 when absent).

Both forms may carry ``source``, the publication the number was read from; an empty source says that
none is stated. The multipliers of a list are applied in the order written.

This module holds the mechanism only. A decision point compiles its list with
:func:`compile_risk_factors`, naming itself (``decision_points.DECISION_POINTS``), and applies it per
person. See Issue #5361.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from clinosim.fired_counters import count
from clinosim.modules.clinical_course.decision_points import RISK_FACTORS, decision_point
from clinosim.modules.clinical_course.modifier_conditions import SEVERITY_MODIFIER_PREDICATES
from clinosim.modules.clinical_course.predicates import PLANNED, Predicate, retired_name_hint

__all__ = [
    "PERSON_CATEGORIES",
    "RiskFactor",
    "RiskFactors",
    "compile_risk_factors",
    "resolve_person_risk_condition",
]

PERSON_CATEGORIES: dict[str, Callable[[Any], str]] = {
    "occupation": lambda person: str(getattr(person, "occupation", "") or ""),
    "smoking_status": lambda person: str(getattr(person, "smoking_status", "") or ""),
}
"""The attributes a ``by`` entry may name, each with how the level of a person is read. An attribute here
has exactly one level per person at a time."""


def resolve_person_risk_condition(name: str) -> Predicate[Any] | None:
    """The predicate of a risk-factor condition on a person record: a name of the person vocabulary that
    is evaluated. None for an unknown name and for a ``planned`` one, which would never hold."""
    predicate = SEVERITY_MODIFIER_PREDICATES.resolve(name)
    return None if predicate is None or predicate.kind == PLANNED else predicate


class RiskFactor(BaseModel):
    """One entry of a ``risk_factors`` list (either form; see the module text)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    condition: str | None = None
    multiplier: float | None = Field(default=None, ge=0.0)
    by: str | None = None
    multipliers: dict[str, float] | None = None
    otherwise: float | None = Field(default=None, ge=0.0)
    source: str = ""

    @model_validator(mode="after")
    def _one_form(self) -> RiskFactor:
        if (self.condition is None) == (self.by is None):
            raise ValueError("write either 'condition' with 'multiplier', or 'by' with 'multipliers'")
        if self.condition is not None:
            if self.multiplier is None or self.multipliers is not None or self.otherwise is not None:
                raise ValueError("a 'condition' entry takes 'multiplier' (and no 'multipliers' / 'otherwise')")
            return self
        if self.multiplier is not None or not self.multipliers:
            raise ValueError("a 'by' entry takes a non-empty 'multipliers' table (and no 'multiplier')")
        if self.by not in PERSON_CATEGORIES:
            raise ValueError(f"by {self.by!r} is not one of {sorted(PERSON_CATEGORIES)}")
        if any(value < 0.0 for value in self.multipliers.values()):
            raise ValueError("a multiplier is not negative")
        return self


class RiskFactors:
    """The compiled ``risk_factors`` list of one place of a decision point (one disease of the incidence
    table), applied to a value per person."""

    def __init__(
        self,
        point: str,
        entries: Iterable[RiskFactor],
        resolve: Callable[[str], Predicate[Any] | None] | None = None,
    ) -> None:
        resolve = resolve or resolve_person_risk_condition
        self.point = point
        self.entries: tuple[RiskFactor, ...] = tuple(entries)
        steps: list[tuple[str, str, str, Callable[[Any], Any], Mapping[str, float], float]] = []
        for entry in self.entries:
            if entry.condition is not None:
                predicate = resolve(entry.condition)
                if predicate is None or entry.multiplier is None:  # compile_risk_factors has checked both
                    raise ValueError(f"risk factor {entry.condition!r} cannot be evaluated")
                counter = f"{point}.risk_factor.{predicate.kind}"
                steps.append((counter, counter + ".holds", entry.condition, predicate.evaluate, {}, entry.multiplier))
            elif entry.by is not None and entry.multipliers is not None:
                otherwise = 1.0 if entry.otherwise is None else entry.otherwise
                counter = f"{point}.risk_factor.by_{entry.by}.listed"
                steps.append(("", counter, entry.by, PERSON_CATEGORIES[entry.by], entry.multipliers, otherwise))
        self._steps = tuple(steps)

    def __bool__(self) -> bool:
        return bool(self._steps)

    def apply(self, value: float, person: Any, holds: dict[str, bool]) -> float:
        """``value`` times the multiplier of every entry that applies to ``person``, in the order written.

        ``holds`` keeps what each condition evaluated to for this person, so a condition several lists
        name is evaluated once; the caller passes one dict per person and moment.
        """
        for evaluated, applies, key, read, table, number in self._steps:
            if evaluated:
                held = holds.get(key)
                if held is None:
                    held = holds[key] = bool(read(person))
                    count(evaluated)
                    if held:
                        count(applies)
                if held:
                    value *= number
            else:
                listed = table.get(read(person))
                if listed is None:
                    value *= number
                else:
                    count(applies)
                    value *= listed
        return value


def compile_risk_factors(
    point: str,
    entries: Any,
    where: str,
    *,
    levels: Mapping[str, Iterable[str]] | None = None,
    resolve: Callable[[str], Predicate[Any] | None] | None = None,
) -> RiskFactors:
    """The checked ``risk_factors`` list written at ``where`` (a file and key path, used in the error) for
    the decision point ``point``.

    ``levels`` gives, per attribute, the levels a ``by`` table may list; a level outside them stops the
    load. An attribute without an entry in ``levels`` is not checked.

    ``resolve`` gives the predicate of a condition name on the facts of the decision point, or None for a
    name it does not evaluate. The default is the person vocabulary (:func:`resolve_person_risk_condition`);
    a decision point whose facts hold more than a person record passes its own, which adds its forms.
    """
    resolve = resolve or resolve_person_risk_condition
    spec = decision_point(point)
    if spec.reads != RISK_FACTORS:
        raise ValueError(f"decision point {point!r} does not read a risk_factors list ({spec.reads})")
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise ValueError(f"{where}: a list of risk factors is expected, got {type(entries).__name__}")
    compiled: list[RiskFactor] = []
    for i, raw in enumerate(entries):
        try:
            entry = RiskFactor.model_validate(raw)
        except ValidationError as exc:
            detail = "; ".join(str(err.get("msg", "")).removeprefix("Value error, ") for err in exc.errors())
            raise ValueError(f"{where}[{i}]: {detail}") from exc
        if entry.condition is not None and resolve(entry.condition) is None:
            planned = SEVERITY_MODIFIER_PREDICATES.resolve(entry.condition) is not None
            why = (
                "is not evaluated yet (planned), so it would never hold"
                if planned
                else f"is not a condition {point} evaluates" + retired_name_hint(entry.condition)
            )
            raise ValueError(f"{where}[{i}]: condition {entry.condition!r} {why}")
        allowed = None if entry.by is None or levels is None else levels.get(entry.by)
        if allowed is not None and entry.multipliers is not None:
            unknown = sorted(set(entry.multipliers) - set(allowed))
            if unknown:
                raise ValueError(f"{where}[{i}].multipliers: {unknown} are not levels of {entry.by!r}")
        compiled.append(entry)
    return RiskFactors(point, compiled, resolve)
