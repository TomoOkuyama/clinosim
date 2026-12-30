"""Issue #4041: one running order per ingredient and route.

Two paths let two orders of one drug run at the same time:

* a continued home medication beside the admission order of the same drug
  (home acetaminophen 500 mg TID beside the antipyretic acetaminophen 500 mg
  q6h PRN, a home albuterol inhaler beside nebulized albuterol): the supersede
  pass treats a PRN order next to a scheduled one as a combination, so neither
  stopped. One of the two is placed: a scheduled order outranks an as-needed
  one, and between two of a kind the admission order (the current treatment
  plan) runs; the order kept says in a note which order it stands for (the home
  medication stays on the home list and the discharge prescription).
* a step-up order of a drug already running (``START-D3`` and ``START-D4`` of
  meropenem): the earlier order was stopped, but its end came from a later
  stop marker and the new order named the first order of the drug, not the one
  it replaced, as its prior order.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules._shared import COMPLICATION_HOLD_ORDER_ID_MARKER, MED_STOP_ORDER_ID_MARKER
from clinosim.modules.order.supersede import enrich_supersede_orders
from clinosim.simulator.medication_pipeline import reconcile_home_and_admission_orders
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 3, 27, 13, 50)


def _order(order_id: str, name: str, at: datetime, *, route: str = "PO", frequency: str = "TID") -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        route=route,
        frequency=frequency,
        dose_quantity=500.0,
        dose_unit="mg",
    )


def _patient_log() -> SimpleNamespace:
    """The patient of a stay: its safety-skip log receives the holds of Issue #4567."""
    return SimpleNamespace(patient_id="P1", safety_skip_log=[])


def _doses(order: Order, start: datetime, n: int, every_h: int) -> list[MedicationAdministration]:
    return [
        MedicationAdministration(
            order_id=order.order_id,
            drug_name=order.display_name,
            scheduled_datetime=start + timedelta(hours=every_h * i),
        )
        for i in range(n)
    ]


def test_a_scheduled_home_order_outranks_an_as_needed_admission_order() -> None:
    admission = _order(
        "ORD-E1-ADM-S01", "antipyretic: Acetaminophen 500mg PO q6h PRN temp >= 38.5", ADMIT, frequency="Q6H PRN"
    )
    home = _order("ORD-E1-HM-07", "Acetaminophen", ADMIT + timedelta(minutes=60))
    amlodipine = _order("ORD-E1-HM-08", "Amlodipine", ADMIT + timedelta(minutes=60), frequency="DAILY")
    kept = reconcile_home_and_admission_orders(
        [admission, home, amlodipine],
        {home.order_id, amlodipine.order_id},
        "US",
        patient=_patient_log(),
        admission_datetime=ADMIT,
    )
    assert kept == [home, amlodipine]
    assert [n["text"] for n in home.notes] == [
        "Scheduled home medication Acetaminophen 500mg continued; no separate as-needed order written"
    ]


def test_the_note_on_the_kept_home_order_is_in_japanese_for_a_japanese_stay() -> None:
    admission = _order("ORD-E1-ADM-S01", "antipyretic: Acetaminophen 500mg PO q6h PRN", ADMIT, frequency="Q6H PRN")
    home = _order("ORD-E1-HM-05", "Acetaminophen", ADMIT + timedelta(minutes=60))
    assert reconcile_home_and_admission_orders(
        [admission, home], {home.order_id}, "JP", patient=_patient_log(), admission_datetime=ADMIT
    ) == [home]
    (note,) = home.notes
    assert note["text"] == "持参薬のアセトアミノフェン 500mg を定時で継続し、別の頓用指示は出さない"


def test_a_scheduled_admission_order_outranks_a_scheduled_home_order() -> None:
    admission = _order("ORD-E1-ADM-M03", "Acetaminophen 500mg PO q6h", ADMIT, frequency="Q6H")
    home = _order("ORD-E1-HM-07", "Acetaminophen", ADMIT + timedelta(minutes=60))
    assert reconcile_home_and_admission_orders(
        [admission, home], {home.order_id}, "US", patient=_patient_log(), admission_datetime=ADMIT
    ) == [admission]
    assert [n["text"] for n in admission.notes] == ["Replaces the home medication Acetaminophen 500mg"]


