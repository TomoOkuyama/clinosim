"""Output gaps of the cohort reviews (Issues #4764, #4765): sig doses, one-time dose notation, supply quantity."""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.lib.sig_dose import sig_dose_quantity
from clinosim.modules.output.fhir_r4.lib.supply import supply_quantity
from clinosim.modules.output.fhir_r4.lib.text_notation import administration_text_notation
from clinosim.modules.output.fhir_r4.medications.medications import _state_supply_quantity


@pytest.mark.unit
@pytest.mark.parametrize(
    ("instruction", "value", "code", "unit"),
    [
        ("1 drop in the affected eye", 1, "[drp]", "滴"),
        ("2 drops each eye", 2, "[drp]", "滴"),
        ("1 cm ribbon each eye", 1, "cm", "cm"),
    ],
)
def test_sig_states_its_amount(instruction: str, value: int, code: str, unit: str) -> None:
    quantity = sig_dose_quantity(instruction, "JP")
    assert quantity is not None
    assert (quantity["value"], quantity["code"], quantity["unit"]) == (value, code, unit)


@pytest.mark.unit
def test_sig_without_a_number_states_none() -> None:
    assert sig_dose_quantity("external use, once daily", "US") is None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("800mg", "800mg 1回"),
        ("10.0mL", "10mL 1回"),
        ("10.0u", "10単位 1回"),
        ("1% 2mL", "1% 2mL 1回"),
        ("500mg 1日3回", "500mg 1日3回"),
        ("80mL/h 持続投与", "80mL/h 持続投与"),
    ],
)
def test_jp_administration_reads_as_one_dose(text: str, expected: str) -> None:
    assert administration_text_notation(text, "JP") == expected


@pytest.mark.unit
def test_us_administration_text_is_unchanged() -> None:
    assert administration_text_notation("800mg", "US") == "800mg"


def _prescription(code: str) -> dict:
    return {
        "dosageInstruction": [
            {
                "doseAndRate": [{"doseQuantity": {"value": 2, "unit": code, "code": code}}],
                "timing": {"repeat": {"frequency": 3, "period": 1, "periodUnit": "d"}},
            }
        ],
        "dispenseRequest": {"expectedSupplyDuration": {"value": 7}},
    }


@pytest.mark.unit
def test_prescription_states_the_quantity_of_its_supply() -> None:
    resource = _prescription("{tablet}")
    _state_supply_quantity(resource)
    assert resource["dispenseRequest"]["quantity"] == {"value": 42, "unit": "{tablet}", "code": "{tablet}"}
    assert supply_quantity(resource, 7) == resource["dispenseRequest"]["quantity"]


@pytest.mark.unit
def test_as_needed_medicine_has_no_dispense_quantity() -> None:
    resource = _prescription("{tablet}")
    resource["dosageInstruction"][0]["asNeededBoolean"] = True
    _state_supply_quantity(resource)
    assert "quantity" not in resource["dispenseRequest"]


@pytest.mark.unit
def test_drops_are_not_dispensed_as_a_count() -> None:
    resource = _prescription("[drp]")
    _state_supply_quantity(resource)
    assert "quantity" not in resource["dispenseRequest"]
    assert supply_quantity(resource, 7) is None


@pytest.mark.unit
@pytest.mark.parametrize("unit", ["mg", "ug", "[iU]"])
def test_a_dose_that_does_not_count_a_product_states_no_quantity(unit: str) -> None:
    resource = _prescription(unit)
    _state_supply_quantity(resource)
    assert "quantity" not in resource["dispenseRequest"]
