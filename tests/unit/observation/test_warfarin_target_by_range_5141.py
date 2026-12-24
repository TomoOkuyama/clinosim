"""Issue #5141: a patient on warfarin is managed to the middle of their therapeutic range.

The target INR follows the country, age and anticoagulation indication of the patient (the row of
``therapeutic_ranges`` the reading's reference range and the evaluation read), so a Japanese patient
aged 70 or over, whose range is 1.6 to 2.6, is not drawn around the US centre of 2.5.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.observation.true_labs import _warfarin_target
from clinosim.modules.physiology.engine import derive_lab_values
from clinosim.types.clinical import PhysiologicalState

pytestmark = pytest.mark.unit


def _on_warfarin(country: str, age: int) -> SimpleNamespace:
    return SimpleNamespace(address=SimpleNamespace(country=country), age=age, chronic_conditions=[])


def test_target_is_the_middle_of_the_countrys_range() -> None:
    assert _warfarin_target(_on_warfarin("US", 80)) == pytest.approx(2.5)
    assert _warfarin_target(_on_warfarin("JP", 50)) == pytest.approx(2.5)
    assert _warfarin_target(_on_warfarin("JP", 75)) == pytest.approx(2.1)


def test_derived_inr_centres_on_the_target() -> None:
    state = PhysiologicalState()
    default = derive_lab_values(state, sex="M", age=75, on_warfarin=True)["PT_INR"]
    targeted = derive_lab_values(state, sex="M", age=75, on_warfarin=True, warfarin_target=2.1)["PT_INR"]
    assert targeted == pytest.approx(default - 0.4)
