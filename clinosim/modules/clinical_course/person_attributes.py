"""The declared attributes of a person: what each one is, how it is drawn, which condition names it gives
the disease files, and at which decision points it acts.

One YAML file per attribute, `reference_data/person_attributes/<id>.yaml`. The declaration is what the code
reads, not a description beside it: the condition names of an attribute are registered from it
(`modifier_conditions.build_severity_modifier_registry`), an attribute with levels becomes a name a `by`
table of `risk_factors` may use (:data:`risk_factors.PERSON_CATEGORIES`), the population module draws a
table by sex from it and reads the chronic code a level brings, and `clinosim check-attributes` verifies
that every decision point an attribute says it acts at really names it.

The owner of each part stays where it was: drawing in `population`, the yearly change in `longitudinal`,
export in `output`, evaluation here. This module only reads the declarations and imports nothing from
those modules. See `docs/design-guides/person-attributes-spec.md` and Issue #5362.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.decision_points import DECISION_POINTS

__all__ = [
    "AT_OR_ABOVE",
    "BELOW",
    "BY",
    "CATEGORY",
    "CONDITION",
    "NUMBER",
    "OWN_TABLE",
    "ActsOn",
    "AttributeCondition",
    "PersonAttribute",
    "attribute_condition_evaluators",
    "attribute_level_readers",
    "derived_icd_code",
    "distribution_table_of_sex",
    "level_probabilities",
    "load_person_attributes",
    "person_attribute",
]

_DIR = Path(__file__).parent / "reference_data" / "person_attributes"

CATEGORY = "category"
"""The attribute has one of a closed list of levels (`never` / `former` / `current`)."""

NUMBER = "number"
"""The attribute is a number with a unit (a body mass index)."""

CONDITION = "condition"
"""The attribute acts through a condition name written in a list of the decision point."""

BY = "by"
"""The attribute acts through a `by` table of a `risk_factors` list (one multiplier per level)."""

OWN_TABLE = "own_table"
"""The attribute acts through a table or weights of the decision point's own, read by the code in `read_in`."""

AT_OR_ABOVE = "at_or_above"
"""A number condition holds when the value is the threshold or more."""

BELOW = "below"
"""A number condition holds when the value is known (above 0) and below the threshold."""

_POINTS = frozenset(point.name for point in DECISION_POINTS)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Distribution(_Strict):
    """Where the numbers an attribute is drawn from are, and who draws.

    `form: by_sex` is a table `{M: {level: weight}, F: {...}}` under `key` of the country file `file`; the
    population module draws it without code of its own. `form: own_code` names the function that draws
    (`sampled_by`, `<module>:<function>`). `min_age` and `level_below_min_age`: a younger person gets that
    level and nothing is drawn. `fallback` is drawn when the country file has no table.
    """

    form: Literal["by_sex", "own_code"]
    file: str
    key: str
    varies_by: list[str] = Field(min_length=1)
    sampled_by: str = ""
    min_age: int | None = Field(default=None, ge=0)
    level_below_min_age: str = ""
    fallback: dict[str, float] = Field(default_factory=dict)
    note: str = ""

    @model_validator(mode="after")
    def _check_form(self) -> Distribution:
        if self.form == "own_code" and ":" not in self.sampled_by:
            raise ValueError("distribution.sampled_by: form own_code needs '<module>:<function>'")
        if self.form == "by_sex" and self.sampled_by:
            raise ValueError("distribution.sampled_by: a by_sex table is drawn without a function of its own")
        if (self.min_age is None) != (not self.level_below_min_age):
            raise ValueError("distribution: min_age and level_below_min_age are given together")
        return self


class ChangeOverTime(_Strict):
    """How the attribute changes after the population is created: `fixed` (it does not), `yearly` (a
    pattern of the longitudinal module, named in `written_at`) or `on_event` (set when something happens)."""

    kind: Literal["fixed", "yearly", "on_event"]
    written_at: str = ""
    description: str = Field(min_length=1)


class DerivedCondition(_Strict):
    """A chronic code a person of `level` carries on the problem list because of the attribute."""

    level: str
    icd_code: str = Field(min_length=1)


