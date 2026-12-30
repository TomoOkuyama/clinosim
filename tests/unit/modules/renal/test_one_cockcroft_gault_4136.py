"""Issue #4136: one Cockcroft-Gault formula in ``renal``, each caller's edge
rules kept as explicit parameters, every value bit-identical to the two
formulas it replaces.

``_renal_before`` and ``_prophylaxis_before`` are verbatim copies of the two
formulas as they were before the change (``renal_antibiotic_dose.
cockcroft_gault_ml_min`` with the coefficients of
``renal_antibiotic_dosing.yaml``, and ``prophylaxis.renal_dose.
crcl_cockcroft_gault`` (the module is now ``renal.dose_tiers``)); the grid compares the shared function with them by
the float's bits (``float.hex``), and ``None`` where the renal guard applies.
"""

from __future__ import annotations

import itertools
from typing import Any

import pytest

from clinosim.modules.prophylaxis.engine import _load_rules as _prophylaxis_rules
from clinosim.modules.renal.clearance import cockcroft_gault
from clinosim.modules.renal.renal_antibiotic_dose import _load_rules as _renal_rules

pytestmark = pytest.mark.unit

_AGES: tuple[float, ...] = (0, 17, 17.99, 18, 18.0, 45.5, 70, 70.123456, 82, 139, 139.999, 140, 140.0, 141, 150.5)
_WEIGHTS: tuple[float, ...] = (-1.0, 0, 0.0, 0.5, 45.3, 60, 66.7, 80.0, 120.25)
_CREATININES: tuple[float, ...] = (-0.1, 0, 0.0, 0.3, 0.9, 1, 1.234, 2.5, 3.96, 8.0)
_SEXES: tuple[str, ...] = ("M", "F", "f", "female", "Female", "male", "", "U", "other")


def _renal_before(age_years: float, weight_kg: float, creatinine_mg_dl: float, sex: str) -> float | None:
    cg = _renal_rules().cockcroft_gault
    if weight_kg <= 0 or creatinine_mg_dl <= 0 or age_years >= cg.age_base:
        return None
    crcl = (cg.age_base - age_years) * weight_kg / (cg.denominator * creatinine_mg_dl)
    return crcl * cg.female_factor if str(sex).upper().startswith("F") else crcl


def _prophylaxis_before(
    creatinine_mg_dl: float,
    age_years: float,
    weight_kg: float,
    sex: str,
    *,
    age_offset: float,
    denominator: float,
    female_factor: float,
) -> float:
    crcl = (age_offset - age_years) * weight_kg / (denominator * creatinine_mg_dl)
    return crcl * female_factor if str(sex or "").upper().startswith("F") else crcl


def _bits(value: Any) -> Any:
    """A float by its exact bits (and its type); anything else as it is."""
    return (type(value).__name__, value.hex()) if isinstance(value, float) else (type(value).__name__, value)


def _outcome(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return _bits(fn(*args, **kwargs))
    except ZeroDivisionError:
        return "ZeroDivisionError"


def _grid() -> list[tuple[float, float, float, str]]:
    return list(itertools.product(_AGES, _WEIGHTS, _CREATININES, _SEXES))


def test_renal_edge_policy_is_bit_identical_to_the_antibiotic_formula() -> None:
    cg = _renal_rules().cockcroft_gault
    checked = 0
    for age, weight, creatinine, sex in _grid():
        before = _outcome(_renal_before, age, weight, creatinine, sex)
        after = _outcome(
            cockcroft_gault,
            age,
            weight,
            creatinine,
            sex,
            age_base=cg.age_base,
            denominator=cg.denominator,
            female_factor=cg.female_factor,
            guard=True,
        )
        assert after == before, (age, weight, creatinine, sex)
        checked += before != (type(None).__name__, None)
    assert checked > 0  # the grid reaches values, not only the guarded edges


def test_renal_guard_returns_none_on_each_edge() -> None:
    cg = _renal_rules().cockcroft_gault
    terms = {"age_base": cg.age_base, "denominator": cg.denominator, "female_factor": cg.female_factor}
    assert cockcroft_gault(70, 0, 1.0, "M", **terms, guard=True) is None
    assert cockcroft_gault(70, 60.0, 0, "M", **terms, guard=True) is None
    assert cockcroft_gault(cg.age_base, 60.0, 1.0, "M", **terms, guard=True) is None
    assert cockcroft_gault(cg.age_base + 1, 60.0, 1.0, "M", **terms, guard=True) is None


def test_prophylaxis_policy_is_bit_identical_to_the_prophylaxis_formula() -> None:
    terms = _prophylaxis_rules()["creatinine_clearance"]
    for age, weight, creatinine, sex in _grid():
        before = _outcome(
            _prophylaxis_before,
            creatinine,
            age,
            weight,
            sex,
            age_offset=terms["age_offset"],
            denominator=terms["denominator"],
            female_factor=terms["female_factor"],
        )
        after = _outcome(
            cockcroft_gault,
            age,
            weight,
            creatinine,
            sex,
            age_base=terms["age_offset"],
            denominator=terms["denominator"],
            female_factor=terms["female_factor"],
            guard=False,
        )
        assert after == before, (age, weight, creatinine, sex)


def test_unguarded_policy_keeps_the_prophylaxis_arithmetic_at_the_edges() -> None:
    # No guard: an age above the base gives a negative clearance, a zero
    # creatinine raises (the prophylaxis caller never passes one: its
    # creatinine series keeps only positive values).
    terms = {"age_base": 140, "denominator": 72, "female_factor": 0.85}
    assert cockcroft_gault(150, 60.0, 1.0, "M", **terms, guard=False) == (140 - 150) * 60.0 / (72 * 1.0)
    with pytest.raises(ZeroDivisionError):
        cockcroft_gault(70, 60.0, 0.0, "M", **terms, guard=False)
