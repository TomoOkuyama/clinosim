"""Issue #1773: E66 obesity ICD coded on only the subset of BMI-eligible
persons who would be ICD-coded in real-world US EHR practice.

Pre-fix every BMI-eligible adult (BMI ≥ 25) was ICD-coded, driving
E66 prevalence to 77 % of adults (CDC NHANES 2017-2020 benchmark:
42 % BMI-phenotype, with ~30-50 % ICD-coded in US EHRs). Fix: add a
per-person Bernoulli gate before appending the derived E66 code
(drawn from the enricher's per-person generator).

Issue #4776 replaced the flat 20 % / 65 % rates by the sourced per-class rates of
``reference_data/e66_coding_rates.yaml`` (tested in ``test_e66_coding_rate_4776.py``);
this file keeps the gate-behaviour tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest

from clinosim.modules.metabolic.engine import (
    _derive_e66_code,
    e66_bmi_enricher,
)

pytestmark = pytest.mark.unit


@dataclass
class _Person:
    person_id: str
    bmi: float
    age: int = 50
    chronic_conditions: list[str] = field(default_factory=list)


def _ctx_with(*persons: _Person) -> SimpleNamespace:
    population = SimpleNamespace(persons={p.person_id: p for p in persons})
    return SimpleNamespace(population=population, master_seed=42, config=SimpleNamespace(country="US"))


# ----------------------------------------------------------------------------
# Enricher honours the gate
# ----------------------------------------------------------------------------


def test_bmi_below_25_still_gets_no_e66() -> None:
    """BMI < 25 was and remains uncoded. The gate only operates on
    the BMI-eligible subset (BMI ≥ 25)."""
    person = _Person(person_id="POP-below-25", bmi=22.0)
    ctx = _ctx_with(person)
    e66_bmi_enricher(ctx)
    assert not any(c.startswith("E66") for c in person.chronic_conditions)


def test_coding_decision_stable_across_runs() -> None:
    """Same person_id + bmi → same final chronic_conditions after two
    separate enricher runs. Bit-reproducibility pin."""
    p1 = _Person(person_id="POP-stable", bmi=34.0)
    p2 = _Person(person_id="POP-stable", bmi=34.0)
    e66_bmi_enricher(_ctx_with(p1))
    e66_bmi_enricher(_ctx_with(p2))
    assert p1.chronic_conditions == p2.chronic_conditions


def test_existing_e66_entry_preserved_without_recoding() -> None:
    """A person who ALREADY carries an E66 code (e.g. from the
    chronic_prevalence yaml path) is left alone — gate does not
    re-roll."""
    p = _Person(person_id="POP-pre-coded", bmi=34.0, chronic_conditions=["E66.9"])
    e66_bmi_enricher(_ctx_with(p))
    assert p.chronic_conditions.count("E66.9") == 1


def test_missing_person_id_skips_coding() -> None:
    """A fixture without a person_id (defensive) does not get coded —
    the SHA coin requires a stable identity."""
    p = _Person(person_id="", bmi=34.0)
    e66_bmi_enricher(_ctx_with(p))
    assert not any(c.startswith("E66") for c in p.chronic_conditions)


# ----------------------------------------------------------------------------
# BMI → tier mapping unchanged
# ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bmi,expected_tier",
    [
        (18.0, None),
        (24.9, None),
        (25.0, "E66.3"),
        (29.9, "E66.3"),
        (30.0, "E66.9"),
        (39.9, "E66.9"),
        (40.0, "E66.01"),
        (55.0, "E66.01"),
    ],
)
def test_derive_e66_code_tier_mapping_unchanged(bmi: float, expected_tier: str | None) -> None:
    """The BMI tier → ICD mapping is a pure deterministic function and
    stays the same — the Issue #1773 fix only gates ICD coding, not
    the phenotype."""
    assert _derive_e66_code(bmi) == expected_tier