class AttributeCondition(_Strict):
    """A condition name the attribute gives the disease files: a level (`{name, level}`) or a limit on a
    number (`{name, threshold, holds_when}`, the threshold being a key of `condition_thresholds.yaml`)."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    level: str = ""
    threshold: str = ""
    holds_when: Literal["at_or_above", "below"] | None = None

    @model_validator(mode="after")
    def _check_one_form(self) -> AttributeCondition:
        if bool(self.level) == bool(self.threshold):
            raise ValueError(f"conditions: {self.name!r} needs either level or threshold")
        if bool(self.threshold) != (self.holds_when is not None):
            raise ValueError(f"conditions: {self.name!r}: threshold and holds_when are given together")
        return self


class ActsOn(_Strict):
    """One decision point the attribute acts at and through what (:data:`CONDITION`, :data:`BY` or
    :data:`OWN_TABLE` with the code file that reads the attribute there)."""

    decision_point: str
    through: Literal["condition", "by", "own_table"]
    read_in: str = ""
    description: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_point(self) -> ActsOn:
        if self.decision_point not in _POINTS:
            raise ValueError(f"acts_on: {self.decision_point!r} is not a decision point; one of {sorted(_POINTS)}")
        if (self.through == OWN_TABLE) != bool(self.read_in):
            raise ValueError(f"acts_on: {self.decision_point}: read_in is given for through own_table, and only then")
        return self


class EffectIndicator(_Strict):
    """A number `clinosim check-attributes --cohort` prints per level, and what a reader should see."""

    measure: Literal[
        "chronic_condition_share", "encounters_per_1000_patients", "severe_share", "facility_discharge_share"
    ]
    icd_code: str = ""
    description: str = Field(min_length=1)
    expected: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_code(self) -> EffectIndicator:
        if self.measure in ("chronic_condition_share", "encounters_per_1000_patients") and not self.icd_code:
            raise ValueError(f"effect_indicators: {self.measure} needs icd_code")
        return self


class PersonAttribute(_Strict):
    """The declaration of one attribute (the content of its YAML file)."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    description: str = Field(min_length=1)
    field: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    value_type: Literal["category", "number"]
    unit: str = ""
    levels: dict[str, str] = Field(default_factory=dict)
    distribution: Distribution
    change_over_time: ChangeOverTime
    derived_conditions: list[DerivedCondition] = Field(default_factory=list)
    conditions: list[AttributeCondition] = Field(default_factory=list)
    acts_on: list[ActsOn]
    exported_as: list[str] = Field(min_length=1)
    effect_indicators: list[EffectIndicator] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_whole(self) -> PersonAttribute:
        if not self.acts_on:
            raise ValueError("acts_on: empty; an attribute no decision point reads is drawn for nothing")
        if (self.value_type == CATEGORY) != bool(self.levels):
            raise ValueError("levels: given for value_type category, and only then")
        if self.value_type == NUMBER and not self.unit:
            raise ValueError("unit: a number needs its unit")
        named = [*(c.level for c in self.conditions if c.level), *(d.level for d in self.derived_conditions)]
        named += [self.distribution.level_below_min_age] if self.distribution.level_below_min_age else []
        named += list(self.distribution.fallback)
        unknown = sorted({level for level in named if level not in self.levels})
        if unknown:
            raise ValueError(f"levels: {unknown} not declared; one of {sorted(self.levels)}")
        if self.value_type == CATEGORY and any(c.threshold for c in self.conditions):
            raise ValueError("conditions: a threshold is for value_type number")
        if self.value_type == NUMBER and any(entry.through == BY for entry in self.acts_on):
            raise ValueError("acts_on: a 'by' table needs levels; a number acts through a condition")
        if self.distribution.form == "by_sex" and self.value_type != CATEGORY:
            raise ValueError("distribution.form: by_sex is a table of levels")
        return self

    def level_condition_name(self, level: str) -> str:
        """The condition name of `level` by the naming rule: `<id>_<level>`, the id without a final `_status`."""
        return f"{self.id.removesuffix('_status')}_{level}"


@cache
def load_person_attributes() -> dict[str, PersonAttribute]:
    """Every declared attribute by id, in the order of the ids. A fault stops the load naming the file."""
    attributes: dict[str, PersonAttribute] = {}
    names: dict[str, str] = {}
    for path in sorted(_DIR.glob("*.yaml")):
        try:
            attribute = PersonAttribute.model_validate(load_data_yaml(path))
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            raise ValueError(f"{path.name}: {where}: {first['msg']}") from None
        if attribute.id != path.stem:
            raise ValueError(f"{path.name}: id: {attribute.id!r} is not the file name")
        for condition in attribute.conditions:
            if condition.level and condition.name != attribute.level_condition_name(condition.level):
                expected = attribute.level_condition_name(condition.level)
                raise ValueError(f"{path.name}: conditions: {condition.name!r} is written {expected!r}")
            if condition.name in names:
                raise ValueError(f"{path.name}: conditions: {condition.name!r} is also in {names[condition.name]}")
            names[condition.name] = path.name
        attributes[attribute.id] = attribute
    return attributes


