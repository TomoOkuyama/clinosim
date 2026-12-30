"""Issue #4177: a medication the daily loop starts passes the drug-safety gate when
it is placed, before any dose of it is charted.

The archetype starts, the day-3 escalation, the late co-disease orders, the
hyperkalemia response, the vasopressor for hypotension and the subcutaneous
insulin of a resolved ketoacidosis used to be gated once, after the last day,
against the admission orders and with the admission time as the log time: an
order dropped there kept the doses already charted for it. Each is now gated at
its order time against the home medications and the medications running then,
and the end-of-stay gate is gone.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit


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


def _on_enoxaparin():
    stay = _stay()
    return stay, _run([_order("ORD-E1-ADM-ENOX", "Enoxaparin 40mg SC daily")])


_START_HEPARIN = {"start": {"us": [{"drug_id": "heparin", "dose": "5000 units SC q8h"}]}}


def test_an_archetype_start_the_gate_rejects_is_not_placed() -> None:
    stay, run = _on_enoxaparin()
    dl._start_archetype_treatments(stay, run, 3, _START_HEPARIN)
    assert [o.display_name for o in run.orders] == ["Enoxaparin 40mg SC daily"]
    [skip] = stay.patient.safety_skip_log
    assert skip.verdict.rule_id == "heparin-plus-heparin"
    # Logged at the start's own order time, not at the admission.
    assert skip.timestamp == dl.loop_day_order_time(ADMIT, 3).isoformat()  # Issue #4385: the loop-day clock


def test_an_accepted_archetype_start_is_placed() -> None:
    stay, run = _stay(), _run()
    dl._start_archetype_treatments(stay, run, 3, _START_HEPARIN)
    assert [o.display_name for o in run.orders] == ["Heparin 5000 units SC q8h"]
    assert stay.patient.safety_skip_log == []


def test_a_start_is_checked_against_the_running_drugs_only() -> None:
    """A stopped drug no longer conflicts with a start of a later day."""
    stay, run = _on_enoxaparin()
    run.orders.append(_order("ORD-E1-STOP-D2", "DISCONTINUE: Enoxaparin", ADMIT + timedelta(days=2)))
    dl._start_archetype_treatments(stay, run, 3, _START_HEPARIN)
    assert run.orders[-1].display_name == "Heparin 5000 units SC q8h"
    assert stay.patient.safety_skip_log == []


def test_a_rejected_escalation_is_not_placed() -> None:
    stay, run = _on_enoxaparin()
    stay.protocol = SimpleNamespace(
        drugs={"escalation": {"us": [{"drug_id": "heparin", "dose": "5000 units SC q8h", "route": "SC"}]}}
    )
    dl._escalate_treatment(stay, run, 3)
    assert [o.display_name for o in run.orders] == ["Enoxaparin 40mg SC daily"]
    [skip] = stay.patient.safety_skip_log
    assert skip.timestamp == dl.loop_day_order_time(ADMIT, 3).isoformat()  # Issue #4385: the loop-day clock


def test_placed_orders_are_gated_one_by_one_at_their_own_time() -> None:
    """The co-disease, hyperkalemia and ketoacidosis orders: each medication is
    gated at its order time, a later one against the earlier ones it accepted;
    other orders pass unchanged."""
    stay, run = _stay(), _run()
    t1, t2 = ADMIT + timedelta(days=2, hours=1), ADMIT + timedelta(days=2, hours=3)
    lab = Order(
        order_id="ORD-E1-CO-LAB",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.LAB,
        display_name="CBC",
        ordered_datetime=t1,
        status=OrderStatus.PLACED,
    )
    dl._place_medication_orders(
        stay,
        run,
        [lab, _order("ORD-E1-CO-ENOX", "Enoxaparin 40mg SC daily", t1), _order("ORD-E1-CO-HEP", "Heparin", t2)],
    )
    assert [o.order_id for o in run.orders] == ["ORD-E1-CO-LAB", "ORD-E1-CO-ENOX"]
    [skip] = stay.patient.safety_skip_log
    assert (skip.candidate_drug, skip.timestamp) == ("Heparin", t2.isoformat())


def test_a_substitute_of_a_placed_order_gets_an_id_of_its_own() -> None:
    """Every gate call numbers its substitutes from 1; a substitute of a placed
    order is named after the order it replaces, so two never share an id."""
    from clinosim.types.allergy import Allergy

    stay, run = _stay(), _run()
    # SNOMED CT 764146007 "Penicillin" (the allergen code of the allergy gate's tests).
    stay.patient.allergies = [Allergy(allergy_id="1", allergen_code="764146007", category="medication")]
    stay.protocol = SimpleNamespace(
        disease_id="fixture",
        drugs={
            "alternative_penicillin_allergy": {
                "_indication_tag": "antimicrobial_penicillin_class",
                "us": [{"drug_id": "levofloxacin", "dose": "750mg IV daily"}],
            }
        },
    )
    dl._place_medication_orders(stay, run, [_order("ORD-E1-ESC-D3-AMPSUL", "Ampicillin/Sulbactam 3g IV")])
    # Issue #4249: a running drug is no alternative, so the first substitute is
    # stopped before the second start.
    stop = _order("ORD-E1-STOP-D4-0-Levoflox", "DISCONTINUE: Levofloxacin", ADMIT + timedelta(days=3))
    run.orders.append(stop)
    dl._place_medication_orders(stay, run, [_order("ORD-E1-START-D4-AMPSUL", "Ampicillin/Sulbactam 3g IV")])
    ids = [o.order_id for o in run.orders if o is not stop]
    assert ids == ["ORD-E1-ESC-D3-AMPSUL-SUB", "ORD-E1-START-D4-AMPSUL-SUB"]


def test_the_end_of_stay_gate_is_gone() -> None:
    assert not hasattr(dl, "_gate_new_medication_orders")


def test_a_prn_order_placed_during_the_day_is_not_given_at_an_earlier_round() -> None:
    """A gate substitute (acetaminophen PRN for a rejected start) is placed at
    the start's order time and charted like any order: its on-demand doses
    come from the vitals rounds at or after that time only."""
    from clinosim.types.clinical import PhysiologicalState
    from clinosim.types.encounter import VitalSignRecord

    day = ADMIT.replace(hour=0) + timedelta(days=2)
    prn = _order("ORD-E1-START-D2-HEPARIN-SUB", "Acetaminophen", day.replace(hour=20))
    prn.frequency, prn.frequency_per_day, prn.dose_quantity, prn.dose_unit = "Q6H PRN", 4, 500.0, "mg"
    run = _run([prn])
    run.state, run.prn_last_given, run.aki = PhysiologicalState(), {}, None
    vitals = [
        VitalSignRecord(recorded_datetime=day.replace(hour=h), pain_score=8, measured_by="NS-1") for h in (6, 14, 22)
    ]
    dl._give_prn_doses(run, vitals)
    assert [m.actual_datetime.hour for m in run.mars] == [22]
