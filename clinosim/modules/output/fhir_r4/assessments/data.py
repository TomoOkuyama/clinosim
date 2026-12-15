"""The rates and codes of the US health status assessments, read from YAML.

In plain terms: which questions a clinic asks at a wellness visit, how often a
patient answers each way, and the codes that name them. The numbers live in
``reference_data/health-assessments.yaml`` (every one cites a source or says it
is a modelling choice); this module loads that file once, checks its shape and
that every code is registered, and hands the builders a typed view. It draws no
random number.

Public API: :func:`load_assessments`.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.codes import code_exists
from clinosim.codes.valuesets import concept_group
from clinosim.datafiles import data_metadata, load_validated_yaml

__all__ = ["MODELLING_CHOICE", "Assessments", "Question", "Sourced", "load_assessments"]

_DATA_FILE = Path(__file__).resolve().parents[1] / "reference_data" / "health-assessments.yaml"

# ``basis`` of a number that no source read supports (the YAML header explains it).
MODELLING_CHOICE = "modelling-choice"


class Sourced(BaseModel):
    """A number with the id of the source it comes from (or ``modelling-choice``)."""

    model_config = ConfigDict(extra="forbid")

    value: float = Field(ge=0.0)
    basis: str


class _Category(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system: str
    code: str
    # absent for a code of a system whose display is read from the owner's file (US Core categories)
    display: str | None = None


class _Visits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wellness_visit_condition_ids: list[str] = Field(min_length=1)
    basis: str


class _HrsnItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str
    loinc: str
    no_need: str
    need_answers: dict[str, float]


class _Banded(BaseModel):
    """Rates by age band with the id of their source."""

    model_config = ConfigDict(extra="forbid")

    by_age: dict[str, float]
    basis: str


class _BySex(BaseModel):
    """Rates by sex and age band with the id of their source."""

    model_config = ConfigDict(extra="forbid")

    female: dict[str, float]
    male: dict[str, float]
    basis: str


class Question(BaseModel):
    """One disability question: its LOINC code, the US adult rate of the difficulty and the conditions carrying it."""

    model_config = ConfigDict(extra="forbid")

    loinc: str
    rate: float
    conditions: list[str] = Field(min_length=1)
    from_adl: bool = False


class _Hrsn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_age: int
    uptake: Sourced
    any_need_probability: dict[str, Sourced]
    payer_group: dict[str, str]
    domain_share_given_need: dict[str, Sourced]
    items: list[_HrsnItem] = Field(min_length=1)


class _Phq9(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_age: int
    uptake: Sourced
    total_loinc: str
    item_loinc: list[str] = Field(min_length=9, max_length=9)
    answers: list[str] = Field(min_length=4, max_length=4)
    stage_bands: dict[str, list[int]]
    default_stage_band: list[int]
    positive_rate: _BySex
    undiagnosed_share: Sourced
    positive_band: list[int]
    negative_weights: list[float]


class _Evs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_age: int
    uptake: Sourced
    panel_loinc: str
    days_loinc: str
    minutes_loinc: str
    meets_aerobic_guideline: _Banded
    guideline_minutes_per_week: int
    limited_mobility_factor: Sourced
    days_meeting: list[list[float]]
    minutes_meeting: list[list[float]]
    days_not_meeting: list[list[float]]
    minutes_not_meeting: list[list[float]]


class _Disability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_age: int
    uptake: Sourced
    questions: dict[str, Question]
    rate_basis: str
    with_condition_probability: Sourced
    no_condition_share: Sourced
    age_factor: dict[str, float]
    age_factor_basis: str
    adl_dressing_below: int
    adl_bathing_below: int
    answer_yes: str
    answer_no: str


class _Pregnancy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status_age_range: list[int] = Field(min_length=2, max_length=2)
    status_encounter_types: list[str]
    status_basis: str
    status_loinc: str
    status_values: dict[str, str]
    status_display_text: dict[str, str]
    intent_loinc: str
    intent_age_range: list[int] = Field(min_length=2, max_length=2)
    intent_uptake: Sourced
    intent_code_version: str
    intent_values: dict[str, str]
    intent_weights: dict[str, dict[str, float]]


class Assessments(BaseModel):
    """The validated content of ``health-assessments.yaml``."""

    model_config = ConfigDict(extra="forbid")

    visits: _Visits
    categories: dict[str, _Category]
    questionnaires: dict[str, str]
    hrsn: _Hrsn
    phq9: _Phq9
    evs: _Evs
    disability: _Disability
    pregnancy: _Pregnancy

    @model_validator(mode="after")
    def _codes_and_value_sets_exist(self) -> Assessments:
        for system, code in self._coded_values():
            if not code_exists(system, code, exact=True):
                raise ValueError(f"health-assessments.yaml: {system} code {code!r} is not registered in codes/data/")
        for question in self.disability.questions.values():
            for group in question.conditions:
                concept_group(group)  # KeyError names the group the file got wrong
        return self

    def _coded_values(self) -> list[tuple[str, str]]:
        h, p, e, d, g = self.hrsn, self.phq9, self.evs, self.disability, self.pregnancy
        loinc = [p.total_loinc, e.panel_loinc, e.days_loinc, e.minutes_loinc, g.status_loinc]
        loinc += [g.intent_loinc, d.answer_yes, d.answer_no, *p.item_loinc, *p.answers]
        for item in h.items:
            loinc += [item.loinc, item.no_need, *item.need_answers]
        loinc += [q.loinc for q in d.questions.values()]
        return [("loinc", c) for c in loinc] + [
            ("snomed-ct", c) for c in (*g.status_values.values(), *g.intent_values.values())
        ]


def _bases(model: BaseModel) -> list[str]:
    """Every ``basis`` string the model carries, at any depth."""
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, BaseModel):
            for name in type(value).model_fields:
                walk(getattr(value, name))
        elif isinstance(value, dict):
            if isinstance(value.get("basis"), str):
                found.append(value["basis"])
            for inner in value.values():
                walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)

    walk(model)
    return found


@cache
def load_assessments() -> Assessments:
    """The assessments of ``reference_data/health-assessments.yaml``.

    Raises ``ValueError`` when a ``basis`` is neither a ``metadata.sources`` id
    nor ``modelling-choice``, or a code is not registered.
    """
    data = load_validated_yaml(_DATA_FILE, Assessments)
    table = Assessments.model_validate(data)
    sources = {str(s["id"]) for s in data_metadata(_DATA_FILE).get("sources", [])}
    for field in ("basis", "rate_basis", "age_factor_basis", "status_basis"):
        for scope in (table.visits, table.disability, table.pregnancy):
            value = getattr(scope, field, None)
            if value is not None and value != MODELLING_CHOICE and value not in sources:
                raise ValueError(f"health-assessments.yaml: {field} {value!r} is not in metadata.sources")
    for basis in _bases(table):
        if basis != MODELLING_CHOICE and basis not in sources:
            raise ValueError(f"health-assessments.yaml: basis {basis!r} is not in metadata.sources")
    return table
