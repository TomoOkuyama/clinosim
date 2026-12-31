"""Issue #4316: a running antibiotic's renal dose is reviewed when a creatinine
of the stay is resulted. When the result moves the patient into a band whose
regimen differs from the running order's, the regimen changes from the next
dose: a stop marker naming the running order (reason ``renal_dose_change``)
and a replacement order with the new regimen, once per change, in both
directions (a recovered clearance gives the written regimen again)."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.order import stop_marker as sm
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.order.renal_placement import decide_renal_dose_at_placement, renal_dose_changes
from clinosim.modules.order.supersede import drop_doses_after_stop, supersede_orders
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.types.encounter import MedicationAdministration, Order
from clinosim.types.staff import StaffRoster
from tests.unit.modules.renal.test_renal_antibiotic_dose_3638 import (  # noqa: F401
    _ADM,
    _charted_weight,
    _creatinine,
    _order,
    _patient,
)

pytestmark = pytest.mark.unit

_HOME = 1.0  # mg/dL: Cockcroft-Gault about 65 mL/min for the test patient, no band


def _day_start(day: int) -> datetime:
    return datetime.combine(_ADM.date() + timedelta(days=day), datetime.min.time())


def _placed(drug: str, dose: str, country: str, results=(), urgency: str = "routine") -> Order:
    order = _order(drug, dose, country)
    order.urgency = urgency
    decide_renal_dose_at_placement(order, _patient(), _ADM, RenalDoseContext(list(results), country, _HOME))
    return order


def _review(orders: list[Order], results, country: str, day: int) -> list[Order]:
    return renal_dose_changes(
        orders,
        _patient(),
        _ADM,
        RenalDoseContext(list(results), country, _HOME),
        day=day,
        not_before=_day_start(day),
        encounter_id="E1",
        patient_id="P1",
        ordered_by="DR",
    )


def test_a_creatinine_resulted_after_placement_changes_the_regimen() -> None:
    """AKI on admission: the meropenem was placed on the home creatinine (no
    band, 2 g every 8 hours); the admission creatinine 4.0 resulted an hour
    later puts the clearance at about 16 mL/min (10-25: half the dose every
    12 hours), so the running order is stopped and replaced from then."""
    order = _placed("meropenem", "2g IV q8h", "US")
    assert not order.renal_dose_adjusted and (order.dose_quantity, order.frequency) == (2.0, "Q8H")
    result = _creatinine(4.0, _ADM + timedelta(hours=2))
    marker, replacement = _review([order], [result], "US", 0)
    assert sm.is_stop_marker(marker) and sm.is_stop_order_id(marker)
    assert (marker.stops_order_id, marker.stop_reason) == (order.order_id, "renal_dose_change")
    assert marker.ordered_datetime == replacement.ordered_datetime == result.result_datetime
    assert replacement.prior_order_id == order.order_id
    assert (replacement.dose_quantity, replacement.dose_unit, replacement.frequency) == (1.0, "g", "Q12H")
    assert replacement.renal_dose_adjusted and replacement.renal_crcl_ml_per_minute == pytest.approx(16.2, abs=0.1)
    assert "CrCl 16" in replacement.clinical_intent and "CCr 16" in replacement.clinical_intent_ja
    # Issue #4341: the order name states the regimen ordered after the change.
    assert order.display_name == "Meropenem 2g IV q8h"
    assert replacement.display_name == "Meropenem 1g IV q12h" and replacement.urgency == "routine"
    # From the next dose: the running order's 00:00 dose of the next day (its
    # first, STAT-free dose was at 16:00 on the admission day).
    assert replacement.first_dose_at_start and replacement.administration_start == _day_start(1)
    # The running order is not rewritten: its doses before the change stand.
    assert (order.dose_quantity, order.frequency) == (2.0, "Q8H")


def test_a_result_in_the_same_band_keeps_the_order() -> None:
    order = _placed("meropenem", "2g IV q8h", "US")
    assert _review([order], [_creatinine(1.1, _ADM + timedelta(hours=2))], "US", 0) == []


def test_the_change_is_written_once_per_band_change() -> None:
    order = _placed("meropenem", "2g IV q8h", "US")
    results = [_creatinine(4.0, _ADM + timedelta(hours=2))]
    orders = [order, *_review([order], results, "US", 0)]
    results.append(_creatinine(4.2, _ADM + timedelta(days=1, hours=1)))  # same band the next morning
    assert _review(orders, results, "US", 1) == []


def test_a_result_known_at_placement_is_not_reviewed_again() -> None:
    first = _creatinine(4.0, _ADM + timedelta(minutes=30))
    order = _placed("meropenem", "2g IV q8h", "US", [first])
    assert order.renal_dose_adjusted
    assert _review([order], [first], "US", 0) == []


def test_a_recovered_clearance_gives_the_written_regimen_again() -> None:
    first = _creatinine(4.0, _ADM + timedelta(minutes=30))
    order = _placed("meropenem", "2g IV q8h", "US", [first])
    assert (order.dose_quantity, order.frequency) == (1.0, "Q12H")
    recovered = _creatinine(0.9, _ADM + timedelta(days=2, hours=1))
    marker, replacement = _review([order], [first, recovered], "US", 2)
    assert marker.stops_order_id == order.order_id
    assert (replacement.dose_quantity, replacement.dose_unit, replacement.frequency) == (2.0, "g", "Q8H")
    assert not replacement.renal_dose_adjusted and replacement.renal_written_regimen == {}
    assert order.display_name == "Meropenem 1g IV q12h"
    assert order.renal_written_regimen["display_name"] == "Meropenem 2g IV q8h"
    assert replacement.display_name == "Meropenem 2g IV q8h"
    assert "improved" in replacement.clinical_intent and "改善" in replacement.clinical_intent_ja
    assert "CrCl 72" in replacement.clinical_intent


def test_a_stopped_drug_is_not_reviewed() -> None:
    order = _placed("meropenem", "2g IV q8h", "US")
    stop = sm.stop_marker_order(
        "Meropenem",
        stops_order_id=order.order_id,
        stop_reason=sm.STOP_REASON_ARCHETYPE_SWITCH,
        encounter_id="E1",
        day=0,
        label="0",
        patient_id="P1",
        ordered_datetime=_ADM + timedelta(hours=1, minutes=30),
        urgency="routine",
        clinical_intent="",
        clinical_intent_ja="",
    )
    assert _review([order, stop], [_creatinine(4.0, _ADM + timedelta(hours=2))], "US", 0) == []


def test_the_label_fixed_first_dose_is_not_repeated_on_the_replacement() -> None:
    """US vancomycin decided at a low clearance gave the written 15 mg/kg first
    (Issue #3961); a later change starts at the band dose."""
    first = _creatinine(3.0, _ADM + timedelta(minutes=30))
    order = _placed("vancomycin", "15mg/kg IV q8-12h", "US", [first])
    assert order.renal_first_dose == "1000mg"
    better = _creatinine(1.6, _ADM + timedelta(days=1, hours=1))
    _marker, replacement = _review([order], [first, better], "US", 1)
    assert replacement.renal_dose_adjusted and replacement.dose_unit == "mg"
    assert (replacement.renal_first_dose, replacement.renal_first_dose_name) == ("", "")


def test_a_change_before_the_first_dose_gives_the_first_dose() -> None:
    """A STAT cefazolin placed on the home creatinine (no band) whose admission
    creatinine is resulted before its first dose (30 to 60 minutes after the
    order): no dose of the running order was given, so the replacement is
    given when the running order's first dose was due and starts with the
    label's first dose (the written 2 g), then half the dose every 12 hours."""
    order = _placed("cefazolin", "2g IV q8h", "US", urgency="stat")
    assert not order.renal_dose_adjusted
    early = _creatinine(3.0, order.ordered_datetime + timedelta(minutes=10))
    _marker, replacement = _review([order], [early], "US", 0)
    stat_dose = generate_mar(_patient(), [order], 0, _ADM, roster=StaffRoster(), rng=np.random.default_rng(0))[0]
    assert replacement.administration_start == stat_dose.scheduled_datetime > early.result_datetime
    assert (replacement.dose_quantity, replacement.dose_unit, replacement.frequency) == (1.0, "g", "Q12H")
    # The first dose is given as written, under the written regimen's name;
    # the order names the band regimen (Issues #3961, #4341).
    assert replacement.renal_first_dose == "2.0g" and replacement.renal_first_dose_name == "Cefazolin 2g IV q8h"
    assert replacement.display_name == "Cefazolin 1g IV q12h"
    late = _creatinine(3.0, order.ordered_datetime + timedelta(hours=3))
    _marker, replacement = _review([order], [late], "US", 0)
    assert replacement.renal_first_dose == ""


def test_the_administrations_follow_the_replacement() -> None:
    """The running order's doses before the change stand (also its 08:00 dose
    half an hour before it, which a same-drug re-order would replace), its
    doses from the change on are cut, and the replacement's doses carry the
    new regimen from the running order's next dose (16:00 of its q8h)."""
    order = _placed("meropenem", "2g IV q8h", "US")
    result = _creatinine(4.0, _day_start(2) + timedelta(hours=8, minutes=30))
    changes = _review([order], [result], "US", 2)
    orders = [order, *changes]
    replacement = changes[1]
    mars: list[MedicationAdministration] = []
    for day in range(4):
        mars += generate_mar(_patient(), orders, day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day))
    kept = supersede_orders(orders, drop_doses_after_stop(orders, mars))
    old = [m for m in kept if m.order_id == order.order_id]
    new = [m for m in kept if m.order_id == replacement.order_id]
    change_at = result.result_datetime
    assert old and new
    assert all((m.actual_datetime or m.scheduled_datetime) < change_at for m in old)
    assert any(m.scheduled_datetime == _day_start(2) + timedelta(hours=8) for m in old)
    assert all(m.scheduled_datetime >= change_at and m.dose.startswith("1") for m in new)
    assert min(m.scheduled_datetime for m in new) == _day_start(2) + timedelta(hours=16)
    assert order.end_datetime == change_at


