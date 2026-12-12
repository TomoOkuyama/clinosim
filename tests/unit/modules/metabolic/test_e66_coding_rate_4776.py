"""The E66 Condition is recorded at a documented rate of the measured BMI (Issue #4776).

BMI is measured for everyone. The metabolic enricher is the only owner of the E66
coding rule; the population engine no longer codes E66, and nothing that depends
on obesity reads the Condition.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.metabolic import engine
from clinosim.modules.metabolic.e66_coding import e66_coding_rate
from clinosim.modules.metabolic.engine import (
    e66_bmi_enricher,
    g47_30_osa_enricher,
    k76_0_nafld_enricher,
)

pytestmark = pytest.mark.unit

N = 4000


@dataclass
class _Person:
    person_id: str
    bmi: float
    age: int = 50
    sex: str = "M"
    chronic_conditions: list[str] = field(default_factory=list)


def _ctx(persons: list[_Person], country: str = "US", seed: int = 42) -> SimpleNamespace:
    return SimpleNamespace(
        population=SimpleNamespace(persons={p.person_id: p for p in persons}),
        master_seed=seed,
        config=SimpleNamespace(country=country),
    )


def _coded_share(bmi: float, code: str, country: str = "US", seed: int = 42, age: int = 50) -> float:
    persons = [_Person(f"P-{bmi}-{i}", bmi, age=age) for i in range(N)]
    e66_bmi_enricher(_ctx(persons, country, seed))
    return sum(1 for p in persons if code in p.chronic_conditions) / N


def _within_4_sigma(observed: float, rate: float) -> bool:
    return abs(observed - rate) <= 4 * math.sqrt(rate * (1 - rate) / N)


# Country, BMI, code, sourced rate. US: Kuti 2026 by class; Baer 2013 + Mocarski 2018 overweight.
# JP: fitted to the CALOR study (Horn 2026), see reference_data/e66_coding_rates.yaml.
CASES = [
    ("US", 27.5, "E66.3", 0.04),
    ("US", 32.0, "E66.9", 0.44),
    ("US", 37.0, "E66.9", 0.598),
    ("US", 43.0, "E66.01", 0.739),
    ("JP", 27.5, "E66.3", 0.006),
    ("JP", 32.0, "E66.9", 0.21),
    ("JP", 37.0, "E66.9", 0.285),
    ("JP", 43.0, "E66.01", 0.35),
]


@pytest.mark.parametrize(("country", "bmi", "code", "rate"), CASES)
def test_coded_share_matches_sourced_rate(country: str, bmi: float, code: str, rate: float) -> None:
    assert e66_coding_rate(bmi, country) == pytest.approx(rate)
    assert _within_4_sigma(_coded_share(bmi, code, country), rate)


def test_no_rate_below_overweight() -> None:
    assert e66_coding_rate(24.9, "US") == 0.0
    assert _coded_share(22.0, "E66.3") == 0.0


def test_adults_only() -> None:
    assert _coded_share(43.0, "E66.01", age=15) == 0.0


def test_determinism_same_options_same_codes() -> None:
    a = [_Person(f"D-{i}", 33.0) for i in range(300)]
    b = [_Person(f"D-{i}", 33.0) for i in range(300)]
    e66_bmi_enricher(_ctx(a))
    e66_bmi_enricher(_ctx(b))
    assert [p.chronic_conditions for p in a] == [p.chronic_conditions for p in b]
    c = [_Person(f"D-{i}", 33.0) for i in range(300)]
    e66_bmi_enricher(_ctx(c, seed=7))
    assert [p.chronic_conditions for p in a] != [p.chronic_conditions for p in c]


def test_population_engine_codes_no_e66() -> None:
    from clinosim.modules.population.engine import generate_population

    reg = generate_population(size=300, country="US", rng=np.random.default_rng(42))
    assert any(p.bmi >= 25 for p in reg.persons.values())
    assert not [p.person_id for p in reg.persons.values() if any(c.startswith("E66") for c in p.chronic_conditions)]


@pytest.mark.parametrize("rate", [0.0, 1.0])
def test_bmi_dependent_rules_do_not_read_the_e66_code(monkeypatch: pytest.MonkeyPatch, rate: float) -> None:
    """OSA and NAFLD draw the same codes whether or not E66 is coded."""

    def run(coding_rate: float) -> list[list[str]]:
        monkeypatch.setattr(engine, "e66_coding_rate", lambda bmi, country: coding_rate)
        persons = [
            _Person(f"R-{i}", 28.0 + (i % 20), sex="M" if i % 2 else "F", chronic_conditions=["E11.9"])
            for i in range(400)
        ]
        ctx = _ctx(persons)
        e66_bmi_enricher(ctx)
        k76_0_nafld_enricher(ctx)
        g47_30_osa_enricher(ctx)
        return [[c for c in p.chronic_conditions if not c.startswith("E66")] for p in persons]

    assert run(rate) == run(1.0 - rate)


def test_severity_modifier_obesity_reads_bmi() -> None:
    from clinosim.modules.clinical_course.modifier_conditions import evaluate_person_condition

    person = _Person("S-1", 33.0)
    assert person.chronic_conditions == []
    assert evaluate_person_condition("obesity", person) is True
    assert evaluate_person_condition("obesity_bmi_over_30", person) is True
    assert evaluate_person_condition("obesity", _Person("S-2", 27.0, chronic_conditions=["E66.3"])) is False


def test_mortality_weight_reads_bmi_not_the_code() -> None:
    from clinosim.modules.population.mortality import person_smr

    obese_uncoded = SimpleNamespace(bmi=33.0, age=50, chronic_conditions=[])
    overweight_coded = SimpleNamespace(bmi=27.0, age=50, chronic_conditions=["E66.3"])
    obese_coded = SimpleNamespace(bmi=33.0, age=50, chronic_conditions=["E66.9"])
    assert person_smr(obese_uncoded) == pytest.approx(1.2)
    assert person_smr(obese_coded) == pytest.approx(1.2)
    assert person_smr(overweight_coded) == pytest.approx(1.0)
