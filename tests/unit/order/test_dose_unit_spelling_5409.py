"""The unit of insulin and heparin is written "U" however the dose text spells it."""

from __future__ import annotations

import pytest

from clinosim.modules.order.engine import parse_dose_string

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "quantity", "unit"),
    [
        ("10 units IV", 10.0, "U"),
        ("10 unit IV", 10.0, "U"),
        ("5000U SC q8h", 5000.0, "U"),
        ("10U", 10.0, "U"),
        ("80 U/kg IV bolus, then 18 U/kg/h infusion", 80.0, "U/kg"),
        ("0.1 U/kg/h continuous infusion", 0.1, "U/kg/h"),
        ("1000IU", 1000.0, "IU"),
        ("500mg PO BID", 500.0, "mg"),
    ],
)
def test_the_unit_is_spelled_one_way(text: str, quantity: float, unit: str) -> None:
    parsed = parse_dose_string(text)
    assert (parsed["dose_quantity"], parsed["dose_unit"]) == (quantity, unit)