def test_renal_dose_change_is_a_stop_reason() -> None:
    assert sm.STOP_REASON_RENAL_DOSE_CHANGE == "renal_dose_change"
    assert sm.STOP_REASON_RENAL_DOSE_CHANGE in sm.STOP_REASONS


@pytest.mark.parametrize("minutes", range(-40, 41, 4))
def test_a_change_around_a_due_dose_gives_that_dose_once(minutes: int) -> None:
    """A result around the running order's 16:00 dose (whose charted time
    varies by a few minutes): the dose is given once, either by the running
    order before the change or by the replacement after it, never by both."""
    order = _placed("meropenem", "2g IV q8h", "US")
    result = _creatinine(4.0, _day_start(2) + timedelta(hours=16, minutes=minutes))
    changes = _review([order], [result], "US", 2)
    orders = [order, *changes]
    mars: list[MedicationAdministration] = []
    for day in range(4):
        mars += generate_mar(_patient(), orders, day, _ADM, roster=StaffRoster(), rng=np.random.default_rng(day))
    kept = supersede_orders(orders, drop_doses_after_stop(orders, mars))
    around = [
        m for m in kept if abs((m.scheduled_datetime - (_day_start(2) + timedelta(hours=16))).total_seconds()) <= 3600
    ]
    assert len(around) == 1


