"""Complication risk factors decided from the stay's own record, such as a low platelet count, triple
antithrombotic therapy or no acid suppression: they are read from the results and medications
already present when a complication is drawn. It changes the complication risk of individual
inpatients in the generated data.

Disease protocols name risk factors such as ``bun > 80``, ``triple_therapy`` or ``no_ppi``. The
names of ``reference_data/stay_risk_factors.yaml`` are read from what the stay already holds when a
complication is drawn: the results resulted so far (:attr:`ComplicationContext.lab_results`, read by
the named limits by :func:`lab_holds`, a comparison ``<reading> <op> <number>`` by
:func:`stay_lab_comparison`) and the medications in effect and taken at home (read by
``complication_risk_conditions``, which owns the drug classes). The risk-factor registry
(``complication_risk_conditions.build_risk_factor_registry``) registers the names as the kinds
:data:`STAY_LAB` and :data:`STAY_MEDICATION`.

``reference_data/risk_factor_expectation.yaml`` holds the expected multiplier of these names per
disease and complication (the stay-evaluated names and the history names of ``archetype_history_conditions.yaml``,
Issue #4676); :func:`expected_risk_multiplier` reads it and ``engine.evaluate_complications``
divides the probability of a draw by it, so the rate of the complication in the cohort stays the authored one.
All of it draws nothing.

See Issue #4555.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.modifier_conditions import HISTORY_KINDS
from clinosim.modules.clinical_course.predicates import compare, parse_comparison
from clinosim.modules.observation.hemolysis_redraw import is_hemolyzed

_DIR = Path(__file__).resolve().parent / "reference_data"

STAY_LAB = "stay_lab"
"""Kind of a risk-factor name read from the stay's laboratory results."""

STAY_MEDICATION = "stay_medication"
"""Kind of a risk-factor name read from the stay's medications."""

STAY_RISK_KINDS: frozenset[str] = frozenset({STAY_LAB, STAY_MEDICATION}) | HISTORY_KINDS
"""The kinds a draw is rescaled for: the stay-evaluated names and the history names (Issue #4676); a complication
whose risk factors name none (a complication forced by a test carries none) is drawn at its own probability."""


class LabReading(BaseModel):
    """One reading a disease protocol may compare with a number: the latest or the first result of one lab."""

    model_config = ConfigDict(extra="forbid")
    lab: str = Field(min_length=1)
    reading: Literal["latest", "first"]


class LabCondition(LabReading):
    """One laboratory risk factor: the reading of one lab against a limit on one or both sides."""

    below: float | None = None
    above: float | None = None

    @model_validator(mode="after")
    def _has_limit(self) -> LabCondition:
        if self.below is None and self.above is None:
            raise ValueError("a laboratory condition needs `below` or `above`")
        return self


class MedicationCondition(BaseModel):
    """One medication risk factor: every class of ``all`` present, no class of ``none`` present."""

    model_config = ConfigDict(extra="forbid")
    all: list[str] = Field(default_factory=list)
    none: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _has_class(self) -> MedicationCondition:
        if not self.all and not self.none:
            raise ValueError("a medication condition needs a class in `all` or `none`")
        return self


class StayRiskFactors(BaseModel):
    """Schema of ``reference_data/stay_risk_factors.yaml``."""

    model_config = ConfigDict(extra="forbid")
    lab_readings: dict[str, LabReading]
    labs: dict[str, LabCondition]
    medications: dict[str, MedicationCondition]


class RiskFactorExpectation(BaseModel):
    """Schema of ``reference_data/risk_factor_expectation.yaml``: disease -> complication -> factor."""

    model_config = ConfigDict(extra="forbid")
    expected_multiplier: dict[str, dict[str, float]]


@functools.cache
def load_stay_risk_factors() -> StayRiskFactors:
    """The validated stay-evaluated risk-factor names."""
    return StayRiskFactors.model_validate(load_data_yaml(_DIR / "stay_risk_factors.yaml"))


@functools.cache
def _load_expectation() -> RiskFactorExpectation:
    return RiskFactorExpectation.model_validate(load_data_yaml(_DIR / "risk_factor_expectation.yaml"))


def expected_risk_multiplier(disease_id: str) -> dict[str, float]:
    """The expected multiplier per complication of ``disease_id`` (an empty dict when it has none)."""
    return dict(_load_expectation().expected_multiplier.get(disease_id, {}))


def _reading(results: Iterable[Any], spec: LabReading) -> float | None:
    """The ``latest`` or ``first`` numeric, not hemolyzed, result of ``spec.lab`` (by result time), or None."""
    chosen: tuple[Any, float] | None = None
    for r in results:
        if r.lab_name != spec.lab or not isinstance(r.value, (int, float)) or is_hemolyzed(r.flag):
            continue
        at = r.result_datetime
        if chosen is None or (at >= chosen[0] if spec.reading == "latest" else at < chosen[0]):
            chosen = (at, float(r.value))
    return None if chosen is None else chosen[1]


def lab_holds(spec: LabCondition, results: Iterable[Any]) -> bool:
    """Whether the reading of ``spec.lab`` in ``results`` is beyond a limit of ``spec``."""
    value = _reading(results, spec)
    if value is None:
        return False
    return (spec.below is not None and value < spec.below) or (spec.above is not None and value > spec.above)


STAY_LAB_COMPARISON_OPS: tuple[str, ...] = ("<=", ">=", "<", ">")
"""The operators of a comparison on a stay lab reading."""


def stay_lab_comparison(name: str) -> Callable[[Iterable[Any]], bool] | None:
    """The test of ``<reading> <op> <number>`` on the stay's results for a reading of ``lab_readings``
    (``bun > 80``; False when the lab was never resulted), or None when ``name`` is not that form."""
    c = parse_comparison(name, allowed_vars="[a-z_][a-z0-9_]*", allowed_ops=STAY_LAB_COMPARISON_OPS)
    spec = None if c is None else load_stay_risk_factors().lab_readings.get(c.var)
    if c is None or spec is None:
        return None
    _var, op, limit = c

    def holds(results: Iterable[Any]) -> bool:
        value = _reading(results, spec)
        return value is not None and compare(op, value, limit)

    return holds
