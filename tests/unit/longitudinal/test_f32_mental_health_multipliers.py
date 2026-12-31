"""The somatic-comorbidity risk factors of the depression and anxiety onset files: which conditions
multiply the yearly rate, and by how much (the values of the retired ``_mental_health_onset_multiplier``
helper, written as ``risk_factors`` lines since Issue #5361)."""

from __future__ import annotations

import pytest

from clinosim.codes.valuesets import concept_group
from clinosim.modules.longitudinal.loader import load_attribute_specs

pytestmark = pytest.mark.unit


def _multipliers(body) -> dict[str, float]:
    return {entry.condition: entry.multiplier for entry in body.risk_factors}


@pytest.mark.parametrize("attribute_id", ["f32_onset", "f33_onset"])
def test_depression_onset_risk_factors(attribute_id: str) -> None:
    assert _multipliers(load_attribute_specs()[attribute_id].body) == {
        "diabetes": 2.0,
        "heart_failure": 2.0,
        "malignancy": 2.5,
        "stroke_sequelae": 2.0,
    }


def test_anxiety_onset_risk_factors() -> None:
    """Lower multipliers than depression, and none after a stroke (the retired table had none)."""
    assert _multipliers(load_attribute_specs()["f41_1_onset"].body) == {
        "diabetes": 1.5,
        "heart_failure": 1.5,
        "malignancy": 2.0,
    }


def test_the_conditions_select_the_codes_the_former_code_lists_selected() -> None:
    """The former lines listed code prefixes (``E10``/``E11``, ``I50``, ``C``) and two exact codes
    (``I69.1``, ``I69.3``); the value sets hold the same codes. ``diabetes`` also has ``E13``, a code no
    locale gives a person."""
    assert set(concept_group("diabetes").members) == {"E10", "E11", "E13"}
    assert set(concept_group("heart_failure").members) == {"I50"}
    assert set(concept_group("malignancy").members) == {"C"}
    assert set(concept_group("stroke_sequelae").members) == {"I69.1", "I69.3"}
