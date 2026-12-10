"""US heavy-drinker share is the alcohol use disorder prevalence (Issue #4766).

A `heavy` drinker carries the F10.20 Condition, so the share of `heavy` in
`lifestyle_distribution.alcohol` is the cohort's alcohol use disorder
prevalence. NSDUH 2024 (via NIAAA, "Alcohol Use Disorder (AUD) in the United
States: Age Groups and Demographic Characteristics"): past-year AUD in 12.9 %
of men and 8.0 % of women aged 18 and older (10.3 % overall). The YAML had
20 % / 12 % (about 16 % of adults), above the 5-12 % band of
`scripts/verify_medical_stats.py` on every seed.
"""

from __future__ import annotations

from clinosim.locale.loaders.demographics import load_demographics

NSDUH_2024_AUD_MALE = 0.129
NSDUH_2024_AUD_FEMALE = 0.080
TOLERANCE = 0.01


def test_us_heavy_share_matches_nsduh_aud_by_sex() -> None:
    alcohol = load_demographics("US")["lifestyle_distribution"]["alcohol"]
    assert abs(alcohol["male"]["heavy"] - NSDUH_2024_AUD_MALE) <= TOLERANCE
    assert abs(alcohol["female"]["heavy"] - NSDUH_2024_AUD_FEMALE) <= TOLERANCE


def test_us_alcohol_distributions_sum_to_one() -> None:
    alcohol = load_demographics("US")["lifestyle_distribution"]["alcohol"]
    for sex in ("male", "female"):
        assert abs(sum(alcohol[sex].values()) - 1.0) < 1e-9