def person_attribute(attribute_id: str) -> PersonAttribute:
    """The declaration of `attribute_id`; `KeyError` naming the declared ids for an unknown one."""
    attributes = load_person_attributes()
    if attribute_id not in attributes:
        raise KeyError(f"no person attribute {attribute_id!r}; one of {sorted(attributes)}")
    return attributes[attribute_id]


def attribute_level_readers() -> dict[str, Callable[[Any], str]]:
    """How the level of a person is read, per attribute with levels (the names a `by` table may use)."""

    def reader(field: str) -> Callable[[Any], str]:
        return lambda person: str(getattr(person, field, "") or "")

    return {a.id: reader(a.field) for a in load_person_attributes().values() if a.value_type == CATEGORY}


def attribute_condition_evaluators(thresholds: Any) -> dict[str, dict[str, Callable[[Any], bool]]]:
    """The evaluator of every declared condition name on a person record, per attribute id.

    `thresholds` is the loaded `condition_thresholds.yaml`; a number condition names one of its keys.
    """

    def level_holds(field: str, level: str) -> Callable[[Any], bool]:
        return lambda person: str(getattr(person, field, "") or "") == level

    def number_holds(field: str, limit: float, holds_when: str) -> Callable[[Any], bool]:
        if holds_when == AT_OR_ABOVE:
            return lambda person: float(getattr(person, field, 0.0) or 0.0) >= limit
        return lambda person: 0 < float(getattr(person, field, 0.0) or 0.0) < limit

    evaluators: dict[str, dict[str, Callable[[Any], bool]]] = {}
    for attribute in load_person_attributes().values():
        of_attribute: dict[str, Callable[[Any], bool]] = {}
        for condition in attribute.conditions:
            if condition.level:
                of_attribute[condition.name] = level_holds(attribute.field, condition.level)
                continue
            if not hasattr(thresholds, condition.threshold):
                raise ValueError(
                    f"{attribute.id}.yaml: conditions: {condition.name}: threshold {condition.threshold!r} "
                    "is not a key of condition_thresholds.yaml"
                )
            limit = float(getattr(thresholds, condition.threshold))
            of_attribute[condition.name] = number_holds(attribute.field, limit, str(condition.holds_when))
        if of_attribute:
            evaluators[attribute.id] = of_attribute
    return evaluators


def derived_icd_code(attribute_id: str, level: str) -> str | None:
    """The chronic code a person of `level` carries because of the attribute, or None."""
    for derived in person_attribute(attribute_id).derived_conditions:
        if derived.level == level:
            return derived.icd_code
    return None


def distribution_table_of_sex(attribute: PersonAttribute, demo: Mapping[str, Any], sex: str) -> Mapping[str, Any]:
    """The country table of a by-sex attribute for `sex` (`distribution.key` of the declaration, a dotted
    path into the country's demographics); empty when the country has none."""
    node: Any = demo
    for part in attribute.distribution.key.split("."):
        node = (node.get(part) if isinstance(node, Mapping) else None) or {}
    return node.get("M" if sex == "M" else "F") or {}


def level_probabilities(attribute_id: str, demo: Mapping[str, Any], sex: str, age: int) -> dict[str, float]:
    """The probability of each level of a by-sex attribute for a person of `sex` and `age`, as the
    population draws it: the country table normalized, the fallback of the declaration without a table,
    and the `level_below_min_age` alone below the `min_age`.

    A decision point that keeps its overall rate without a mean over the generated people (the chronic
    prevalence, the yearly onset) divides by the multiplier expected under these probabilities.
    """
    attribute = person_attribute(attribute_id)
    distribution = attribute.distribution
    if distribution.form != "by_sex":
        raise ValueError(f"person attribute {attribute_id!r} is not drawn from a table by sex")
    if distribution.min_age is not None and age < distribution.min_age:
        return {level: 1.0 if level == distribution.level_below_min_age else 0.0 for level in attribute.levels}
    table = distribution_table_of_sex(attribute, demo, sex)
    total = sum(float(weight) for weight in table.values()) if table else 0.0
    if total <= 0:
        return dict(distribution.fallback)
    return {str(level): float(weight) / total for level, weight in table.items()}
