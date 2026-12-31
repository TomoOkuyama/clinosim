"""Issue #4258: the home-medication derivation keeps the anticoagulant of an
anticoagulant + NSAID pair, whichever of the two was derived first.

``derive_home_medications`` checks each candidate against the drugs already
accepted. A chronic NSAID (osteoarthritis) derived before the anticoagulant
(atrial fibrillation) used to make the anticoagulant the rejected candidate,
so the patient carried the NSAID and no anticoagulant into every later
encounter. The pair rule ``anticoagulant-plus-nsaid`` names the side every
path keeps (``keeps: anticoagulant``, Issue #4249): the derivation now gives
the same list in both orders, the anticoagulant kept and the NSAID left out
and logged.
"""

from __future__ import annotations

import numpy as np
import pytest

from clinosim.modules.patient.activator import derive_home_medications

pytestmark = pytest.mark.unit


class _Cond:
    def __init__(self, code: str) -> None:
        self.code = code


def _block(drug: str) -> dict:
    return {
        "medications": [{"drug_name": drug, "route": "PO", "dose": "1mg", "frequency": "daily", "probability": 1.0}]
    }


_DATA = {
    "AF": _block("Warfarin"),
    "OA": _block("Celecoxib"),
    "CAD": _block("Clopidogrel"),
}


@pytest.fixture(autouse=True)
def _fake_chronic_medications(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("clinosim.locale.loader.load_chronic_medications", lambda: _DATA)


def _derive(*codes: str) -> tuple[list[str], list[tuple[str, str, str | None]]]:
    skip_log: list = []
    meds = derive_home_medications(
        [_Cond(c) for c in codes], np.random.default_rng(0), country="US", skip_log_out=skip_log
    )
    return (
        [m.drug_name for m in meds],
        [(e.candidate_drug, e.active_conflict, e.verdict.rule_id) for e in skip_log],
    )


def test_anticoagulant_first_keeps_it_and_leaves_the_nsaid_out() -> None:
    drugs, skipped = _derive("AF", "OA")
    assert drugs == ["Warfarin"]
    assert skipped == [("Celecoxib", "Warfarin", "anticoagulant-plus-nsaid")]


def test_nsaid_first_yields_to_the_anticoagulant() -> None:
    drugs, skipped = _derive("OA", "AF")
    assert drugs == ["Warfarin"]
    assert skipped == [("Celecoxib", "Warfarin", "anticoagulant-plus-nsaid")]


def test_both_orders_give_the_same_list_and_log() -> None:
    assert _derive("AF", "OA") == _derive("OA", "AF")


def test_an_anticoagulant_rejected_for_another_rule_leaves_the_nsaid_in_place() -> None:
    # Clopidogrel rules the warfarin out (vka-plus-antiplatelet): nothing yields to a drug
    # that is not added, so the NSAID stays.
    drugs, skipped = _derive("CAD", "OA", "AF")
    assert drugs == ["Clopidogrel", "Celecoxib"]
    assert [s[0] for s in skipped] == ["Warfarin"]
