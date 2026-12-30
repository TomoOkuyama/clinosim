"""Marrow suppression of a GemNabP cycle and the neutrophil count (Issues #4687, #4688).

The ABRAXANE label (openFDA set id 24d10449-2936-4cd3-b7db-a7683db721e4, 6.1 Table 9) gives, for the
patients on ABRAXANE plus gemcitabine, laboratory-detected neutropenia in 73% (Grades 1-4) and 38%
(Grade 3-4) and thrombocytopenia in 74% and 13%, over a median treatment of 3.9 months. The profile
reproduces these rates for the typical patient when the deepest cycle day is reached.
"""

from __future__ import annotations

from statistics import NormalDist

import pytest

from clinosim.modules.physiology.chemo_myelosuppression import is_marrow_profile_known, marrow_suppression
from clinosim.modules.physiology.engine import derive_lab_values
from clinosim.modules.physiology.neutrophil_count import neutrophil_fraction
from clinosim.types.clinical import PhysiologicalState

pytestmark = pytest.mark.unit

_PROFILE = "gemcitabine_nab_paclitaxel"
_NEUTROPHILS = 7000 * 0.65  # /uL of a patient at the baseline white-cell count
_PLATELETS = 250.0  # 10^3/uL


def _state(infl: float = 0.0) -> PhysiologicalState:
    return PhysiologicalState(
        inflammation_level=infl,
        renal_function=1.0,
        cardiac_function=1.0,
        hepatic_function=1.0,
        anemia_level=0.0,
        coagulation_status=0.0,
        volume_status=0.0,
        perfusion_status=1.0,
        ph_status=0.0,
        respiratory_fraction=0.0,
        anion_gap_status=0.0,
        glucose_status=0.0,
        sodium_status=0.0,
        glycemic_control=None,
    )


def _scores(n: int = 2001) -> list[float]:
    """Standard-normal quantiles at equal probability steps: the population, without a random draw."""
    return [NormalDist().inv_cdf((i + 0.5) / n) for i in range(n)]


def _share(values: list[float], below: float) -> float:
    return sum(1 for v in values if v < below) / len(values)


def test_day_15_counts_reproduce_the_label_rates() -> None:
    neutrophils = [_NEUTROPHILS * marrow_suppression(_PROFILE, 2, 15, (z, 0.0)).neutrophil for z in _scores()]
    platelets = [_PLATELETS * marrow_suppression(_PROFILE, 2, 15, (0.0, z)).platelet for z in _scores()]
    assert _share(neutrophils, 1000) == pytest.approx(0.38, abs=0.02)  # Grade 3-4 neutropenia
    assert _share(neutrophils, 2500) == pytest.approx(0.73, abs=0.02)  # below the usual range, any grade
    assert _share(platelets, 50) == pytest.approx(0.13, abs=0.02)  # Grade 3-4 thrombocytopenia
    assert _share(platelets, 150) == pytest.approx(0.74, abs=0.02)  # below the usual range, any grade


def test_the_nadir_deepens_over_the_cycle_and_a_first_cycle_starts_untouched() -> None:
    scores = (1.0, 1.0)
    first = marrow_suppression(_PROFILE, 1, 1, scores)
    assert first.neutrophil == 1.0 and first.platelet == 1.0
    day1, day8, day15 = (marrow_suppression(_PROFILE, 2, d, scores) for d in (1, 8, 15))
    assert 1.0 > day1.neutrophil > day8.neutrophil > day15.neutrophil
    assert 1.0 > day1.platelet > day8.platelet > day15.platelet


def test_a_delayed_day_1_recovers_with_the_days_waited() -> None:
    scores = (2.0, 2.0)
    now = marrow_suppression(_PROFILE, 2, 1, scores)
    later = marrow_suppression(_PROFILE, 2, 1, scores, waited_days=7)
    assert later.neutrophil > now.neutrophil and later.platelet > now.platelet


def test_a_more_sensitive_patient_falls_further() -> None:
    low = marrow_suppression(_PROFILE, 2, 15, (-1.0, -1.0))
    high = marrow_suppression(_PROFILE, 2, 15, (1.0, 1.0))
    assert high.neutrophil < low.neutrophil and high.platelet < low.platelet


def test_the_regimen_names_a_known_profile() -> None:
    from clinosim.locale.loader import load_chemo_regimens

    assert is_marrow_profile_known(_PROFILE)
    assert load_chemo_regimens()["regimens"]["GemNabP"]["myelosuppression_profile"] == _PROFILE


