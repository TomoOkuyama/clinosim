"""Tests the discontinuation date-time of the antibiotic regimen: default, set value, other fields intact."""

from datetime import datetime

import pytest

from clinosim.types.antibiotic import AntibioticRegimen


@pytest.mark.unit
def test_discontinuation_datetime_defaults_to_none():
    regimen = AntibioticRegimen()
    assert regimen.discontinuation_datetime is None


@pytest.mark.unit
def test_discontinuation_datetime_can_be_populated():
    dt = datetime(2024, 1, 15, 8, 0)
    regimen = AntibioticRegimen(discontinuation_datetime=dt)
    assert regimen.discontinuation_datetime == dt


@pytest.mark.unit
def test_discontinuation_datetime_does_not_break_existing_fields():
    regimen = AntibioticRegimen(
        regimen_id="r1",
        drug_key="vancomycin",
        intent="empirical",
    )
    assert regimen.regimen_id == "r1"
    assert regimen.discontinuation_datetime is None
