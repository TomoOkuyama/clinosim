"""US adult obesity and current smoking shares match their sources (Issue #4773).

The BMI distribution is the cohort's measured obesity prevalence (the E66
Condition is recorded for only part of it, Issue #4776) and `current` smokers
carry F17.210, so the `current` smoking share is the tobacco-use prevalence.

NCHS Data Brief 508 (NHANES August 2021-August 2023): obesity (BMI >= 30) in
39.2 % of men and 41.3 % of women aged 20 and older (40.3 % overall).
CDC Office on Smoking and Health, "Tobacco Product Use Among Adults, United
States, 2022" (NHIS): 13.2 % of men and 10.0 % of women currently smoke
cigarettes (11.6 % overall). The YAML had a BMI mean of 29.0 / 29.5 (43 % / 47 %
obese) and `current` 0.22 / 0.15, so 77 % of adults carried E66 (every
BMI >= 25 was coded then) and 19 % F17.210.
"""

from __future__ import annotations

from statistics import NormalDist

from clinosim.locale.loaders.demographics import load_demographics

NHANES_2021_2023_OBESE = {"male": 0.392, "female": 0.413}
NHIS_2022_CURRENT_SMOKING = {"male": 0.132, "female": 0.100}
OBESE_BMI = 30.0


def _obese_share(sex: str) -> float:
    bmi = load_demographics("US")["physiology"]["bmi"][sex]
    return 1.0 - NormalDist(bmi["mean"], bmi["std"]).cdf(OBESE_BMI)


def test_us_obese_share_matches_nhanes_by_sex() -> None:
    for sex, expected in NHANES_2021_2023_OBESE.items():
        assert abs(_obese_share(sex) - expected) <= 0.01, sex


def test_us_current_smoking_matches_nhis_by_sex() -> None:
    smoking = load_demographics("US")["lifestyle_distribution"]["smoking"]
    for sex, expected in NHIS_2022_CURRENT_SMOKING.items():
        assert abs(smoking[sex]["current"] - expected) <= 0.005, sex


def test_us_smoking_distributions_sum_to_one() -> None:
    smoking = load_demographics("US")["lifestyle_distribution"]["smoking"]
    for sex in ("male", "female"):
        assert abs(sum(smoking[sex].values()) - 1.0) < 1e-9
