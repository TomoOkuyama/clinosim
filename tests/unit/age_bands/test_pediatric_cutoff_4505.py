"""The one pediatric cut-off (Issue #4505): where a patient stops being a child
is read from ``clinosim/config/pediatric_cutoff.yaml`` through
``age_bands.pediatric_upper_age_years`` / ``pediatric_upper_age_months``, by
every clinical "is a child" decision. Legal adulthood and the other ages near
18 are separate concepts."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from clinosim import age_bands
from clinosim.age_bands import pediatric_upper_age_months, pediatric_upper_age_years
from clinosim.modules.observation.pediatric_ranges import age_independent_vital_range_text
from clinosim.modules.order.pediatric_dose import pediatric_order_name
from clinosim.modules.patient.activator import _baseline_spo2_mean_and_ceiling
from clinosim.modules.prophylaxis.engine import should_skip_dvt_prophylaxis

_PKG = Path(__file__).resolve().parents[3] / "clinosim"


@pytest.fixture
def cutoff_16(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The shared YAML value read as 16, as if the file said so."""
    real = age_bands.load_data_yaml
    monkeypatch.setattr(
        age_bands,
        "load_data_yaml",
        lambda path: {**real(path), "pediatric_upper_age_years": 16},
    )
    age_bands.pediatric_upper_age_years.cache_clear()
    yield
    monkeypatch.undo()
    age_bands.pediatric_upper_age_years.cache_clear()


def test_the_value_is_unchanged_by_the_move() -> None:
    assert pediatric_upper_age_years() == 18
    assert pediatric_upper_age_months() == 216


def _dvt_skip_reason(age: int) -> str:
    patient = SimpleNamespace(patient_id="PT-1", age=age, current_medications=[])
    encounter = SimpleNamespace(admission_datetime=datetime(2025, 1, 1), discharge_datetime=datetime(2025, 1, 5))
    return should_skip_dvt_prophylaxis(patient=patient, encounter=encounter, admission_dx_code="J18.9")[1]


def _spo2_is_childs(age_months: int) -> bool:
    return _baseline_spo2_mean_and_ceiling(age_months)[0] != _baseline_spo2_mean_and_ceiling(30 * 12)[0]


def _order_is_redosed(age_months: int) -> bool:
    return pediatric_order_name("Acetaminophen 500mg", age_months, 20.0, "US") != "Acetaminophen 500mg"


def _range_text_is_childs(age_months: int) -> bool:
    return age_independent_vital_range_text("spo2", age_months, "en") is not None


def test_every_site_agrees_on_the_boundary() -> None:
    """One listing of the former copies: each flips at 216 months / 18 years."""
    assert _spo2_is_childs(215) and not _spo2_is_childs(216)
    assert _order_is_redosed(215) and not _order_is_redosed(216)
    assert _range_text_is_childs(215) and not _range_text_is_childs(216)
    assert _dvt_skip_reason(17) == "pediatric_age_gate"
    assert _dvt_skip_reason(18) != "pediatric_age_gate"


def test_every_site_follows_the_shared_value(cutoff_16: None) -> None:
    assert pediatric_upper_age_months() == 192
    assert _spo2_is_childs(191) and not _spo2_is_childs(192)
    assert _order_is_redosed(191) and not _order_is_redosed(192)
    assert _range_text_is_childs(191) and not _range_text_is_childs(192)
    assert _dvt_skip_reason(15) == "pediatric_age_gate"
    assert _dvt_skip_reason(16) != "pediatric_age_gate"


def test_no_yaml_restates_the_cutoff() -> None:
    """The three former copies are gone from their YAML files."""
    for rel, key in (
        ("modules/order/reference_data/pediatric_dosing.yaml", "adult_age_years"),
        ("modules/prophylaxis/reference_data/prophylaxis_rules.yaml", "pediatric_age_ceiling"),
        ("modules/population/reference_data/anthropometric_reference.yaml", "adult_path_min_age_years"),
    ):
        keys = {line.split(":")[0].strip() for line in (_PKG / rel).read_text(encoding="utf-8").splitlines()}
        assert key not in keys, f"{rel} restates the shared pediatric cut-off as `{key}`"


# Comparisons of an age with 17/18/216 that are NOT the pediatric cut-off, by
# file and source text: each states the concept it is.
_OTHER_CONCEPTS = {
    # A calendar year difference (year - birth year), a child up to and including 18.
    ("modules/pediatric/calendar.py", "age > 18"),
    # A household member old enough to be the newborn's father.
    ("modules/population/newborn.py", "getattr(m, 'age', 0) >= 18"),
    # The adult BMI drift of the longitudinal model (its own requires_age_band: [18, 120]).
    ("modules/population/engine.py", "person.age >= 18"),
}
_CUTOFF_VALUES = (17, 18, 216)


def _compares_age_with_cutoff_literal(node: ast.Compare) -> bool:
    operands = [node.left, *node.comparators]
    has_literal = any(isinstance(o, ast.Constant) and o.value in _CUTOFF_VALUES for o in operands)
    names = " ".join(ast.unparse(o) for o in operands if not isinstance(o, ast.Constant))
    return has_literal and "age" in names.lower()


def test_no_literal_pediatric_cutoff_outside_the_shared_config() -> None:
    """A new ``age < 18`` (or 17, or 216 months) must read the shared accessor or
    be listed above as a different concept."""
    found: set[tuple[str, str]] = set()
    for path in sorted(_PKG.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rel = path.relative_to(_PKG).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare) and _compares_age_with_cutoff_literal(node):
                found.add((rel, ast.unparse(node)))
    stale = _OTHER_CONCEPTS - found
    assert not stale, f"listed as another concept but no longer present: {sorted(stale)}"
    unlisted = found - _OTHER_CONCEPTS
    assert not unlisted, (
        f"an age is compared with a literal 17/18/216; read `age_bands.pediatric_upper_age_years()` "
        f"(or `_months()`) for a pediatric decision, or list it as another concept: {sorted(unlisted)}"
    )


def test_growth_tables_cover_every_age_below_the_cutoff(cutoff_16: None) -> None:
    """The validator reads the shared value: a table for ages 0..17 is wrong for 16."""
    from clinosim.datafiles import load_data_yaml
    from clinosim.modules.population.pediatric_anthropometry import _REFERENCE_PATH, _AnthropometricReference

    data: dict[str, Any] = load_data_yaml(_REFERENCE_PATH)
    with pytest.raises(ValueError, match="ages must be 0..15"):
        _AnthropometricReference.model_validate(data)
