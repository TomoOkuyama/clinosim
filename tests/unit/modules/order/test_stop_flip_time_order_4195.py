"""The post-encounter stop flip ends only the orders placed before the marker (Issue #4195).

A ``DISCONTINUE: <drug>`` marker ends the course of the drug that runs when the
marker is placed. "Before" is judged by ``ordered_datetime`` (strictly before,
the rule ``supersede.drop_doses_after_stop`` cuts doses by; list order among
orders of the same time), not by the position in ``record.orders``: an order a POST_ENCOUNTER
enricher appends after the day loop's markers (VTE prophylaxis dated on the
admission day) is still ended by a later marker, and an order of the same drug
placed at or after the marker (oral vancomycin started for C. difficile when
the intravenous vancomycin is held) is a new course the marker does not end.
Drug identity is ``clinosim.codes.drugs.same_drug``, not a first word.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

from clinosim.modules.order import medication_course
from clinosim.modules.order.discontinue_flip import enrich_discontinue_flip
from clinosim.modules.order.stop_marker import make_stop_marker
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.enricher import EnricherContext

ADMIT = datetime(2024, 6, 15, 17, 0)


def _med(order_id: str, name: str, hours: float, *, drug_id: str = "") -> Order:
    return Order(
        order_id=order_id,
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id=drug_id,
        ordered_datetime=ADMIT + timedelta(hours=hours),
        status=OrderStatus.PLACED,
    )


def _marker(order_id: str, drug: str, hours: float) -> Order:
    return _med(order_id, make_stop_marker(drug), hours)


def _flip(orders: list[Order]) -> None:
    encounter = SimpleNamespace(encounter_id="ENC-4195", admission_datetime=ADMIT)
    rec = SimpleNamespace(orders=orders, encounter=encounter, encounters=[encounter])
    ctx = EnricherContext(config=SimpleNamespace(country="US"), master_seed=0, records=[rec])
    enrich_discontinue_flip(ctx)


def test_same_drug_order_placed_at_the_marker_time_is_a_new_course_and_stays_active():
    # C. difficile colitis: the IV vancomycin is held and oral vancomycin is
    # started at the same minute; the hold must not stop the treatment.
    iv = _med("ORD-ENC-4195-ADM-M01", "Vancomycin 1g IV q12h", 1)
    hold = _marker("ORD-ENC-4195-STOP-D11-COMPHOLD-0-vancomyc", "Vancomycin", 24 * 11)
    oral = _med("ORD-ENC-4195-COMPTX-D11-c-diff-colit-0", "Vancomycin 125mg PO q6h", 24 * 11)
    _flip([iv, hold, oral])
    assert iv.status == OrderStatus.STOPPED
    assert oral.status == OrderStatus.PLACED


def test_same_drug_order_placed_after_the_marker_stays_active_even_when_listed_before_it():
    restart = _med("ORD-ENC-4195-D5-CEF", "Cefazolin 2g IV q8h", 24 * 5)
    first = _med("ORD-ENC-4195-ADM-CEF", "Cefazolin 2g IV q8h", 1)
    stop = _marker("ORD-ENC-4195-STOP-D2-0-CEFAZOLI", "Cefazolin", 24 * 2)
    _flip([restart, first, stop])
    assert first.status == OrderStatus.STOPPED
    assert restart.status == OrderStatus.PLACED


def test_order_dated_before_the_marker_but_listed_after_it_is_stopped():
    # The bleed hold writes the marker of the planned prophylaxis during the
    # day loop; the prophylaxis enricher appends the order, dated on the
    # admission day, after it. The anticoagulant must not stay active.
    hold = _marker("ORD-ENC-4195-STOP-D2-COMPHOLD-0-Enoxapar", "Enoxaparin", 44)
    prophylaxis = _med("ORD-ENC-4195-DVT-01", "Enoxaparin 40mg SC daily", 0.2)
    _flip([hold, prophylaxis])
    assert prophylaxis.status == OrderStatus.STOPPED


def test_an_order_placed_at_the_marker_time_is_not_ended_wherever_it_is_listed():
    # Same rule as the dose cut: a marker ends orders placed strictly before it.
    earlier = _med("ORD-ENC-4195-D1-MERO", "Meropenem 1g IV q8h", 24)
    listed_before = _med("ORD-ENC-4195-D3-MERO", "Meropenem 1g IV q8h", 24 * 3)
    stop = _marker("ORD-ENC-4195-STOP-D3-0-MEROPENE", "Meropenem", 24 * 3)
    listed_after = _med("ORD-ENC-4195-START-D3-MERO", "Meropenem 1g IV q8h", 24 * 3)
    _flip([earlier, listed_before, stop, listed_after])
    assert earlier.status == OrderStatus.STOPPED
    assert listed_before.status == OrderStatus.PLACED
    assert listed_after.status == OrderStatus.PLACED


def test_orders_of_the_same_time_keep_list_order_in_the_course():
    first = _med("ORD-ENC-4195-D1-A", "Meropenem 1g IV q8h", 24)
    second = _med("ORD-ENC-4195-D1-B", "Meropenem 2g IV q8h", 24)
    courses = medication_course.medication_courses_in_time_order([first, second])
    assert [c.order_ids for c in courses] == [("ORD-ENC-4195-D1-A", "ORD-ENC-4195-D1-B")]


def test_drugs_sharing_a_first_word_are_different_drugs():
    glargine = _med("ORD-ENC-4195-HOMEMED-GLARGINE", "Insulin glargine 10 units SC daily", 0)
    aspart = _med("ORD-ENC-4195-D1-ASPART", "Insulin aspart sliding scale", 1)
    stop = _marker("ORD-ENC-4195-STOP-D2-0-INSULIN", "Insulin aspart", 24 * 2)
    _flip([glargine, aspart, stop])
    assert aspart.status == OrderStatus.STOPPED
    assert glargine.status == OrderStatus.PLACED


def test_time_ordered_courses_differ_from_list_order_only_in_the_reading_order():
    hold = _marker("ORD-ENC-4195-STOP-D2-COMPHOLD-0-Enoxapar", "Enoxaparin", 44)
    prophylaxis = _med("ORD-ENC-4195-DVT-01", "Enoxaparin 40mg SC daily", 0.2)
    orders = [hold, prophylaxis]
    by_list = medication_course.medication_courses(orders)
    by_time = medication_course.medication_courses_in_time_order(orders)
    assert [(c.order_ids, c.stop_datetime) for c in by_list] == [(("ORD-ENC-4195-DVT-01",), None)]
    assert [(c.order_ids, c.stop_datetime) for c in by_time] == [(("ORD-ENC-4195-DVT-01",), hold.ordered_datetime)]
    assert orders == [hold, prophylaxis], "the view does not reorder the record's list"
