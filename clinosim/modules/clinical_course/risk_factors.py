"""Risk factors of a decision point: a YAML list that says which people a rate or a weight is multiplied
for, and by how much. A clinician adds a line to the list; no code changes. It decides which people fall
ill, and so who appears in the generated data.

An entry has one of two forms (``docs/design-guides/decision-points-spec.md`` section 3):

- ``{condition: <name>, multiplier: <number>}``: the multiplier applies to a person the condition holds
  for. The name is one of the person vocabulary (``modifier_conditions.SEVERITY_MODIFIER_PREDICATES``:
  ``copd``, ``age >= 75``, ``obesity``, ``prior_stroke``); a name that is not evaluated yet
  (``planned``) or unknown stops the load, and so does a bare ICD-10 code (``N18``: write ``ckd``). A
  decision point may add forms of its own (``compile_risk_factors(resolve=...)``).
- ``{by: <attribute>, multipliers: {<level>: <number>}, otherwise: <number>}``: one multiplier by the
  level of an attribute that has exactly one level per person (:data:`PERSON_CATEGORIES`); a level the
  table does not list takes ``otherwise`` (1.0 when absent). In place of the table, ``multipliers_from: <key>``
  names a table of the country file (``lifestyle_risk_multipliers.alcohol``): the numbers are then written
  once per country and the decision point reads them for its own code (:func:`country_multipliers`). Only a
  decision point that knows the country when it compiles the list reads this form.

Both forms may carry ``source``, the publication the number was read from; an empty source says that
none is stated. The multipliers of a list are applied in the order written.

Both forms may also carry ``keeps_overall_rate: true``: the line then moves risk between people and
leaves the overall rate where it was. The decision point divides by the mean product of such lines over
the people the rate was calibrated on, weighted by each person's rate without those lines
(:meth:`RiskFactors.rescaled_product`, :meth:`RiskFactors.unrescaled_product`); a decision point that
cannot do so rejects the key.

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
from clinosim.modules.clinical_course.person_attributes import attribute_level_readers
from clinosim.modules.clinical_course.predicates import PLANNED, Predicate, retired_name_hint

__all__ = [
    "PERSON_CATEGORIES",
    "RiskFactor",
    "RiskFactors",
    "compile_risk_factors",
    "country_multipliers",
    "resolve_person_risk_condition",
]

PERSON_CATEGORIES: dict[str, Callable[[Any], str]] = attribute_level_readers()
"""The attributes a ``by`` entry may name, each with how the level of a person is read: every declared person
attribute that has levels (``person_attributes.py``). Such an attribute has exactly one level per person at a time."""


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
    multipliers_from: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
    otherwise: float | None = Field(default=None, ge=0.0)
    source: str = ""
    keeps_overall_rate: bool = False

    @model_validator(mode="after")
    def _one_form(self) -> RiskFactor:
        if (self.condition is None) == (self.by is None):
            raise ValueError("write either 'condition' with 'multiplier', or 'by' with 'multipliers'")
        if self.condition is not None:
            by_keys = (self.multipliers, self.multipliers_from, self.otherwise)
            if self.multiplier is None or any(value is not None for value in by_keys):
                raise ValueError(
                    "a 'condition' entry takes 'multiplier' (and no 'multipliers' / 'multipliers_from' / 'otherwise')"
                )
            return self
        if self.multiplier is not None or bool(self.multipliers) == (self.multipliers_from is not None):
            raise ValueError(
                "a 'by' entry takes either a non-empty 'multipliers' table or 'multipliers_from' (and no 'multiplier')"
            )
        if self.by not in PERSON_CATEGORIES:
            raise ValueError(f"by {self.by!r} is not one of {sorted(PERSON_CATEGORIES)}")
        if any(value < 0.0 for value in (self.multipliers or {}).values()):
            raise ValueError("a multiplier is not negative")
        return self


def country_multipliers(demo: Mapping[str, Any], key: str, code: str) -> dict[str, float]:
    """The multiplier of each level for ``code`` in the table at ``key`` of a country's demographics (a dotted
    path such as ``lifestyle_risk_multipliers.alcohol``; the table is ``{<level>: {<code>: <number>}}``).

    A level that does not list the code is left out, and so is everything when the country has no such
    table: the country then says nothing about the code, and a line that reads the table does not apply.
    """
    node: Any = demo
    for part in key.split("."):
        node = node.get(part) if isinstance(node, Mapping) else None
    if not isinstance(node, Mapping):
        return {}
    return {
        str(level): float(of_level[code])
        for level, of_level in node.items()
        if isinstance(of_level, Mapping) and code in of_level
    }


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
        steps: list[tuple[str, str, str, Callable[[Any], Any], Mapping[str, float], float, bool]] = []
        for entry in self.entries:
            if entry.condition is not None:
                predicate = resolve(entry.condition)
                if predicate is None or entry.multiplier is None:  # compile_risk_factors has checked both
                    raise ValueError(f"risk factor {entry.condition!r} cannot be evaluated")
                counter = f"{point}.risk_factor.{predicate.kind}"
                steps.append(
                    (
                        counter,
                        counter + ".holds",
                        entry.condition,
                        predicate.evaluate,
                        {},
                        entry.multiplier,
                        entry.keeps_overall_rate,
                    )
                )
            elif entry.by is not None and entry.multipliers is None:
                raise ValueError(
                    f"{point}: 'by: {entry.by}' takes its multipliers from the country table "
                    f"{entry.multipliers_from!r}; the list is compiled for a country first"
                )
            elif entry.by is not None and entry.multipliers is not None:
                otherwise = 1.0 if entry.otherwise is None else entry.otherwise
                counter = f"{point}.risk_factor.by_{entry.by}.listed"
                steps.append(
                    (
                        "",
                        counter,
                        entry.by,
                        PERSON_CATEGORIES[entry.by],
                        entry.multipliers,
                        otherwise,
                        entry.keeps_overall_rate,
                    )
                )
        self._steps = tuple(steps)

    def __bool__(self) -> bool:
        return bool(self._steps)

    def apply(self, value: float, person: Any, holds: dict[str, bool]) -> float:
        """``value`` times the multiplier of every entry that applies to ``person``, in the order written.

        ``holds`` keeps what each condition evaluated to for this person, so a condition several lists
        name is evaluated once; the caller passes one dict per person and moment.
        """
        for evaluated, applies, key, read, table, number, _rescaled in self._steps:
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

    @property
    def has_rescaled_entries(self) -> bool:
        """True when a line of the list says ``keeps_overall_rate: true``."""
        return any(step[6] for step in self._steps)

    def rescaled_product(self, person: Any, holds: dict[str, bool]) -> float:
        """The product of the multipliers of the lines with ``keeps_overall_rate: true`` that apply to
        ``person`` (1.0 when none does). The decision point averages it over the people its rate was
        calibrated on, each weighted by the person's rate without these lines, and divides by the mean.
        Nothing is counted: the lines are counted when they are applied."""
        product = 1.0
        for evaluated, _applies, key, read, table, number, rescaled in self._steps:
            if not rescaled:
                continue
            if evaluated:
                held = holds.get(key)
                if held is None:
                    held = holds[key] = bool(read(person))
                if held:
                    product *= number
            else:
                product *= table.get(read(person), number)
        return product

    def unrescaled_product(self, person: Any, holds: dict[str, bool]) -> float:
        """The product of the multipliers of the lines without ``keeps_overall_rate`` that apply to
        ``person`` (1.0 when none does): the weight of the person in the mean the decision point divides
        by. Nothing is counted: the lines are counted when they are applied."""
        product = 1.0
        for evaluated, _applies, key, read, table, number, rescaled in self._steps:
            if rescaled:
                continue
            if evaluated:
                held = holds.get(key)
                if held is None:
                    held = holds[key] = bool(read(person))
                if held:
                    product *= number
            else:
                product *= table.get(read(person), number)
        return product

    def expected_rescaled_product(self, probabilities: Callable[[str], Mapping[str, float]]) -> float:
        """The product the lines with ``keeps_overall_rate: true`` are expected to multiply to, when
        ``probabilities(attribute)`` gives the probability of each level of the attribute a ``by`` line names
        (1.0 when no line keeps the overall rate).

        For a decision point that advances one person at a time and has no mean over the generated people:
        it divides the person's rate by this number. Only a ``by`` line can be expected this way; a
        ``condition`` line that keeps the overall rate raises.
        """
        expected = 1.0
        for evaluated, _applies, key, _read, table, number, rescaled in self._steps:
            if not rescaled:
                continue
            if evaluated:
                raise ValueError(f"{self.point}: the share of people with {key!r} is not known here")
            expected *= sum(share * table.get(level, number) for level, share in probabilities(key).items())
        return expected


def compile_risk_factors(
    point: str,
    entries: Any,
    where: str,
    *,
    levels: Mapping[str, Iterable[str]] | None = None,
    resolve: Callable[[str], Predicate[Any] | None] | None = None,
    multipliers_of: Callable[[str], Mapping[str, float]] | None = None,
) -> RiskFactors:
    """The checked ``risk_factors`` list written at ``where`` (a file and key path, used in the error) for
    the decision point ``point``.

    ``levels`` gives, per attribute, the levels a ``by`` table may list; a level outside them stops the
    load. An attribute without an entry in ``levels`` is not checked.

    ``resolve`` gives the predicate of a condition name on the facts of the decision point, or None for a
    name it does not evaluate. The default is the person vocabulary (:func:`resolve_person_risk_condition`);
    a decision point whose facts hold more than a person record passes its own, which adds its forms.

    ``multipliers_of`` gives the table by level a ``multipliers_from`` key stands for in the country the list is
    compiled for (:func:`country_multipliers` for the code of the place). A line whose table is empty there is
    left out: the country lists no number. Without ``multipliers_of`` a line with ``multipliers_from`` stops
    the load, because the decision point does not read country tables.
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
        if entry.multipliers_from is not None:
            if multipliers_of is None:
                raise ValueError(f"{where}[{i}]: 'multipliers_from' is not read at {point}; write 'multipliers'")
            table = dict(multipliers_of(entry.multipliers_from))
            if any(value < 0.0 for value in table.values()):
                raise ValueError(f"{where}[{i}]: {entry.multipliers_from}: a multiplier is not negative")
            entry = entry.model_copy(update={"multipliers": table})
        allowed = None if entry.by is None or levels is None else levels.get(entry.by)
        if allowed is not None and entry.multipliers is not None:
            unknown = sorted(set(entry.multipliers) - set(allowed))
            if unknown:
                key = entry.multipliers_from or "multipliers"
                raise ValueError(f"{where}[{i}].{key}: {unknown} are not levels of {entry.by!r}")
        if entry.multipliers_from is not None and not entry.multipliers:
            continue
        compiled.append(entry)
    return RiskFactors(point, compiled, resolve)
