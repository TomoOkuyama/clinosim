"""Reference values flagged during the YAML header review (Issue #4849).

One clinical threshold is one value everywhere it is read; a country figure copied from the
other country is replaced by a figure of its own.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.eval.axes.clinical import _CONDITION_LAB_PAIRINGS
from clinosim.modules.metabolic.e66_coding import e66_coding_rate
from clinosim.modules.observation.findings import clinical_finding, exit_threshold

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3] / "clinosim"


def _yaml(rel: str) -> dict:
    return load_data_yaml(_ROOT / rel)


def test_fever_threshold_is_one_value_across_files() -> None:
    """Every file that says "fever" at 38.0 reads the finding's value; 37.5 is only the exit line."""
    fever = clinical_finding("fever")
    assert fever.threshold == 38.0
    assert exit_threshold("fever") == fever.threshold - fever.exit_margin == 37.5
    assert _yaml("modules/renal/reference_data/aki_response.yaml")["fever_celsius"] == fever.threshold
    assert (
        _yaml("modules/immunization/reference_data/vaccination_precautions.yaml")["febrile_celsius"] == fever.threshold
    )
    assert (
        _yaml("modules/order/reference_data/antibiotic_step_down.yaml")["criteria"]["ssti_no_systemic_signs"][
            "temperature_max_celsius"
        ]
        == fever.threshold
    )


def _pairing(name: str):
    return next(p for p in _CONDITION_LAB_PAIRINGS if p.name == name)


def test_pneumonia_wbc_band_starts_at_the_sirs_limit() -> None:
    assert _pairing("bacterial_pneumonia_wbc").expected_band[0] == 12.0


def test_anaemia_hemoglobin_limit_is_the_higher_who_cutoff() -> None:
    """The permissive limit is the male cutoff (13 g/dL): no true anaemia of either sex is flagged."""
    assert _pairing("anemia_hgb").expected_band[1] == 13.0


def test_jp_e66_rates_are_not_a_copy_of_the_us_rates() -> None:
    for bmi in (27.0, 32.0, 37.0, 42.0):
        jp, us = e66_coding_rate(bmi, "JP"), e66_coding_rate(bmi, "US")
        assert jp != us
        assert jp < us  # Japanese records code obesity less often (2.3 % of BMI >= 25)


def test_jp_card_holding_rates_follow_the_published_age_pattern() -> None:
    """MIC / Digital Agency, end of September 2025: the 70s are not the peak; 60-64 and 75-79 are."""
    cfg = _yaml("locale/jp/identity.yaml")["card_holding_rate"]
    assert cfg["70-79"] < cfg["60-69"] + 0.05
    assert cfg["70-79"] < 0.90
    assert cfg["80+"] > 0.75
