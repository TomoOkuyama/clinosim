"""JP population has its own smoking and alcohol rates (Issue #4880).

Without a JP ``lifestyle_distribution`` the generic fallback gave current
smoking 15 % for both sexes and 10 % ``heavy`` drinkers (each carries the
F10.2 Condition). Sources: MHLW National Health and Nutrition Survey 2024
(令和6年国民健康・栄養調査結果の概要, Fig. 16): current habitual smokers aged
20+ 24.5 % of men, 6.5 % of women; Osaki et al., Alcohol Alcohol
2016;51:465-73 (2013 national survey): lifetime ICD-10 alcohol dependence
1.9 % of men, 0.2 % of women.
"""

from __future__ import annotations

from clinosim.locale.loaders.demographics import load_demographics

TOL = 0.005


def test_jp_current_smoking_matches_nhns_2024_by_sex() -> None:
    smoking = load_demographics("JP")["lifestyle_distribution"]["smoking"]
    assert abs(smoking["male"]["current"] - 0.245) <= TOL
    assert abs(smoking["female"]["current"] - 0.065) <= TOL


def test_jp_heavy_alcohol_matches_osaki_dependence_by_sex() -> None:
    alcohol = load_demographics("JP")["lifestyle_distribution"]["alcohol"]
    assert abs(alcohol["male"]["heavy"] - 0.019) <= TOL
    assert abs(alcohol["female"]["heavy"] - 0.002) <= TOL


def test_jp_lifestyle_distributions_sum_to_one() -> None:
    lifestyle = load_demographics("JP")["lifestyle_distribution"]
    for behavior in ("smoking", "alcohol"):
        for sex in ("male", "female"):
            assert abs(sum(lifestyle[behavior][sex].values()) - 1.0) < 1e-9
