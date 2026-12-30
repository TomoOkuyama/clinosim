"""A stop marker is not a running anticoagulant for the prophylaxis rule (Issue #4379).

The eligibility rule of the stay's VTE prophylaxis (``dvt_prophylaxis_skip``)
reads the drugs that run from the medication courses of the stay's orders
(``order.medication_course.medication_courses``): a ``DISCONTINUE: <drug>`` stop
marker ends a course and is not itself a drug. So a therapeutic anticoagulant a
complication started and a bleed later stopped still ends the prophylaxis at its
start, and the prophylaxis given before it stays on the record; the prophylaxis
is not given again after the stop.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.order.stop_marker import (
    STOP_REASON_COMPLICATION_HOLD,
    STOP_REASON_SUPERSEDED,
    stop_marker_order,
    stop_order,
)
from clinosim.modules.prophylaxis.engine import dvt_prophylaxis_skip
from clinosim.modules.prophylaxis.enricher import enrich_prophylaxis
from clinosim.simulator.daily_loop import _is_dvt_prophylaxis_planned
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.enricher import EnricherContext
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 18, 9, 0)
ONSET = (ADMIT + timedelta(days=3)).replace(hour=13, minute=0)
BLEED = (ADMIT + timedelta(days=5)).replace(hour=13, minute=0)
DOAC = {"US": "Rivaroxaban", "JP": "Edoxaban"}


def _treatment(drug: str, *, at: datetime = ONSET, label: str = "0") -> Order:
    """The therapeutic anticoagulant a deep vein thrombosis started (complication id marker)."""
    return Order(
        order_id=f"ORD-E1-COMPTX-D3-dvt-{label}",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=drug,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        frequency="BID",
        frequency_per_day=2,
        route="PO",
    )


def _hold(order: Order, at: datetime = BLEED) -> Order:
    """The bleed's stop marker of ``order`` (``DISCONTINUE: <drug>``)."""
    return stop_marker_order(
        order.display_name,
        stops_order_id=order.order_id,
        stop_reason=STOP_REASON_COMPLICATION_HOLD,
        encounter_id="E1",
        day=5,
        label="0",
        patient_id="P1",
        ordered_datetime=at,
        urgency="stat",
        clinical_intent="bleed",
        clinical_intent_ja="出血",
    )


def _enrich(orders: list[Order], country: str) -> tuple[list[Order], list]:
    """Run the prophylaxis enricher over a stay of 8 days with ``orders``:
    ``(prophylaxis orders placed, their administrations)``."""
    enc = SimpleNamespace(
        encounter_type="inpatient",
        admission_datetime=ADMIT,
        discharge_datetime=ADMIT + timedelta(days=8),
        encounter_id="E1",
        attending_physician_id="DR1",
        ward_id="",
        department_id="",
    )
    patient = PatientProfile(patient_id="P1", age=50, sex="M", weight_kg=80.0, height_cm=175.0)
    rec = SimpleNamespace(
        encounters=[enc],
        orders=list(orders),
        patient=patient,
        results=[],
        lab_results=[],
        medication_administrations=[],
    )
    enrich_prophylaxis(EnricherContext(config=SimpleNamespace(country=country), master_seed=0, records=[rec]))
    placed = [o for o in rec.orders if "-DVT-" in o.order_id]
    return placed, [m for m in rec.medication_administrations if "-DVT-" in m.order_id]


def _encounter() -> SimpleNamespace:
    return SimpleNamespace(admission_datetime=ADMIT, discharge_datetime=ADMIT + timedelta(days=8))


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_stop_marker_alone_does_not_skip_the_prophylaxis(country: str) -> None:
    patient = PatientProfile(patient_id="P1", age=50, sex="M")
    marker = _hold(_treatment(DOAC[country]))
    skip, reason = dvt_prophylaxis_skip(
        patient=patient, encounter=_encounter(), admission_dx_code="N17.9", orders=[marker], country=country
    )
    assert (skip, reason) == (False, "")
    protocol = SimpleNamespace(icd_codes={"primary": "N17.9"})
    assert _is_dvt_prophylaxis_planned(patient, protocol, ADMIT, 8, orders=[marker], country=country)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_running_anticoagulant_that_no_complication_started_still_skips(country: str) -> None:
    """Not the complication's: the rule is unchanged for a drug that runs."""
    patient = PatientProfile(patient_id="P1", age=50, sex="M")
    running = Order(
        order_id="ORD-E1-HM-01",
        order_type=OrderType.MEDICATION,
        display_name=DOAC[country],
        ordered_datetime=ADMIT,
        status=OrderStatus.PLACED,
    )
    skip, reason = dvt_prophylaxis_skip(
        patient=patient, encounter=_encounter(), admission_dx_code="N17.9", orders=[running], country=country
    )
    assert (skip, reason) == (True, "therapeutic_anticoagulant_active")
    # ... and a stop marker later in the stay does not make it a drug that never ran
    skip, reason = dvt_prophylaxis_skip(
        patient=patient,
        encounter=_encounter(),
        admission_dx_code="N17.9",
        orders=[running, _hold(running)],
        country=country,
    )
    assert (skip, reason) == (True, "therapeutic_anticoagulant_active")


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_prophylaxis_before_a_stopped_complication_anticoagulant_stays(country: str) -> None:
    treat = _treatment(DOAC[country])
    orders, _doses = _enrich([treat, _hold(treat)], country)
    assert len(orders) == 1  # one course: not given again after the bleed's stop
    (prophylaxis,) = orders
    assert prophylaxis.ordered_datetime < ONSET and prophylaxis.end_datetime == ONSET
    assert prophylaxis.status == OrderStatus.STOPPED
    assert prophylaxis.stop_reason == "therapeutic_anticoagulation"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_doses_are_given_until_the_therapeutic_start_and_none_after(country: str) -> None:
    treat = _treatment(DOAC[country])
    _orders, doses = _enrich([treat, _hold(treat)], country)
    assert doses, "the prophylaxis given before the thrombosis is on the record"
    assert all(m.scheduled_datetime < ONSET for m in doses)
    assert max(m.scheduled_datetime for m in doses) >= ONSET - timedelta(days=1)


def test_a_complication_anticoagulant_stopped_during_the_stay_still_ends_the_prophylaxis_at_its_start() -> None:
    """A lead-in order stopped during the stay (here replaced by a later order)
    started the therapeutic anticoagulation: the prophylaxis ends at its start,
    not at the later order's."""
    lead_in = _treatment("Heparin", label="0")
    stop_order(lead_in, stop_reason=STOP_REASON_SUPERSEDED)
    oral = _treatment("Edoxaban", at=ONSET + timedelta(days=2), label="1")
    (prophylaxis,), _doses = _enrich([lead_in, oral], "JP")
    assert prophylaxis.end_datetime == ONSET


def test_a_cancelled_complication_anticoagulant_does_not_end_the_prophylaxis() -> None:
    cancelled = _treatment("Rivaroxaban")
    cancelled.status = OrderStatus.CANCELLED
    (prophylaxis,), _doses = _enrich([cancelled], "US")
    assert prophylaxis.end_datetime is None and prophylaxis.status == OrderStatus.PLACED
