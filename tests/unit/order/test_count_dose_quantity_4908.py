"""Issue #4908: an order written in tablets or capsules carries that count as its dose, so its
administrations and request state an amount."""

from __future__ import annotations

import pytest

from clinosim.codes.ucum import ucum_code
from clinosim.modules.order.engine import parse_dose_string

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "quantity", "unit"),
    [
        ("1 tablet PO daily", 1.0, "tablet"),
        ("2 tablets PO BID", 2.0, "tablet"),
        ("1 capsule PO daily", 1.0, "capsule"),
        ("2 caps PO TID", 2.0, "capsule"),
    ],
)
def test_a_count_of_tablets_or_capsules_is_a_dose(text: str, quantity: float, unit: str) -> None:
    parsed = parse_dose_string(text)
    assert parsed["dose_quantity"] == quantity
    assert parsed["dose_unit"] == unit
    assert parsed["route"] == "PO"


def test_a_mass_dose_is_unchanged() -> None:
    parsed = parse_dose_string("500mg PO daily")
    assert (parsed["dose_quantity"], parsed["dose_unit"]) == (500.0, "mg")


def test_the_count_units_have_ucum_annotation_codes() -> None:
    assert ucum_code("tablet") == "{tablet}"
    assert ucum_code("capsule") == "{capsule}"