def test_a_dialysed_stay_writes_no_change() -> None:
    order = _placed("meropenem", "2g IV q8h", "US")
    changes = renal_dose_changes(
        [order],
        _patient(),
        _ADM,
        RenalDoseContext([_creatinine(4.0, _ADM + timedelta(hours=2))], "US", _HOME),
        day=0,
        not_before=_day_start(0),
        encounter_id="E1",
        patient_id="P1",
        ordered_by="DR",
        renal_replacement=True,
    )
    assert changes == []


def test_the_counter_counts_written_changes_only() -> None:
    """A review that finds another regimen for an order with no dose left
    writes nothing and does not count as a written change."""
    from clinosim import fired_counters

    order = _placed("meropenem", "2g IV q8h", "US")
    order.duration_days = 1
    fired_counters.reset()
    assert _review([order], [_creatinine(4.0, _day_start(3) + timedelta(hours=8))], "US", 3) == []
    counts = fired_counters.snapshot()
    assert "renal.antibiotic_dose.review.written" not in counts
    assert counts.get("renal.antibiotic_dose.review.course_over") == 1
    _review([_placed("meropenem", "2g IV q8h", "US")], [_creatinine(4.0, _ADM + timedelta(hours=2))], "US", 0)
    assert fired_counters.snapshot().get("renal.antibiotic_dose.review.written") == 1
