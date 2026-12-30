"""A protocol's discharge drug does not replace the home drug of the same role that the stay gave
(Issue #4764)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.simulator.discharge_rx import _is_home_drug_of_class_taken

pytestmark = pytest.mark.unit


def _state(home: str, *ordered: str) -> SimpleNamespace:
    """A draft whose patient takes ``home`` and whose stay ordered ``ordered``."""
    med = SimpleNamespace(drug_name=home)
    return SimpleNamespace(home_meds=[med], ordered_drugs=list(ordered), protocol_held=set())


@pytest.mark.parametrize(
    ("protocol_drug", "home"),
    [("enalapril", "Candesartan"), ("lisinopril", "Candesartan"), ("carvedilol", "Bisoprolol")],
)
def test_the_home_agent_given_in_the_stay_is_kept(protocol_drug: str, home: str) -> None:
    assert _is_home_drug_of_class_taken(_state(home, home), {"drug_id": protocol_drug})


def test_a_home_agent_the_stay_did_not_give_is_replaced() -> None:
    assert not _is_home_drug_of_class_taken(_state("Candesartan"), {"drug_id": "enalapril"})


def test_the_same_drug_and_another_role_are_prescribed() -> None:
    state = _state("Candesartan", "Candesartan")
    assert not _is_home_drug_of_class_taken(state, {"drug_id": "candesartan"})
    assert not _is_home_drug_of_class_taken(state, {"drug_id": "furosemide"})


def test_a_drug_begun_in_the_stay_is_prescribed() -> None:
    assert not _is_home_drug_of_class_taken(_state("Candesartan", "Candesartan", "Enalapril"), {"drug_id": "enalapril"})