def test_no_suppression_leaves_the_blood_count_as_it_was() -> None:
    plain = derive_lab_values(_state(), sex="M", age=60, hour=10)
    none = derive_lab_values(_state(), sex="M", age=60, hour=10, marrow_suppression=None)
    assert plain == none
    assert plain["Plt"] == _PLATELETS


def test_the_suppression_lowers_neutrophils_white_cells_and_platelets_together() -> None:
    base = derive_lab_values(_state(), sex="M", age=60, hour=10)
    cut = derive_lab_values(
        _state(), sex="M", age=60, hour=10, marrow_suppression=marrow_suppression(_PROFILE, 2, 15, (1.5, 1.5))
    )
    assert cut["ANC"] < base["ANC"] and cut["Plt"] < base["Plt"] and cut["WBC"] < base["WBC"]
    # The white-cell count is the neutrophils plus the other white cells, which fall less.
    assert cut["WBC"] > cut["ANC"]
    assert cut["WBC"] / base["WBC"] > cut["ANC"] / base["ANC"]
    for name in ("Hb", "Hct", "Creatinine"):
        assert cut[name] == base[name]


def test_the_neutrophil_count_is_the_white_cell_count_times_the_share() -> None:
    for infl in (0.0, 0.4, 0.7):
        labs = derive_lab_values(_state(infl), sex="F", age=55, hour=10)
        assert labs["ANC"] == pytest.approx(labs["WBC"] * neutrophil_fraction(infl))
    # StatPearls "Neutrophilia": 60% to 70% of the white cells, ANC 2500 to 7000 /uL.
    healthy = derive_lab_values(_state(0.0), sex="M", age=40, hour=10)
    assert 0.60 <= healthy["ANC"] / healthy["WBC"] <= 0.70
    assert 2500 <= healthy["ANC"] <= 7000
    assert neutrophil_fraction(1.0) > neutrophil_fraction(0.0)


# Label rates of the other regimens (Issue #4712): (profile, deepest cycle day, grade 3-4 neutropenia,
# any-grade neutropenia or None, grade 3-4 thrombocytopenia, any-grade thrombocytopenia or None).
_LABEL_RATES = [
    ("folfox", 1, 0.41, 0.79, 0.02, 0.77),  # oxaliplatin label Table 7
    ("carboplatin_pemetrexed", 21, 0.19, 0.41, 0.08, 0.29),  # ALIMTA label Table 3 (KEYNOTE-189)
    ("temozolomide", 26, 0.14, None, 0.19, None),  # TEMODAR label Table 5 (grade 3-4 only)
]


@pytest.mark.parametrize(("profile", "day", "n34", "nany", "p34", "pany"), _LABEL_RATES)
def test_other_regimens_reproduce_their_label_rates_at_the_deepest_depth(
    profile: str, day: int, n34: float, nany: float | None, p34: float, pany: float | None
) -> None:
    assert is_marrow_profile_known(profile)
    # The deepest depth of a profile is 1 (FOLFOX lists only the Day 1 count, depth below 1, so its
    # sensitivities are compared at depth 1 by dividing the log-fall back out).
    from clinosim.modules.physiology import chemo_myelosuppression as m

    depth = m._depth(m._load_profiles()[profile], 2, day, 0)
    scale = 1.0 / depth
    neutrophils = [_NEUTROPHILS * marrow_suppression(profile, 2, day, (z, 0.0)).neutrophil ** scale for z in _scores()]
    platelets = [_PLATELETS * marrow_suppression(profile, 2, day, (0.0, z)).platelet ** scale for z in _scores()]
    assert _share(neutrophils, 1000) == pytest.approx(n34, abs=0.02)
    assert _share(platelets, 50) == pytest.approx(p34, abs=0.02)
    if nany is not None and pany is not None:
        assert _share(neutrophils, 2500) == pytest.approx(nany, abs=0.02)
        assert _share(platelets, 150) == pytest.approx(pany, abs=0.02)


def test_the_regimens_name_their_profiles() -> None:
    from pathlib import Path

    import yaml

    regimens = yaml.safe_load(Path("clinosim/locale/shared/chemo_regimens.yaml").read_text())["regimens"]
    named = {k: v.get("myelosuppression_profile") for k, v in regimens.items()}
    assert named["FOLFOX"] == "folfox"
    assert named["CarboPem"] == "carboplatin_pemetrexed"
    assert named["Temozolomide_stupp"] == "temozolomide"
    assert all(is_marrow_profile_known(p) for p in named.values() if p)
