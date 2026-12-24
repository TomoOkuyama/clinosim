"""A visit a chronic condition schedules is coded by that condition (Issue #4693)."""

from __future__ import annotations

import pytest

from clinosim.locale.loaders.demographics import map_diagnosis_code
from clinosim.modules.encounter.protocol import condition_schedule, load_encounter_condition
from clinosim.simulator.outpatient import _visit_diagnosis_code

pytestmark = pytest.mark.unit


def test_injection_visit_is_coded_by_its_m17_trigger() -> None:
    trigger = condition_schedule("orthopedic_injection").chronic_condition
    assert trigger == "M17"
    code = _visit_diagnosis_code("orthopedic_injection", "", "protocol_visit")
    assert code == trigger
    assert load_encounter_condition("orthopedic_injection")["icd10_code"] == "Z51.89"


@pytest.mark.parametrize(("country", "expected"), [("US", "M17.9"), ("JP", "M17.9")])
def test_injection_visit_carries_the_m17_code_of_the_locale(country: str, expected: str) -> None:
    code = _visit_diagnosis_code("orthopedic_injection", "", "protocol_visit")
    assert map_diagnosis_code(code, country) == map_diagnosis_code("M17", country) == expected


def test_protocol_without_chronic_trigger_keeps_its_icd10_code() -> None:
    # A smoking-status trigger names no chronic condition.
    assert condition_schedule("smoking_cessation").chronic_condition is None
    expected = load_encounter_condition("smoking_cessation")["icd10_code"]
    assert _visit_diagnosis_code("smoking_cessation", "", "protocol_visit") == expected
