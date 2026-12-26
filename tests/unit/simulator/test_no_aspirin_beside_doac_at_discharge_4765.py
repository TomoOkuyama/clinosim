"""The discharge prescription does not list aspirin beside a DOAC without a P2Y12 inhibitor (Issue #4765)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.simulator.discharge_rx import _drop_aspirin_beside_doac

pytestmark = pytest.mark.unit


def _state(*drugs: str, home: tuple[str, ...] = ()) -> SimpleNamespace:
    """A draft prescription of ``drugs`` for a patient who takes ``home``."""
    return SimpleNamespace(
        items=[{"drug_name": d, "drug_name_ja": d} for d in drugs],
        home_meds=[SimpleNamespace(drug_name=d) for d in home],
        encounter_id="E1",
        taken=frozenset(),
        pending_holds=[],
        disease_id="elective_knee_arthroplasty",
    )


def _names(state: SimpleNamespace) -> list[str]:
    return [item["drug_name"] for item in state.items]


def test_aspirin_comes_off_beside_a_doac() -> None:
    state = _state("Aspirin", "Apixaban", "Amlodipine")
    _drop_aspirin_beside_doac(state)
    assert _names(state) == ["Apixaban", "Amlodipine"]


@pytest.mark.parametrize("state", [_state("Aspirin", "Apixaban", "Clopidogrel"), _state("Aspirin", "Amlodipine")])
def test_aspirin_stays_with_a_p2y12_or_without_a_doac(state: SimpleNamespace) -> None:
    _drop_aspirin_beside_doac(state)
    assert "Aspirin" in _names(state)
