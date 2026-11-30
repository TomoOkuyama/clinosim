"""``drug_safety.active_medications`` (Issue #4191): the one active-medication list.

Each switched site built its list inline; the helper must return exactly that
list, order included: the home names with an empty name dropped, then the
running names.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules import drug_safety
from clinosim.types.patient import HomeMedication


def _person(*names: str | None, medications_none: bool = False) -> SimpleNamespace:
    if medications_none:
        return SimpleNamespace(current_medications=None)
    return SimpleNamespace(current_medications=[HomeMedication(drug_name=n or "") for n in names])


# The three inline forms the switched sites carried before this change.
def _ed_discharge_site(patient):  # emergency discharge prescription
    return [m.drug_name for m in (patient.current_medications or []) if m.drug_name]


def _ed_treatment_site(patient, orders):  # emergency treatment orders
    return [m.drug_name for m in (patient.current_medications or []) if m.drug_name] + [str(o) for o in orders if o]


def _recurrence_site(patient, active_drugs):  # complication recurrence risk
    return [*(m.drug_name for m in patient.current_medications or [] if m.drug_name), *active_drugs]


@pytest.mark.parametrize(
    "patient",
    [
        _person("Warfarin", "Metformin"),
        _person("Warfarin", None, "Metformin"),
        _person(),
        _person(medications_none=True),
    ],
)
def test_home_only_matches_the_discharge_site(patient):
    assert drug_safety.active_medications(patient) == _ed_discharge_site(patient)


@pytest.mark.parametrize("running", [[], ["Heparin"], ("Heparin", "Aspirin"), (n for n in ["Heparin"])])
def test_running_names_follow_home_names_in_order(running):
    patient = _person("Warfarin", None, "Metformin")
    running = list(running)
    assert drug_safety.active_medications(patient, running) == _ed_treatment_site(patient, running)
    assert drug_safety.active_medications(patient, running) == _recurrence_site(patient, running)


def test_running_names_are_not_filtered():
    # The sites that appended running names did not filter them; the helper keeps that.
    assert drug_safety.active_medications(_person("A"), ["B", "B"]) == ["A", "B", "B"]


def test_exclude_drops_home_names_the_predicate_matches():
    patient = _person("Warfarin", "Metformin", None)
    assert drug_safety.active_medications(patient, exclude=lambda n: n == "Warfarin") == ["Metformin"]
