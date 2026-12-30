"""A home medication and a life event are values: what several visits, persons or queued events hold cannot change."""

from __future__ import annotations

import copy
import dataclasses
from datetime import date

import pytest

from clinosim.types.patient import HomeMedication
from clinosim.types.population import LifeEvent

pytestmark = pytest.mark.unit


def test_a_home_medication_cannot_be_changed() -> None:
    """A change of route is a new medication; the drug id is still resolved from the name."""
    med = HomeMedication(drug_name="Amlodipine", route="PO")
    assert med.drug_id == "amlodipine"
    with pytest.raises(dataclasses.FrozenInstanceError):
        med.route = "IV"  # type: ignore[misc]
    assert copy.deepcopy([med])[0] is med


def test_a_life_event_cannot_be_changed() -> None:
    """The queue may hold one event twice (a stay and the visit before it)."""
    event = LifeEvent(person_id="P1", event_type="trauma", event_date=date(2025, 1, 1))
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.severity = 1.0  # type: ignore[misc]
