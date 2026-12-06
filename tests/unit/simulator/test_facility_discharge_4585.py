"""Issue #4585: a live discharge the state allows home may go on to a nursing
facility, from what the record shows (age, discharge Barthel, marital status),
at a country share set in ``locale/<cc>/care_practice.yaml``."""

from __future__ import annotations

import pytest

from clinosim.locale.loader import load_care_practice
from clinosim.seeding import facility_discharge_seed
from clinosim.simulator.discharge_gate import facility_discharge_probability, sent_to_facility


@pytest.mark.parametrize("country", ["US", "JP"])
def test_config_is_ascending_and_positive(country):
    cfg = load_care_practice(country).discharge_facility
    ages = [b.min_age for b in cfg.age_bands]
    assert ages == sorted(ages) and len(set(ages)) == len(ages)
    maxes = [s.max for s in cfg.barthel_steps]
    assert maxes[-1] is None and maxes[:-1] == sorted(maxes[:-1])
    assert all(b.expected_compound > 0 for b in cfg.age_bands)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_age_below_first_band_is_never_sent(country):
    cfg = load_care_practice(country).discharge_facility
    age = cfg.age_bands[0].min_age - 1
    assert facility_discharge_probability(age, 20, "W", country) == 0.0
    assert not sent_to_facility("ENC-X", age, 20, "W", country)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_probability_follows_the_recorded_function_and_household(country):
    age = 80
    dependent = facility_discharge_probability(age, 30, "W", country)
    independent = facility_discharge_probability(age, 100, "W", country)
    assert dependent > independent > 0
    # married lowers it against widowed at the same function
    assert facility_discharge_probability(age, 70, "M", country) < facility_discharge_probability(age, 70, "W", country)
    # the band's rate, scaled by the record's weight over the band's expected weight
    cfg = load_care_practice(country).discharge_facility
    band = [b for b in cfg.age_bands if b.min_age <= 70][-1]
    weight = 1.0 * cfg.marital_default_weight  # Barthel 61-80 weighs 1.0, widowed the default
    assert facility_discharge_probability(70, 70, "W", country) == pytest.approx(
        band.rate * weight / band.expected_compound
    )
    # an unrecorded Barthel carries the neutral weight, not a facility reason
    unknown = facility_discharge_probability(age, None, "W", country)
    assert independent < unknown < dependent


@pytest.mark.parametrize("country", ["US", "JP"])
def test_probability_respects_the_cap(country):
    cap = load_care_practice(country).discharge_facility.probability_cap
    assert facility_discharge_probability(100, 0, "W", country) <= cap


def test_draw_is_a_function_of_the_encounter_only():
    seed = facility_discharge_seed("ENC-1")
    assert seed == facility_discharge_seed("ENC-1") != facility_discharge_seed("ENC-2")
    a = [sent_to_facility(f"ENC-{i}", 88, 30, "W", "US") for i in range(200)]
    assert a == [sent_to_facility(f"ENC-{i}", 88, 30, "W", "US") for i in range(200)]


def test_draw_rate_matches_the_probability():
    """Fixed encounter ids, so the count is reproducible; the bound is wide
    enough for a binomial of 4000 at the stated probability (5 sigma)."""
    p = facility_discharge_probability(88, 30, "W", "US")
    n = 4000
    hits = sum(sent_to_facility(f"ENC-RATE-{i}", 88, 30, "W", "US") for i in range(n))
    sigma = (p * (1 - p) / n) ** 0.5
    assert abs(hits / n - p) < 5 * sigma


def test_a_facility_discharge_by_record_is_an_improved_outcome_not_a_deterioration():
    from clinosim.modules.encounter.discharge_outcome import discharge_outcome

    base = {"discharge_disposition": "snf", "clinical_course_archetype": "gradual_deterioration"}
    assert discharge_outcome({**base, "discharge_facility_by_record": True}) == "improved"
    assert discharge_outcome({**base, "discharge_facility_by_record": False}) == "worsened"


def test_facility_by_record_line_exists_in_both_languages_and_does_not_say_unsafe():
    from clinosim.locale.i18n import t

    en = t("nursing_admission_status.facility_by_record_line", "en", disposition="X")
    ja = t("nursing_admission_status.facility_by_record_line", "ja", disposition="X")
    assert "safe for home" not in en and "X" in en
    assert "X" in ja and "自宅退院の基準は満たさず" not in ja
    assert "Not yet safe for home" in t("nursing_admission_status.continued_care_line", "en", disposition="X")
