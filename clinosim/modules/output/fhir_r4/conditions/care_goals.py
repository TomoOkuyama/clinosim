"""Which treatment goals a patient with chronic conditions has, and how a visit meets them.

In plain terms: a clinic sets a goal for a chronic problem (an HbA1c below 7 %
for diabetes, a blood pressure below 130/80 mmHg for hypertension) and checks it
at each visit. This module holds the rules and the checks; it draws no random
number and only reads the CIF record it is given.

The rules are data (``reference_data/care_goals.yaml``, read through the typed
models below). The Goal builder (``goal.py``) and the CarePlan builder
(``encounters/care_plan.py``) both call this module, so a goal named in a care
plan is the goal the Goal resource states.

Public API: :func:`load_care_goals`, :func:`goals_for`, :func:`established_at`,
:func:`measurement`, :func:`check_target`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.codes import code_exists
from clinosim.codes.valuesets import concept_group, iter_chronic_codes
from clinosim.datafiles import data_metadata, load_validated_yaml

__all__ = [
    "CareGoalTable",
    "GoalRule",
    "GoalTarget",
    "Measurement",
    "check_target",
    "established_at",
    "goals_for",
    "load_care_goals",
    "measurement",
    "is_same_instant",
]

_DATA_FILE = Path(__file__).resolve().parents[1] / "reference_data" / "care_goals.yaml"

# ``basis`` of a goal that no guideline read supports (the YAML header explains it).
MODELLING_CHOICE = "modelling-choice"


class _Concept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system: Literal["loinc", "snomed-ct"]
    code: str

    @field_validator("code")
    @classmethod
    def _registered(cls, code: str, info: Any) -> str:
        system = info.data.get("system")
        if system and not code_exists(system, code, exact=True):
            raise ValueError(f"care_goals.yaml: {system} code {code!r} is not registered in codes/data/")
        return code


class _UpperLimit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float
    unit: str = Field(min_length=1)
    ucum: str = Field(min_length=1)


class _Observed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["lab", "vital"]
    key: str = Field(min_length=1)


class _Target(BaseModel):
    model_config = ConfigDict(extra="forbid")

    measure: _Concept
    label: dict[str, str]
    upper_limit: _UpperLimit | None = None
    desired_state: _Concept | None = None
    observed: _Observed | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> _Target:
        if (self.upper_limit is None) == (self.desired_state is None):
            raise ValueError("care_goals.yaml: a target has exactly one of upper_limit and desired_state")
        if "en" not in self.label:
            raise ValueError("care_goals.yaml: a target label needs an English text")
        if self.observed is not None and self.upper_limit is None:
            raise ValueError("care_goals.yaml: only an upper_limit target can name where it is observed")
        return self


class _Goal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    basis: str
    value_sets: list[str] = Field(min_length=1)
    excludes: list[str] = Field(default_factory=list)
    min_age: int = Field(ge=0)
    description: dict[str, str]
    monitoring: dict[str, str]
    targets: list[_Target] = Field(min_length=1)

    @field_validator("value_sets", "excludes")
    @classmethod
    def _known_groups(cls, names: list[str]) -> list[str]:
        for name in names:
            concept_group(name)  # KeyError names the group the file got wrong
        return names

    @model_validator(mode="after")
    def _english(self) -> _Goal:
        if "en" not in self.description or "en" not in self.monitoring:
            raise ValueError("care_goals.yaml: a goal's description and monitoring text need an English text")
        return self


class _CarePlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outpatient_condition_types: list[str] = Field(min_length=1)
    no_plan_dispositions: list[str]
    category: dict[Literal["outpatient", "discharge"], str]

    @field_validator("category")
    @classmethod
    def _both_kinds_registered(cls, category: dict[str, str]) -> dict[str, str]:
        if set(category) != {"outpatient", "discharge"}:
            raise ValueError("care_goals.yaml: care_plan.category needs an outpatient and a discharge code")
        for code in category.values():
            if not code_exists("snomed-ct", code, exact=True):
                raise ValueError(f"care_goals.yaml: SNOMED CT code {code!r} is not registered in codes/data/")
        return category


class _Table(BaseModel):
    model_config = ConfigDict(extra="forbid")

    care_plan: _CarePlan
    goals: dict[str, _Goal] = Field(min_length=1)


@dataclass(frozen=True)
class GoalTarget:
    """One measurable part of a goal."""

    measure_system: str
    measure_code: str
    label: Mapping[str, str]
    # ``upper_limit`` target: the value should stay below ``limit`` (``unit`` for
    # display, ``ucum`` for the FHIR Quantity); ``None`` for a ``desired_state``.
    limit: float | None
    unit: str
    ucum: str
    # ``desired_state`` target: the coded state to reach.
    state_system: str
    state_code: str
    # Where a visit's value is read from (``lab`` / ``vital`` / ``""``) and its name.
    observed_source: str
    observed_key: str


@dataclass(frozen=True)
class GoalRule:
    """A goal the patient has when the conditions of the rule hold."""

    key: str
    basis: str
    value_sets: tuple[str, ...]
    excludes: tuple[str, ...]
    min_age: int
    description: Mapping[str, str]
    monitoring: Mapping[str, str]
    targets: tuple[GoalTarget, ...]


@dataclass(frozen=True)
class CareGoalTable:
    """The loaded ``care_goals.yaml``."""

    rules: tuple[GoalRule, ...]
    outpatient_condition_types: frozenset[str]
    no_plan_dispositions: frozenset[str]
    # CarePlan.category SNOMED CT code by kind of plan (``outpatient`` / ``discharge``).
    category_codes: Mapping[str, str]


@dataclass(frozen=True)
class Measurement:
    """A value read from the record: the number, its unit, and when it was taken (ISO date)."""

    value: float
    unit: str
    date: str


def _target(model: _Target) -> GoalTarget:
    limit = model.upper_limit
    state = model.desired_state
    obs = model.observed
    return GoalTarget(
        measure_system=model.measure.system,
        measure_code=model.measure.code,
        label=dict(model.label),
        limit=limit.value if limit else None,
        unit=limit.unit if limit else "",
        ucum=limit.ucum if limit else "",
        state_system=state.system if state else "",
        state_code=state.code if state else "",
        observed_source=obs.source if obs else "",
        observed_key=obs.key if obs else "",
    )


@cache
def load_care_goals() -> CareGoalTable:
    """The care goals and care-plan settings of ``reference_data/care_goals.yaml``.

    Raises ``ValueError`` when a goal's ``basis`` is neither a ``metadata.sources``
    id nor ``modelling-choice``.
    """
    data = load_validated_yaml(_DATA_FILE, _Table)
    table = _Table.model_validate(data)
    source_ids = {str(s["id"]) for s in data_metadata(_DATA_FILE).get("sources", [])}
    rules: list[GoalRule] = []
    for key, goal in table.goals.items():
        if goal.basis != MODELLING_CHOICE and goal.basis not in source_ids:
            raise ValueError(
                f"care_goals.yaml: goal {key!r} cites basis {goal.basis!r}, which is not in metadata.sources"
            )
        rules.append(
            GoalRule(
                key=key,
                basis=goal.basis,
                value_sets=tuple(goal.value_sets),
                excludes=tuple(goal.excludes),
                min_age=goal.min_age,
                description=dict(goal.description),
                monitoring=dict(goal.monitoring),
                targets=tuple(_target(t) for t in goal.targets),
            )
        )
    return CareGoalTable(
        rules=tuple(rules),
        outpatient_condition_types=frozenset(table.care_plan.outpatient_condition_types),
        no_plan_dispositions=frozenset(table.care_plan.no_plan_dispositions),
        category_codes={str(k): v for k, v in table.care_plan.category.items()},
    )


def _holds(group: str, codes: Sequence[str]) -> bool:
    vs = concept_group(group)
    return any(vs.contains(c) for c in codes)


def goals_for(chronic: Iterable[Any] | None, age: float | None) -> list[GoalRule]:
    """The goals of a patient with these chronic conditions (codes, dicts or
    ``ChronicCondition`` objects), in the order of the YAML. A goal needs a
    condition of every ``value_sets`` group, none of an ``excludes`` group, and
    the patient at or above ``min_age`` (an unknown age passes: a record without
    an age is not read as a child)."""
    codes = iter_chronic_codes(chronic)
    if not codes:
        return []
    out: list[GoalRule] = []
    for rule in load_care_goals().rules:
        if age is not None and age < rule.min_age:
            continue
        if all(_holds(g, codes) for g in rule.value_sets) and not any(_holds(g, codes) for g in rule.excludes):
            out.append(rule)
    return out


def _parse(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def is_same_instant(a: str, b: str) -> bool:
    """True when two ISO timestamps (a trailing ``Z`` allowed) are the same moment."""
    first, second = _parse(a), _parse(b)
    return first is not None and second is not None and first == second


def established_at(rule: GoalRule, first_seen: Mapping[str, str]) -> str:
    """When the patient first had the goal: the latest, over the rule's
    ``value_sets``, of the earliest record start that carries a condition of the
    group (``first_seen`` is the per-code table of the export, Issues #3694,
    #3826). ``""`` when ``first_seen`` has no entry for a group."""
    starts: list[datetime] = []
    raw: dict[datetime, str] = {}
    for group in rule.value_sets:
        vs = concept_group(group)
        found = [(p, v) for k, v in first_seen.items() if k and vs.contains(k) and (p := _parse(v)) is not None]
        if not found:
            return ""
        earliest = min(found)
        starts.append(earliest[0])
        raw[earliest[0]] = earliest[1]
    return raw[max(starts)]


def measurement(record: Mapping[str, Any], source: str, key: str) -> Measurement | None:
    """The latest value of ``key`` among the record's laboratory results
    (``source="lab"``, matched by ``lab_name``) or vital signs (``source="vital"``,
    a vital-sign field), with its date; ``None`` when the record has none."""
    best: tuple[str, Measurement] | None = None
    if source == "lab":
        for lab in record.get("lab_results") or []:
            if str(lab.get("lab_name", "")).lower() != key.lower() or not isinstance(lab.get("value"), (int, float)):
                continue
            stamp = str(lab.get("result_datetime") or "")
            if best is None or stamp >= best[0]:
                best = (stamp, Measurement(float(lab["value"]), str(lab.get("unit") or ""), stamp[:10]))
    elif source == "vital":
        for vs in record.get("vital_signs") or []:
            value = vs.get(key)
            if not isinstance(value, (int, float)):
                continue
            stamp = str(vs.get("recorded_datetime") or "")
            if best is None or stamp >= best[0]:
                best = (stamp, Measurement(float(value), "", stamp[:10]))
    return best[1] if best else None


def check_target(target: GoalTarget, record: Mapping[str, Any]) -> tuple[Measurement, bool] | None:
    """The record's value of an ``upper_limit`` target and whether it meets the
    goal (strictly below the limit, as the guidelines write "<7%").

    ``None`` when the target has no limit or no source, the record has no value,
    or a laboratory value is in another unit than the limit (it cannot be compared).
    """
    if target.limit is None or not target.observed_source:
        return None
    found = measurement(record, target.observed_source, target.observed_key)
    if found is None:
        return None
    if target.observed_source == "lab" and found.unit != target.unit:
        return None
    return found, found.value < target.limit
