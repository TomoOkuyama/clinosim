"""The hold reason of a disease-protocol discharge hold names the protocol by
its complication label (Issue #3992). No corpus scenario fires this path, so
the text is pinned here."""

from __future__ import annotations

from clinosim.simulator.discharge_rx import _discharge_protocol_hold_reason_en, _discharge_protocol_hold_reason_ja


def test_hold_reason_uses_the_complication_label() -> None:
    assert _discharge_protocol_hold_reason_en("heart_failure_exacerbation") == (
        "heart failure exacerbation discharge protocol"
    )
    assert _discharge_protocol_hold_reason_ja("heart_failure_exacerbation") == "心不全増悪の退院プロトコル"


def test_hold_reason_without_a_disease_is_the_generic_phrase() -> None:
    assert _discharge_protocol_hold_reason_en("") == "discharge protocol"
    assert _discharge_protocol_hold_reason_ja(None) == "退院プロトコル"
