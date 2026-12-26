"""The discharge prescription does not list aspirin beside a DOAC without a P2Y12 inhibitor (Issue #4765)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.simulator.discharge_rx import _drop_aspirin_beside_doac

pytestmark = pytest.mark.unit


def _state(*drugs: str, course: str = "", ordered: tuple[str, ...] = ()) -> SimpleNamespace:
    """A draft prescription of ``drugs`` (aspirin with ``course``) after a stay that ordered ``ordered``."""
    items = [{"drug_name": d, "drug_name_ja": d} | ({"course": course} if d == "Aspirin" else {}) for d in drugs]
    return SimpleNamespace(
        items=items,
        home_meds=[],
        ordered_drugs=list(ordered),
        encounter_id="E1",
        taken=frozenset(),
        pending_holds=[],
        disease_id="elective_knee_arthroplasty",
    )


def _names(state: SimpleNamespace) -> list[str]:
    return [item["drug_name"] for item in state.items]


@pytest.mark.parametrize(
    "state",
    [
        _state("Aspirin", "Apixaban", course="acute"),
        _state("Aspirin", "Apixaban", ordered=("Aspirin", "DISCONTINUE: Aspirin")),
    ],
)
def test_prophylaxis_or_discontinued_aspirin_comes_off_beside_a_doac(state: SimpleNamespace) -> None:
    _drop_aspirin_beside_doac(state)
    assert _names(state) == ["Apixaban"]


@pytest.mark.parametrize(
    "state",
    [
        _state("Aspirin", "Apixaban"),
        _state("Aspirin", "Apixaban", "Clopidogrel", course="acute"),
        _state("Aspirin", "Amlodipine", course="acute"),
    ],
)
def test_aspirin_stays_otherwise(state: SimpleNamespace) -> None:
    _drop_aspirin_beside_doac(state)
    assert "Aspirin" in _names(state)
