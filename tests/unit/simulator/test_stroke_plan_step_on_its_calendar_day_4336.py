"""Issue #4336: a stroke plan step lies within the calendar day of the loop day that runs it.

The cerebral infarction antithrombotic plan timed its step of day N at the
admission time plus N days and 10 hours, while the MAR, the complications and
their stop markers name loop day N by its calendar date (a complication's onset
is noon of the admission date plus N days, its markers at the order hour of
that date). For an admission in the afternoon the plan's day-1 aspirin was
ordered after midnight of the next calendar day, later than the hold of a
hemorrhagic transformation of loop day 1: the hold named the aspirin order but
was dated before it, stopped nothing, and the aspirin was given after the
intracranial bleed. A plan step of day N >= 1 is now ordered at the first
time at least N days after admission between 10:00 and noon and runs on the
loop day of that date: before the noon onset of a complication of that day,
after those of the earlier days, which the plan sees.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim import fired_counters
from clinosim.modules.clinical_course.complication_handlers import run_complication_handlers
from clinosim.modules.clinical_course.complication_handlers.context import ComplicationActionEvent
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.medication_course import medication_courses_in_time_order
from clinosim.modules.order.stop_marker import STOP_REASON_COMPLICATION_HOLD, is_stop_marker
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.vasoactive_support import hospital_day_start
from clinosim.types.encounter import OrderType
from clinosim.types.patient import ChronicCondition
from tests.unit.simulator.test_complication_treatment_3864 import _run, _stay, _weight  # noqa: F401

pytestmark = pytest.mark.unit

_STROKE = "cerebral_infarction"
_ADMISSION_HOURS = [(0, 30), (9, 0), (10, 19), (11, 59), (12, 0), (15, 35), (23, 50)]


def _stroke_stay(country: str, admitted: datetime, *, atrial_fibrillation: bool = False):
    stay = _stay(country)
    stay.protocol = load_disease_protocol(_STROKE)
    stay.disease_id = _STROKE
    stay.admission_datetime = admitted
    if atrial_fibrillation:
        stay.patient.chronic_conditions = [ChronicCondition(code="I48.91")]
    return stay


def _plan_orders(run):
    return [o for o in run.orders if o.order_type == OrderType.MEDICATION and not is_stop_marker(o)]


def _bleed_entry() -> dict:
    complications = load_disease_protocol(_STROKE).complications
    (entry,) = [c for c in complications if c.get("name") == "hemorrhagic_transformation"]
    return entry


@pytest.mark.parametrize("country", ["japan", "us"])
@pytest.mark.parametrize(("hour", "minute"), _ADMISSION_HOURS)
@pytest.mark.parametrize("atrial_fibrillation", [False, True])
def test_every_plan_step_lies_before_noon_of_its_loop_days_calendar_date(
    country: str, hour: int, minute: int, atrial_fibrillation: bool
) -> None:
    admitted = datetime(2024, 6, 15, hour, minute)
    stay, run = _stroke_stay(country, admitted, atrial_fibrillation=atrial_fibrillation), _run()
    seen = 0
    for day in range(1, 16):
        before = len(run.orders)
        dl._apply_antithrombotic_plan(stay, run, day)
        for order in run.orders[before:]:
            seen += 1
            noon = hospital_day_start(admitted, day) + timedelta(hours=12)
            assert hospital_day_start(admitted, day) <= order.ordered_datetime < noon, (day, order.order_id)
    assert seen, "the plan placed nothing"
    # The day-1 aspirin still starts 24 to 48 hours after admission (AHA/ASA 2019 3.9 rec 1, the protocol).
    first = min(o.ordered_datetime for o in _plan_orders(run) if o.drug_id == "aspirin")
    assert timedelta(hours=24) <= first - admitted <= timedelta(hours=48)


@pytest.mark.parametrize("country", ["japan", "us"])
@pytest.mark.parametrize(("hour", "minute"), _ADMISSION_HOURS)
def test_a_day_one_bleed_holds_or_forestalls_the_plan_aspirin(country: str, hour: int, minute: int) -> None:
    admitted = datetime(2024, 6, 15, hour, minute)
    stay, run = _stroke_stay(country, admitted), _run()
    dl._apply_antithrombotic_plan(stay, run, 1)
    onset = (admitted + timedelta(days=1)).replace(hour=12, minute=0)
    run.active_complications.add("hemorrhagic_transformation")
    run_complication_handlers(
        ComplicationActionEvent(entry=_bleed_entry(), onset_datetime=onset, day=1),
        dl._StayComplicationActions(stay, run, 1),
    )
    fired = fired_counters.snapshot().get("antithrombotic_plan.step_after_bleed", 0)
    for day in range(2, 6):
        dl._apply_antithrombotic_plan(stay, run, day)
    assert fired_counters.snapshot().get("antithrombotic_plan.step_after_bleed", 0) - fired == 4

    by_id = {o.order_id: o for o in run.orders}
    # A marker that names no order is the hold of a planned start the bleed ruled out (Issue #4566).
    for marker in (o for o in run.orders if is_stop_marker(o) and o.stops_order_id):
        assert marker.ordered_datetime >= by_id[marker.stops_order_id].ordered_datetime, marker.order_id
    aspirin = [o for o in _plan_orders(run) if o.drug_id == "aspirin"]
    # No antithrombotic is started after the bleed; one started before it is held at the onset order time.
    assert all(o.ordered_datetime < onset for o in aspirin)
    if aspirin:
        (course,) = [c for c in medication_courses_in_time_order(run.orders) if c.drug_id == "aspirin"]
        assert course.stop_datetime is not None and course.stop_datetime >= onset
        assert any(m.stop_reason == STOP_REASON_COMPLICATION_HOLD for m in run.orders if is_stop_marker(m))
    else:
        assert admitted.hour >= 12, "an admission before noon gets its aspirin before the day-1 bleed"
