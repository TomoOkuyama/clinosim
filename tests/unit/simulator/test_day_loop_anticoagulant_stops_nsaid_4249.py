"""Issue #4249: a therapeutic anticoagulant the day loop starts while an NSAID runs
is given, and the NSAID is stopped.

The day-loop gate used to reject heparin started for a pulmonary embolism on a
patient on loxoprofen (``anticoagulant-plus-nsaid``) and order acetaminophen PRN
in its place, beside the scheduled acetaminophen. The rule keeps the
anticoagulant (``keeps``), as the discharge prescription and the complication
treatment already did: every day-loop placement path now gives the
anticoagulant and writes a stop marker of the NSAID at its order time, with the
reason in the safety log.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.order.medication_course import running_order
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit

_THERAPEUTIC = "80U/kg bolus then 18U/kg/h"
_START = {"start": {"us": [{"drug_id": "heparin", "dose": _THERAPEUTIC}]}}
# The loop-day order clock of day 2 (Issue #4385).
_AT = dl.loop_day_order_time(ADMIT, 2)


def _order(order_id: str, name: str, at=ADMIT) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
    )


def _on_nsaid(*extra: Order):
    stay = _stay()
    return stay, _run([_order("ORD-E1-ADM-M02", "Loxoprofen 60mg PO TID"), *extra])


def _stops(run):
    return [o for o in run.orders if o.display_name.startswith("DISCONTINUE:")]


def _assert_heparin_given_and_nsaid_stopped(stay, run) -> None:
    assert any(o.display_name.startswith("Heparin") for o in run.orders)
    assert not any(o.order_id.endswith("-SUB") for o in run.orders)
    (stop,) = _stops(run)
    assert stop.display_name == "DISCONTINUE: Loxoprofen"
    assert stop.ordered_datetime == _AT
    assert "-STOP-D2-" in stop.order_id
    assert "NSAID" in stop.clinical_intent and "Heparin" in stop.clinical_intent
    assert "NSAID" in stop.clinical_intent_ja and "ヘパリン" in stop.clinical_intent_ja
    assert running_order(run.orders, "Loxoprofen") is None
    (entry,) = stay.patient.safety_skip_log
    assert (entry.event_type, entry.candidate_drug, entry.stopped_on_day) == ("switch", "Loxoprofen", 3)
    assert entry.verdict.rule_id == "anticoagulant-plus-nsaid"
    assert entry.timestamp == _AT.isoformat()


def test_an_archetype_start_keeps_the_anticoagulant_and_stops_the_nsaid() -> None:
    stay, run = _on_nsaid()
    dl._start_archetype_treatments(stay, run, 2, _START)
    _assert_heparin_given_and_nsaid_stopped(stay, run)


def test_an_escalation_keeps_the_anticoagulant_and_stops_the_nsaid() -> None:
    stay, run = _on_nsaid()
    stay.protocol = SimpleNamespace(drugs={"escalation": {"us": [{"drug_id": "heparin", "dose": _THERAPEUTIC}]}})
    dl._escalate_treatment(stay, run, 2)
    _assert_heparin_given_and_nsaid_stopped(stay, run)


def test_a_complication_gate_call_keeps_the_anticoagulant_and_stops_the_nsaid() -> None:
    """The complication treatment drops the NSAID before its own gate call
    (Issue #3960); a call that still lists it resolves the pair the same way."""
    stay, run = _on_nsaid()
    actions = dl._StayComplicationActions(stay, run, 2)
    heparin = _order("ORD-E1-COMPTX-D2-pe-0", f"Heparin {_THERAPEUTIC}", _AT)
    gated = actions.gate_medication_orders_against([heparin], _AT, dl.running_medication_names(run))
    assert gated == [heparin]
    (stop,) = _stops(run)
    assert stop.display_name == "DISCONTINUE: Loxoprofen"


def test_a_running_aspirin_is_not_stopped() -> None:
    stay = _stay()
    run = _run([_order("ORD-E1-ADM-M01", "Aspirin 100mg PO daily")])
    dl._start_archetype_treatments(stay, run, 2, _START)
    assert _stops(run) == [] and stay.patient.safety_skip_log == []
    assert run.orders[-1].display_name.startswith("Heparin")


def test_the_nsaid_is_not_stopped_when_the_anticoagulant_is_rejected_for_another_reason() -> None:
    stay, run = _on_nsaid(_order("ORD-E1-ADM-ENOX", "Enoxaparin 40mg SC daily"))
    dl._start_archetype_treatments(stay, run, 2, _START)
    assert _stops(run) == []
    assert running_order(run.orders, "Loxoprofen") is not None
    [skip] = stay.patient.safety_skip_log
    assert skip.verdict.rule_id == "heparin-plus-heparin"


def test_a_home_nsaid_without_an_order_does_not_block_the_anticoagulant() -> None:
    from clinosim.types.patient import HomeMedication

    stay, run = _stay(), _run()
    stay.patient.current_medications = [HomeMedication(drug_name="Celecoxib")]
    dl._start_archetype_treatments(stay, run, 2, _START)
    assert [o.display_name for o in run.orders] == [f"Heparin {_THERAPEUTIC}"]
    assert _stops(run) == [] and stay.patient.safety_skip_log == []


def test_an_nsaid_start_beside_the_anticoagulant_is_avoided_without_a_duplicate() -> None:
    """The NSAID is the side that leaves; with acetaminophen already running no
    alternative is ordered, and the skip says none was."""
    stay = _stay()
    run = _run(
        [
            _order("ORD-E1-ADM-M01", "Acetaminophen 500mg PO q6h"),
            _order("ORD-E1-ADM-HEP", f"Heparin {_THERAPEUTIC}"),
        ]
    )
    start = {"start": {"us": [{"drug_id": "loxoprofen", "dose": "60mg PO TID"}]}}
    dl._start_archetype_treatments(stay, run, 2, start)
    assert [o.order_id for o in run.orders] == ["ORD-E1-ADM-M01", "ORD-E1-ADM-HEP"]
    [skip] = stay.patient.safety_skip_log
    assert skip.verdict.rule_id == "anticoagulant-plus-nsaid" and skip.substituted_with is None
