"""A risk factor of the monthly incidence that says ``keeps_overall_rate: true`` moves the events towards
the people it holds for and leaves the rate of every age band and sex where ``age_rates`` puts it
(``docs/design-guides/decision-points-spec.md`` section 3, Issue #5361)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from clinosim.locale.loader import load_demographics
from clinosim.modules.population.engine import (
    PersonRecord,
    PopulationRegistry,
    _calibrated_monthly_rate,
    _rescaling_means,
    _sorted_age_rates,
    generate_monthly_events,
    incidence_risk_factors,
)

pytestmark = pytest.mark.unit

_EVENT_DATE = date(2024, 3, 15)


def _demo(risk_factors: list[dict]) -> dict:
    """One disease with a monthly rate of 2 % from 45 and 4 % from 65 for a man, half of that for a woman."""
    return {
        "_country": "T",
        "disease_incidence": {
            "acute_mi": {
                "age_rates": {0: 0, 45: 24000, 65: 48000},
                "sex_ratio_female": 0.5,
                "event_type": "acute_disease_onset",
                "always_hospitalize": True,
                "risk_factors": risk_factors,
            }
        },
        "unknown_conditions": {"min_age": 200, "base_rate": 0.0, "age_factor": 0.0, "patterns": []},
    }


def _registry() -> PopulationRegistry:
    """400 people of 55 and 400 of 70, half women; chronic kidney disease in 1 of 4 at 55 and 3 of 4 at 70."""
    registry = PopulationRegistry()
    for i in range(800):
        age = 55 if i < 400 else 70
        has_ckd = (i % 4 == 0) if age == 55 else (i % 4 != 0)
        pid = f"POP-{i:06d}"
        registry.persons[pid] = PersonRecord(
            person_id=pid,
            household_id="HH-001",
            age=age,
            sex="F" if (i // 4) % 2 else "M",
            date_of_birth=date(2024 - age, 1, 1),
            chronic_conditions=["N18"] if has_ckd else [],
        )
    return registry


def _rates(demo: dict, registry: PopulationRegistry) -> dict[str, float]:
    """Every person's monthly rate after the risk factors and the rescaling (no draw)."""
    spec = demo["disease_incidence"]["acute_mi"]
    age_rates = _sorted_age_rates(demo["disease_incidence"])
    factors = incidence_risk_factors(demo)
    means = _rescaling_means(registry, demo["disease_incidence"], age_rates, factors, demo, 3, _EVENT_DATE, None)
    out: dict[str, float] = {}
    for pid, person in registry.persons.items():
        rate = _calibrated_monthly_rate(person, "acute_mi", spec, age_rates["acute_mi"], demo, 3, None) or 0.0
        if "acute_mi" in factors:
            rate = factors["acute_mi"].apply(rate, person, {})
            band = 65 if person.age >= 65 else 45
            rate /= means.get("acute_mi", {}).get((band, person.sex), 1.0)
        out[pid] = rate
    return out


def _sum_by_cell(registry: PopulationRegistry, rates: dict[str, float]) -> dict[tuple[int, str], float]:
    sums: dict[tuple[int, str], float] = {}
    for pid, person in registry.persons.items():
        cell = (person.age, person.sex)
        sums[cell] = sums.get(cell, 0.0) + rates[pid]
    return sums


def test_the_rate_of_every_age_band_and_sex_stays_and_the_people_with_the_condition_carry_more() -> None:
    registry = _registry()
    plain = _rates(_demo([]), registry)
    kept = _rates(_demo([{"condition": "ckd", "multiplier": 3.0, "keeps_overall_rate": True}]), registry)
    raised = _rates(_demo([{"condition": "ckd", "multiplier": 3.0}]), registry)

    assert _sum_by_cell(registry, kept) == pytest.approx(_sum_by_cell(registry, plain), rel=1e-12)
    assert sum(raised.values()) > 1.9 * sum(plain.values())  # without the key the overall rate rises

    people = registry.persons
    for age in (55, 70):
        with_ckd = next(p for p in people.values() if p.age == age and p.sex == "M" and p.chronic_conditions)
        without = next(p for p in people.values() if p.age == age and p.sex == "M" and not p.chronic_conditions)
        assert kept[with_ckd.person_id] == pytest.approx(3.0 * kept[without.person_id])


def test_the_mean_is_taken_per_age_band_and_sex() -> None:
    registry = _registry()
    demo = _demo([{"condition": "ckd", "multiplier": 3.0, "keeps_overall_rate": True}])
    factors = incidence_risk_factors(demo)
    age_rates = _sorted_age_rates(demo["disease_incidence"])
    means = _rescaling_means(registry, demo["disease_incidence"], age_rates, factors, demo, 3, _EVENT_DATE, None)
    # 1 of 4 holds at 55: (3 + 1 + 1 + 1) / 4; 3 of 4 hold at 70: (3 + 3 + 3 + 1) / 4.
    assert {cell: round(mean, 9) for cell, mean in means["acute_mi"].items()} == {
        (45, "M"): 1.5,
        (45, "F"): 1.5,
        (65, "M"): 2.5,
        (65, "F"): 2.5,
    }