def test_a_scheduled_admission_order_outranks_an_as_needed_home_order() -> None:
    nebulized = _order("ORD-E1-ADM-M02", "Albuterol", ADMIT, route="NEB", frequency="Q1-4H")
    inhaler = _order("ORD-E1-HM-02", "Albuterol", ADMIT + timedelta(minutes=60), route="INH", frequency="Q4-6H PRN")
    assert reconcile_home_and_admission_orders(
        [nebulized, inhaler], {inhaler.order_id}, "JP", patient=_patient_log(), admission_datetime=ADMIT
    ) == [nebulized]
    (note,) = nebulized.notes
    assert note["text"] == "持参薬のサルブタモール 500mg から本オーダーに切り替え"


def test_two_as_needed_orders_keep_the_admission_order() -> None:
    admission = _order("ORD-E1-ADM-M01", "Albuterol", ADMIT, route="inhaled", frequency="Q4H PRN")
    inhaler = _order("ORD-E1-HM-04", "Albuterol", ADMIT + timedelta(minutes=60), route="INH", frequency="Q4-6H PRN")
    assert reconcile_home_and_admission_orders(
        [admission, inhaler], {inhaler.order_id}, "US", patient=_patient_log(), admission_datetime=ADMIT
    ) == [admission]


def test_a_home_drug_not_ordered_at_admission_or_ordered_once_is_kept() -> None:
    # Issue #4567: an admission order of the drug by another route now holds the
    # home order (tests/unit/simulator/test_home_drug_held_for_protocol_order_4567.py).
    one_time = _order("ORD-E1-ADM-M09", "Amlodipine", ADMIT, frequency="once")
    one_time.single_dose = True
    amlodipine = _order("ORD-E1-HM-08", "Amlodipine", ADMIT + timedelta(minutes=60), frequency="DAILY")
    metoprolol = _order("ORD-E1-HM-09", "Metoprolol", ADMIT + timedelta(minutes=60), frequency="BID")
    orders = [one_time, amlodipine, metoprolol]
    patient = _patient_log()
    kept = reconcile_home_and_admission_orders(
        orders, {amlodipine.order_id, metoprolol.order_id}, "US", patient=patient, admission_datetime=ADMIT
    )
    assert kept == orders
    assert one_time.notes == [] and patient.safety_skip_log == []


def test_a_second_step_up_of_the_same_drug_replaces_the_first() -> None:
    first = _order("ORD-E1-ADM-M01", "Meropenem 1g IV q8h", ADMIT, route="IV", frequency="Q8H")
    day3 = _order("ORD-E1-START-D3-Meropene", "Meropenem 1g IV q12h", ADMIT + timedelta(days=3, hours=10), route="IV")
    day4 = _order("ORD-E1-START-D4-Meropene", "Meropenem 1g IV q12h", ADMIT + timedelta(days=4, hours=10), route="IV")
    hold = Order(
        order_id=f"ORD-E1{MED_STOP_ORDER_ID_MARKER}D9{COMPLICATION_HOLD_ORDER_ID_MARKER}0-meropene",
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        display_name="DISCONTINUE: Meropenem",
        ordered_datetime=ADMIT + timedelta(days=9, hours=10),
        status=OrderStatus.PLACED,
    )
    mars = (
        _doses(first, ADMIT, 12, 8)
        + _doses(day3, day3.ordered_datetime, 4, 12)
        + _doses(day4, day4.ordered_datetime, 8, 12)
    )
    record = SimpleNamespace(orders=[first, day3, day4, hold], medication_administrations=mars, encounters=[])
    enrich_supersede_orders(SimpleNamespace(records=[record]))
    assert (day3.prior_order_id, day4.prior_order_id) == (first.order_id, day3.order_id)
    assert (first.end_datetime, day3.end_datetime) == (day3.ordered_datetime, day4.ordered_datetime)
    assert day4.end_datetime == hold.ordered_datetime


def test_a_prior_order_set_when_the_order_was_written_is_kept() -> None:
    first = _order("ORD-E1-ADM-M01", "Heparin 18U/kg/h IV", ADMIT, route="IV", frequency="continuous")
    second = _order("ORD-E1-START-D1-Heparin", "Heparin 18U/kg/h IV", ADMIT + timedelta(days=1), route="IV")
    third = _order("ORD-E1-START-D2-Heparin", "Heparin increase_rate_by_20%", ADMIT + timedelta(days=2), route="IV")
    third.prior_order_id = first.order_id  # an adjustment written against that order
    record = SimpleNamespace(orders=[first, second, third], medication_administrations=[], encounters=[])
    enrich_supersede_orders(SimpleNamespace(records=[record]))
    assert (second.prior_order_id, third.prior_order_id) == (first.order_id, first.order_id)
