"""Checks the shape of one complication block of a disease protocol: it raises on an unknown key, a
wrong type or a null key, and leaves the data unchanged. It changes no generated data but stops
malformed protocols from loading.

A disease YAML lists its in-stay complications under ``complications:``. The
protocol keeps exposing each block as the plain dict it was written as (the
key order of ``state_impact`` and ``risk_factors`` is the order of the RNG
draws and of the probability products), so the model here only *checks* a
block: :func:`validate_complication_entries` raises on an unknown key or a wrong
type at any depth, or a block key written as ``null``, and leaves the dicts untouched — no default is
added, so an absent key still means the engine's fallback
(``COMPLICATION_ONSET_RANGE_DEFAULT`` and its siblings in
``_clinical_course_thresholds.py``).

The vocabularies inside a block are checked by their owners at the same load:
risk-factor conditions by ``engine.validate_complication_risk_factors``, the
state variables of ``state_impact`` by
``physiology.engine.validate_complications_state_impact``.

See Issue #4138.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

__all__ = [
    "ComplicationEntry",
    "ComplicationRiskFactor",
    "SustainedEffectSpec",
    "validate_complication_entries",
]

DayRange = Annotated[list[Annotated[int, Field(ge=0)]], Field(min_length=2, max_length=2)]
"""``[first, last]`` stay days (both inclusive)."""

Probability = Annotated[float, Field(ge=0.0, le=1.0)]


class SustainedEffectSpec(BaseModel):
    """One ``sustained_state`` entry of a complication: the amount of a state
    variable held while the complication's cause lasts (Issue #3827; applied by
    ``clinical_course/sustained_complication.py``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    level: float = Field(gt=0.0, le=1.0)
    # ``raise`` adds the held amount to the state variable, ``lower`` takes it away (a loss of perfusion).
    direction: Literal["raise", "lower"] = "raise"
    # The held amount follows a driver state variable ...
    driver: str | None = None
    release_below: float = Field(default=0.0, ge=0.0, lt=1.0)
    # ... or, without a driver, falls by ``fade_per_day`` a day once ``full_days`` have passed.
    fade_per_day: float | None = Field(default=None, gt=0.0)
    full_days: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _driver_or_fade(self) -> SustainedEffectSpec:
        if (self.driver is None) == (self.fade_per_day is None):
            raise ValueError("a sustained effect names exactly one of driver and fade_per_day")
        return self


class ComplicationRiskFactor(BaseModel):
    """A condition that multiplies the daily probability while it holds."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    condition: str
    multiplier: float = Field(gt=0.0)


class ComplicationEntry(BaseModel):
    """One block of a disease protocol's ``complications:`` list.

    Strict types at every depth: a quoted number or a fractional day is a
    wrong type, not a value to coerce (an int is accepted where a float is
    expected).

    Optional keys default to ``None`` / empty only so the model can be built;
    the protocol never uses these defaults (an absent key stays absent in the
    dict the engine reads).

    There is no ``detection``, ``cascade``, ``onset_days_after_parent`` or
    ``note`` key: the test that reveals a complication, the follow-on
    complications it can lead to, the delay after a parent and a free-text
    note are clinical intent no code models, kept under
    ``planned.complications.<name>`` of the disease YAML (Issues #4486, #4155).
    The parent link that is read is the child's ``parent_complication``."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    name: str
    description: str
    # State variable -> one-time delta at onset (applied in this key order).
    state_impact: dict[str, float]
    actions: list[str]
    probability_per_day: Probability | None = None
    onset_day_range: DayRange | None = None
    risk_factors: list[ComplicationRiskFactor] = []
    # A child complication fires only while its parent is active.
    parent_complication: str | None = None
    probability_given_parent: Probability | None = None
    sustained_state: dict[str, SustainedEffectSpec] = {}
    monitoring_labs: list[str] = []

    @model_validator(mode="before")
    @classmethod
    def _no_null_values(cls, data: Any) -> Any:
        """A key is left out, not written as ``null``: the engine falls back
        only for an absent key (``comp.get(key, default)`` returns the null)."""
        if isinstance(data, dict):
            nulls = [key for key, value in data.items() if value is None]
            if nulls:
                raise ValueError(f"keys written as null (leave them out instead): {nulls}")
        return data


def _key_path(loc: tuple[int | str, ...]) -> str:
    path = ""
    for part in loc:
        path += f"[{part}]" if isinstance(part, int) else (f".{part}" if path else str(part))
    return path


def validate_complication_entries(disease_id: str, entries: list[dict[str, Any]], *, source: str = "") -> None:
    """Fail loud on a complication block of ``disease_id`` that the model
    rejects, naming the file (``source``, default the disease's reference
    YAML), the block and the key path of every error. ``entries`` is only read."""
    problems: list[str] = []
    for index, entry in enumerate(entries or []):
        try:
            ComplicationEntry.model_validate(entry)
        except ValidationError as exc:
            name = entry.get("name") if isinstance(entry, dict) else None
            for error in exc.errors():
                where = _key_path(tuple(error["loc"]))
                problems.append(f"complications[{index}] ({name!r}){'.' + where if where else ''}: {error['msg']}")
    if problems:
        if not source:
            from clinosim.modules.disease.reference_ids import disease_yaml_path

            source = disease_yaml_path(disease_id).name
        raise ValueError(f"{source}: invalid complication blocks: " + "; ".join(problems))