def test_only_the_lines_that_say_so_are_divided() -> None:
    registry = _registry()
    kept_only = _rates(_demo([{"condition": "ckd", "multiplier": 3.0, "keeps_overall_rate": True}]), registry)
    both = _rates(
        _demo(
            [
                {"condition": "ckd", "multiplier": 3.0, "keeps_overall_rate": True},
                {"condition": "age >= 65", "multiplier": 2.0},
            ]
        ),
        registry,
    )
    for pid, person in registry.persons.items():
        assert both[pid] == pytest.approx(kept_only[pid] * (2.0 if person.age >= 65 else 1.0))


def test_a_by_table_can_keep_the_overall_rate_too() -> None:
    registry = _registry()
    for i, person in enumerate(registry.persons.values()):
        person.smoking_status = "current" if i % 8 < 2 else "never"
    plain = _rates(_demo([]), registry)
    line = {"by": "smoking_status", "multipliers": {"current": 2.0}, "keeps_overall_rate": True}
    kept = _rates(_demo([line]), registry)
    assert _sum_by_cell(registry, kept) == pytest.approx(_sum_by_cell(registry, plain), rel=1e-12)


def test_the_rate_stays_when_the_people_of_the_kept_line_carry_another_line_more_often() -> None:
    """Smokers have chronic kidney disease more often here, and chronic kidney disease multiplies the rate
    through a line that does not keep it. The sum of every band and sex is the one without the smoking
    line; a plain mean of the smoking multiplier would leave it higher."""
    registry = _registry()
    for person in registry.persons.values():
        person.smoking_status = "current" if person.chronic_conditions else "never"
    ckd = {"condition": "ckd", "multiplier": 3.0}
    smoking = {"by": "smoking_status", "multipliers": {"current": 2.0}, "keeps_overall_rate": True}
    without = _rates(_demo([ckd]), registry)
    kept = _rates(_demo([ckd, smoking]), registry)
    assert _sum_by_cell(registry, kept) == pytest.approx(_sum_by_cell(registry, without), rel=1e-12)
    smoker = next(p for p in registry.persons.values() if p.age == 55 and p.sex == "M" and p.chronic_conditions)
    other = next(p for p in registry.persons.values() if p.age == 55 and p.sex == "M" and not p.chronic_conditions)
    assert kept[smoker.person_id] == pytest.approx(6.0 * kept[other.person_id])


def test_the_number_of_events_stays_near_the_one_without_the_line() -> None:
    """The draw itself: over 30 seeds of one month, the events with the line are as many as without it
    (within the spread of the draw), and they fall on the people with the condition more often."""

    def events(risk_factors: list[dict]) -> tuple[int, int]:
        demo, total, with_ckd = _demo(risk_factors), 0, 0
        for seed in range(30):
            registry = _registry()
            for event in generate_monthly_events(
                registry, 2024, 3, np.random.default_rng(seed), demo=demo, country="US"
            ):
                total += 1
                with_ckd += bool(registry.persons[event.person_id].chronic_conditions)
        return total, with_ckd

    plain_total, plain_ckd = events([])
    kept_total, kept_ckd = events([{"condition": "ckd", "multiplier": 3.0, "keeps_overall_rate": True}])
    assert 480 <= plain_total <= 600  # 30 x 800 x a mean rate of 2.25 % = 540
    assert abs(kept_total - plain_total) < 0.1 * plain_total
    assert kept_ckd / kept_total > plain_ckd / plain_total + 0.1


_ALCOHOL_TARGETS = {
    "acute_pancreatitis",
    "bacterial_pneumonia",
    "cerebral_infarction",
    "hemorrhagic_stroke",
    "liver_cirrhosis_decompensated",
}
# Issue #5409: the smoking lines of Japan keep the overall rate; those of the US raise it, as before.
_SMOKING_TARGETS = {
    "US": {},
    "JP": {
        "acute_mi": {"current": 2.21, "former": 1.46},
        "cerebral_infarction": {"current": 1.40},
        "hemorrhagic_stroke": {"current": 1.40},
    },
}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_shipped_lines_that_keep_the_overall_rate_are_those_of_alcohol_and_of_smoking_in_japan(
    country: str,
) -> None:
    """Issues #5406 and #5409: only these lines move risk between people; each states its source."""
    demo = load_demographics(country)
    factors = incidence_risk_factors(demo)
    smoking = _SMOKING_TARGETS[country]
    targets = _ALCOHOL_TARGETS | set(smoking)
    assert {disease for disease, f in factors.items() if f.has_rescaled_entries} == targets
    for disease in targets:
        kept = [line for line in demo["disease_incidence"][disease]["risk_factors"] if line.get("keeps_overall_rate")]
        assert all(line["source"] for line in kept)
        by_condition = [line for line in kept if "condition" in line]
        assert [line["condition"] for line in by_condition] == (
            ["alcohol_dependence"] if disease in _ALCOHOL_TARGETS else []
        )
        assert all(line["multiplier"] > 1.0 for line in by_condition)
        by_level = [line for line in kept if "by" in line]
        assert [(line["by"], line["multipliers"]) for line in by_level] == (
            [("smoking_status", smoking[disease])] if disease in smoking else []
        )
    age_rates = _sorted_age_rates(demo["disease_incidence"])
    means = _rescaling_means(_registry(), demo["disease_incidence"], age_rates, factors, demo, 3, _EVENT_DATE, None)
    assert set(means) <= targets
    assert all(mean >= 1.0 for cells in means.values() for mean in cells.values())
