"""Issue #4439: a FOLFOX cycle is one regimen with a source for every dose: the
Day 1 of the US oxaliplatin label (oxaliplatin 85 mg/m2 and leucovorin 200
mg/m2 over 120 minutes at the same time, fluorouracil 400 mg/m2 bolus, then 600
mg/m2 over 22 hours), which the Japanese ELPLAT insert quotes. The leucovorin 400
mg/m2 and the 46-hour infusion of another regimen are not mixed in."""

from __future__ import annotations

import pytest

from clinosim.locale.loader import chemo_orders_of_day, load_chemo_regimens

pytestmark = pytest.mark.unit


def _folfox() -> list[dict]:
    return chemo_orders_of_day(load_chemo_regimens()["regimens"]["FOLFOX"], 1)


def test_the_folfox_doses_are_those_of_the_label() -> None:
    assert [(e["drug_id"], e["dose"], e.get("infusion_hours")) for e in _folfox()] == [
        ("oxaliplatin", "85mg/m2", None),
        ("leucovorin", "200mg/m2", None),
        ("fluorouracil", "400mg/m2 bolus", None),
        ("fluorouracil", "600mg/m2 over 22h", 22),
    ]


def test_no_folfox_entry_keeps_a_dose_of_the_other_regimen() -> None:
    doses = " ".join(str(e["dose"]) for e in _folfox())
    assert "400mg/m2" in doses  # the fluorouracil bolus only
    assert [e["dose"] for e in _folfox() if e["drug_id"] == "leucovorin"] == ["200mg/m2"]
    assert "2400" not in doses and "46" not in doses
    assert not any("locale_dose" in e for e in _folfox())  # one regimen for both countries
