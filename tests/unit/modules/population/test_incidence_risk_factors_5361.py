"""The monthly incidence reads the ``risk_factors`` list of each ``disease_incidence`` entry
(``docs/design-guides/decision-points-spec.md`` section 3, Issue #5361)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from clinosim.locale.loader import load_demographics
from clinosim.modules.clinical_course.modifier_conditions import load_condition_thresholds
from clinosim.modules.clinical_course.risk_factors import resolve_person_risk_condition
from clinosim.modules.encounter.protocol import load_all_encounter_conditions
from clinosim.modules.population.engine import (
    PersonRecord,
    PopulationRegistry,
    _risk_factor_levels,
    _sample_occupation,
    generate_monthly_events,
    generate_population,
    incidence_risk_factors,
)

pytestmark = pytest.mark.unit

_COUNTRIES = ("US", "JP")


def _demo(risk_factors: list[dict]) -> dict:
    """A locale with one disease that everyone of 45 or more gets with a 10 % monthly rate before the factors."""
    return {
        "_country": "T",
        "disease_incidence": {
            "acute_mi": {
                "age_rates": {0: 0, 45: 120000},
                "sex_ratio_female": 1.0,
                "event_type": "acute_disease_onset",
                "always_hospitalize": True,
                "risk_factors": risk_factors,
            }
        },
        "unknown_conditions": {"min_age": 200, "base_rate": 0.0, "age_factor": 0.0, "patterns": []},
    }


def _events(demo: dict, trials: int = 400, **person: object) -> int:
    count = 0
    for seed in range(trials):
        registry = PopulationRegistry()
        fields = {"age": 55, "sex": "M", "date_of_birth": date(1969, 1, 1), **person}
        registry.persons["POP-000001"] = PersonRecord(person_id="POP-000001", household_id="HH-001", **fields)
        rng = np.random.default_rng(seed)
        count += len(generate_monthly_events(registry, 2024, 3, rng, demo=demo, country="US"))
    return count


@pytest.mark.parametrize("country", _COUNTRIES)
def test_every_shipped_list_compiles_and_names_only_evaluated_conditions(country: str) -> None:
    demo = load_demographics(country)
    compiled = incidence_risk_factors(demo)
    assert compiled, f"{country}: no disease has a risk factor"
    written = {d for d, spec in demo["disease_incidence"].items() if spec.get("risk_factors")}
    assert set(compiled) == written
    for factors in compiled.values():
        for entry in factors.entries:
            assert entry.condition is None or resolve_person_risk_condition(entry.condition) is not None


def test_the_same_seed_gives_no_fewer_events_to_a_person_a_condition_holds_for() -> None:
    demo = _demo([{"condition": "ckd", "multiplier": 3.0}])
    without, with_ckd = _events(demo), _events(demo, chronic_conditions=["N18"])
    assert 20 <= without <= 60  # 10 % of 400
    assert with_ckd > 2 * without


def test_a_by_table_gives_the_level_its_multiplier_and_the_others_the_rest() -> None:
    demo = _demo([{"by": "occupation", "multipliers": {"construction": 3.0}, "otherwise": 0.0}])
    assert _events(demo, occupation="office") == 0
    assert _events(demo, occupation="construction") > 80


def test_the_factors_multiply_before_the_recurrence_multiplier_and_in_the_order_written() -> None:
    from clinosim.modules.population._demographics import _disease_monthly_rate_from_locale

    demo = load_demographics("US")
    entry = demo["disease_incidence"]["acute_mi"]
    person = PersonRecord(
        person_id="POP-000001",
        household_id="HH-001",
        age=70,
        sex="M",
        date_of_birth=date(1955, 1, 1),
        chronic_conditions=["I10", "E11.9", "I25"],
        smoking_status="former",
        bmi=33.0,
    )
    base = _disease_monthly_rate_from_locale(person, 1, entry["age_rates"], entry["sex_ratio_female"], {})
    listed = [(f.get("condition") or f["by"], f) for f in entry["risk_factors"]]
    expected = base
    for name, factor in listed:
        if name == "smoking_status":
            expected *= factor["multipliers"].get("former", 1.0)
        elif name in {"hypertension", "diabetes", "coronary_heart_disease", "obesity"}:
            expected *= factor["multiplier"]
    assert incidence_risk_factors(demo)["acute_mi"].apply(base, person, {}) == expected
    assert expected > base


@pytest.mark.parametrize(
    ("risk_factors", "message"),
    [
        (
            [{"condition": "no_such", "multiplier": 2.0}],
            r"demographics.yaml \(T\): disease_incidence.acute_mi.risk_factors\[0\]",
        ),
        ([{"condition": "sepsis", "multiplier": 2.0}], "is not evaluated yet"),
        ([{"by": "smoking_status", "multipliers": {"sometimes": 2.0}}], "are not levels of 'smoking_status'"),
    ],
)
def test_a_wrong_line_stops_the_run_before_anything_is_drawn(risk_factors: list[dict], message: str) -> None:
    demo = {**_demo(risk_factors), "lifestyle_distribution": {"smoking": {"M": {"never": 1.0, "current": 0.0}}}}
    with pytest.raises(ValueError, match=message):
        generate_monthly_events(PopulationRegistry(), 2024, 1, np.random.default_rng(0), demo=demo, country="US")
    with pytest.raises(ValueError, match=message):
        generate_population(10, "US", np.random.default_rng(0), demo={**load_demographics("US"), **demo})


@pytest.mark.parametrize("country", _COUNTRIES)
def test_alcohol_dependence_doubles_the_rate_of_a_fall_from_height(country: str) -> None:
    """The person holds ``F10.20``, the code the population gives; a bare ``F10`` never matched it (Issue #5397)."""
    factors = incidence_risk_factors(load_demographics(country))["fall_from_height"]
    fields = {"age": 40, "sex": "M", "date_of_birth": date(1985, 1, 1), "occupation": "construction"}
    sober = PersonRecord(person_id="POP-000001", household_id="HH-001", **fields)
    dependent = PersonRecord(person_id="POP-000002", household_id="HH-001", chronic_conditions=["F10.20"], **fields)
    assert factors.apply(1.0, dependent, {}) == 2.0 * factors.apply(1.0, sober, {})


def test_the_removed_table_stops_the_run_instead_of_being_ignored() -> None:
    demo = {**_demo([]), "disease_risk_multipliers": {"acute_mi": {"I10": 1.5}}}
    with pytest.raises(ValueError, match="disease_risk_multipliers is no longer read"):
        incidence_risk_factors(demo)


@pytest.mark.parametrize("country", _COUNTRIES)
def test_the_levels_of_a_country_are_the_ones_its_people_can_have(country: str) -> None:
    demo = load_demographics(country)
    levels = _risk_factor_levels(demo)
    assert levels["smoking_status"] == {"never", "former", "current"}
    rng = np.random.default_rng(5)
    drawn = {_sample_occupation(demo, age, "M", rng) for age in range(0, 95) for _ in range(40)}
    assert drawn <= levels["occupation"], sorted(drawn - levels["occupation"])


@pytest.mark.parametrize("country", _COUNTRIES)
def test_the_tables_of_a_country_are_keyed_by_one_kind_of_id(country: str) -> None:
    demo = load_demographics(country)
    diseases, chronic = set(demo["disease_incidence"]), set(demo["chronic_prevalence"])
    lifestyle = demo.get("lifestyle_risk_multipliers") or {}
    keys = {
        key
        for table in (
            lifestyle.get("smoking") or {},
            {k: v for k, v in (lifestyle.get("bmi") or {}).items() if k != "thresholds"},
        )
        for by_level in table.values()
        for key in by_level
    }
    assert keys <= chronic, f"lifestyle_risk_multipliers is keyed by chronic codes; found {sorted(keys - chronic)}"
    assert not (keys & diseases)
    emergency = {n for n, spec in load_all_encounter_conditions().items() if spec.get("encounter_type") == "emergency"}
    occupation = set(demo.get("occupation_risk_multipliers") or {})
    assert occupation <= emergency, (
        f"occupation_risk_multipliers is keyed by emergency conditions; found {sorted(occupation - emergency)}"
    )
    assert not ({"disease_risk_multipliers"} & set(demo))


def test_obesity_means_the_same_bmi_in_the_condition_and_in_the_us_bmi_classes() -> None:
    """The obesity lines of the incidence were rows of the US ``bmi.obese`` class; the condition ``obesity``
    reads ``condition_thresholds.yaml``. The two limits are one number."""
    us = load_demographics("US")["lifestyle_risk_multipliers"]["bmi"]["thresholds"]["obese"]
    assert us == load_condition_thresholds().obesity_bmi_from
