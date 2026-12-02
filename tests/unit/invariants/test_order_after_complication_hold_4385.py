"""Record invariant ``medication.order_after_complication_hold`` (Issue #4385).

A complication's hold or stop marker (``stop_reason`` ``complication_hold`` /
``complication_stop``) holds the drug class of the drug it stops that its stop
action lists (``complication_actions.yaml`` ``stop_actions``: the anticoagulant
of a bleed, the antibiotic of a C. difficile colitis). No order of that class,
other than one of the action's ``spared_classes``, is placed after the marker in
the same encounter unless a rule names the restart: only a complication's own
treatment does (``COMPTX`` in the order id, ordered by its treatment action).
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from tests.invariants import registry
from tests.invariants.cif import ENC, RecordView, sample_medication_order, sample_record

pytestmark = pytest.mark.unit

_RULE = "medication.order_after_complication_hold"
_MARKER_AT = "2025-08-03T13:00:00"


def _violations(record: dict[str, Any]) -> list[registry.Violation]:
    return [v for v in registry.check_record(RecordView.of(record, date(2026, 6, 30), {})) if v.rule == _RULE]


def _with(
    order_at: str,
    drug: str = "heparin",
    *,
    held: str = "heparin",
    reason: str = "complication_hold",
    oid: str = "ORD-ENC-1-START-D3-Heparin",
) -> dict[str, Any]:
    rec = sample_record()
    rec["orders"].append(sample_medication_order("ORD-ENC-1-ADM-M01", "2025-08-01T10:30:00", drug=held))
    rec["orders"].append(
        sample_medication_order(
            "ORD-ENC-1-STOP-D2-COMPHOLD-0-x",
            _MARKER_AT,
            drug=held,
            display_name=f"DISCONTINUE: {held.title()}",
            stops_order_id="ORD-ENC-1-ADM-M01",
            stop_reason=reason,
        )
    )
    rec["orders"].append(sample_medication_order(oid, order_at, drug=drug))
    return rec


def test_an_order_of_the_held_class_after_the_hold_is_a_violation() -> None:
    (v,) = _violations(_with("2025-08-03T21:11:00"))
    assert (v.encounter_id, v.item, v.time) == (
        ENC,
        "order ORD-ENC-1-START-D3-Heparin@2025-08-03T21:11:00",
        "2025-08-03T21:11:00",
    )
    assert v.bound == f"< {_MARKER_AT} (ORD-ENC-1-STOP-D2-COMPHOLD-0-x)"


def test_another_drug_of_the_held_class_is_a_violation_too() -> None:
    assert len(_violations(_with("2025-08-04T10:00:00", drug="apixaban"))) == 1


@pytest.mark.parametrize("order_at", ["2025-08-03T10:00:00", _MARKER_AT])
def test_an_order_before_or_at_the_hold_is_not(order_at: str) -> None:
    assert _violations(_with(order_at)) == []


def test_a_drug_of_another_class_is_not() -> None:
    assert _violations(_with("2025-08-04T10:00:00", drug="famotidine")) == []


def test_the_spared_class_of_the_stop_action_is_not() -> None:
    rec = _with("2025-08-04T10:00:00", drug="metronidazole", held="meropenem", reason="complication_stop")
    assert _violations(rec) == []
    rec = _with("2025-08-04T10:00:00", drug="piperacillin_tazobactam", held="meropenem", reason="complication_stop")
    assert len(_violations(rec)) == 1


def test_a_complications_own_treatment_names_its_restart() -> None:
    rec = _with(
        "2025-08-04T13:00:00",
        drug="vancomycin",
        held="meropenem",
        reason="complication_stop",
        oid="ORD-ENC-1-COMPTX-D4-c-diff-colit-0",
    )
    assert _violations(rec) == []


def test_a_stop_for_another_reason_holds_nothing() -> None:
    assert _violations(_with("2025-08-04T10:00:00", reason="archetype_switch")) == []
