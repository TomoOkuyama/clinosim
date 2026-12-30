"""Issue #4385: a course change of loop day N is ordered before that day's complication hold.

The disease-course (archetype) work-up, stop and start of loop day N and the
day-3 treatment escalation were timed at the admission time plus N days and
10 hours, while a complication of loop day N has its onset at noon of the
admission date plus N days and its stop markers at the order hour (13:00) of
that date. For an admission after 03:00 the day's course change was dated
after the same day's bleed hold; a stop marker ends only the orders placed
before it, so the held heparin was started again by the rate change and given
on. Every order of these paths now takes the stroke plan's clock
(``loop_day_order_time``): loop day N >= 1 between 10:00 and noon of its
calendar date. A medication order the day loop places after a complication's
hold or stop of its drug class (``complication_hold_on``) is not placed at all.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_classes
from clinosim.modules.clinical_course.complication_handlers import run_complication_handlers
from clinosim.modules.clinical_course.complication_handlers.context import ComplicationActionEvent
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.modules.order.stop_marker import (
    STOP_REASON_COMPLICATION_HOLD,
    STOP_REASON_COMPLICATION_STOP,
    is_stop_marker,
    stop_marker_order,
)
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.vasoactive_support import hospital_day_start
from clinosim.types.encounter import OrderType
from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run, _stay, _weight  # noqa: F401

pytestmark = pytest.mark.unit

_ADMISSION_HOURS = [(0, 30), (9, 0), (11, 59), (12, 0), (15, 35), (23, 50)]
_DVT = "deep_vein_thrombosis"
_HELD = "drug_safety_gate.placement.held_by_complication.START"


def _admitted(hour: int, minute: int) -> datetime:
    return datetime(2024, 6, 15, hour, minute)


def _running(drug: str, dose: str, at: datetime, country: str = "us"):
    return protocol_medication_orders(
        {"drug_id": drug, "dose": dose},
        order_id=f"ORD-E1-ADM-{drug[:8]}",
        encounter_id="E1",
        patient_id="P1",
        country=country,
        ordered_datetime=at,
        ordered_by="DR1",
    )


def _site_orders(stay, run, day: int) -> list:
    """The orders of every archetype / escalation site of ``day``."""
    before = len(run.orders)
    dl._add_archetype_workup(stay, run, day, {"add_labs": ["CRP"], "add_imaging": ["Chest_Xray"]})
    dl._stop_archetype_medications(stay, run, day, {"stop": ["ceftriaxone"]})
    dl._start_archetype_treatments(
        stay,
        run,
        day,
        {"start": {"us": [{"drug_id": "vancomycin", "dose": f"{day}g IV q12h"}, {"procedure": "Thoracentesis"}]}},
    )
    dl._escalate_treatment(stay, run, day)
    return run.orders[before:]


@pytest.mark.parametrize(("hour", "minute"), _ADMISSION_HOURS)
def test_every_archetype_and_escalation_order_of_day_n_lies_before_noon_of_its_date(hour: int, minute: int) -> None:
    admitted = _admitted(hour, minute)
    stay = _stay()
    stay.admission_datetime = admitted
    for day in range(1, 6):
        run = _run(_running("ceftriaxone", "1g IV daily", admitted - timedelta(hours=1)))
        placed = _site_orders(stay, run, day)
        kinds = {o.order_id.split("-")[2] for o in placed}
        assert kinds == {"MOD", "STOP", "START", "PROC", "ESC"}, (day, kinds)
        start = hospital_day_start(admitted, day)
        for order in placed:
            assert start <= order.ordered_datetime < start + timedelta(hours=12), (day, order.order_id)
            assert order.ordered_datetime == dl.loop_day_order_time(admitted, day), order.order_id


@pytest.mark.parametrize(("hour", "minute"), _ADMISSION_HOURS)
def test_the_loop_day_clock_is_the_stroke_plans(hour: int, minute: int) -> None:
    """One clock: the stroke plan step of a loop day is ordered at the same time."""
    admitted = _admitted(hour, minute)
    assert dl.loop_day_order_time(admitted, 0) == admitted + timedelta(hours=2)
    for day in range(0, 6):
        step = dl._antithrombotic_plan_step(admitted, day)
        if step is not None:
            assert step[1] == dl.loop_day_order_time(admitted, day)


def _dvt_stay(country: str, admitted: datetime):
    stay = _stay(country)
    stay.protocol = load_disease_protocol(_DVT)
    stay.disease_id = _DVT
    stay.admission_datetime = admitted
    return stay


def _course_change() -> dict:
    archetype = load_disease_protocol(_DVT).course_archetypes["sudden_deterioration"]
    return archetype["treatment_modifications"]["day_2"]


def _major_bleeding() -> dict:
    (entry,) = [c for c in load_disease_protocol(_DVT).complications if c.get("name") == "major_bleeding"]
    return entry


def _heparin_orders(run) -> list:
    return [
        o
        for o in run.orders
        if o.order_type == OrderType.MEDICATION and not is_stop_marker(o) and o.drug_id == "heparin"
    ]


@pytest.mark.parametrize("country", ["japan", "us"])
@pytest.mark.parametrize(("hour", "minute"), _ADMISSION_HOURS)
def test_a_day_two_major_bleed_leaves_no_heparin_order_after_the_hold(country: str, hour: int, minute: int) -> None:
    admitted = _admitted(hour, minute)
    stay = _dvt_stay(country, admitted)
    (entry,) = [e for e in stay.protocol.drugs["first_line"][country] if e["drug_id"] == "heparin"]
    run = _run(_running("heparin", entry["dose"], admitted - timedelta(hours=1), country), creatinine=0.9)
    dl._start_archetype_treatments(stay, run, 2, _course_change())
    onset = hospital_day_start(admitted, 2) + timedelta(hours=12)
    run.active_complications.add("major_bleeding")
    run_complication_handlers(
        ComplicationActionEvent(entry=_major_bleeding(), onset_datetime=onset, day=2),
        dl._StayComplicationActions(stay, run, 2),
    )
    (hold,) = [o for o in run.orders if is_stop_marker(o) and o.drug_id == "heparin"]
    assert hold.stop_reason == STOP_REASON_COMPLICATION_HOLD
    change = [o for o in _heparin_orders(run) if "-START-D2-" in o.order_id]
    assert change, "the day-2 rate change is placed before the hold"
    assert hold.stops_order_id == change[0].order_id and hold.ordered_datetime >= change[0].ordered_datetime
    # The archetype day jitter fires the same change on day 3: it is not placed after the hold.
    fired_counters.reset()
    dl._start_archetype_treatments(stay, run, 3, _course_change())
    assert fired_counters.snapshot().get(_HELD) == 1
    assert all(o.ordered_datetime < hold.ordered_datetime for o in _heparin_orders(run))


def _cdiff_stop(at: datetime, drug: str = "meropenem"):
    return stop_marker_order(
        drug,
        stops_order_id=f"ORD-E1-ADM-{drug[:8]}",
        stop_reason=STOP_REASON_COMPLICATION_STOP,
        encounter_id="E1",
        day=3,
        label="0",
        patient_id="P1",
        urgency="urgent",
        clinical_intent="stop",
        clinical_intent_ja="中止",
        ordered_datetime=at,
        stop_action="stop_offending_antibiotic",
    )


def _start(drug: str, dose: str) -> dict:
    return {"start": {"us": [{"drug_id": drug, "dose": dose}]}}


def _placed(run, drug: str) -> list:
    return [o for o in run.orders if not is_stop_marker(o) and o.drug_id == drug]


def test_an_antibiotic_is_not_started_after_a_c_difficile_stop() -> None:
    stay = _stay()
    marker_at = (ADMIT + timedelta(days=3)).replace(hour=13, minute=0)
    run = _run([*_running("meropenem", "1g IV q8h", ADMIT), _cdiff_stop(marker_at)])
    fired_counters.reset()
    dl._start_archetype_treatments(stay, run, 4, _start("piperacillin_tazobactam", "4.5g IV q6h"))
    assert _placed(run, "piperacillin_tazobactam") == []
    assert fired_counters.snapshot().get(_HELD) == 1


def test_a_spared_class_and_another_class_are_still_started_after_the_stop() -> None:
    stay = _stay()
    marker_at = (ADMIT + timedelta(days=3)).replace(hour=13, minute=0)
    run = _run([*_running("meropenem", "1g IV q8h", ADMIT), _cdiff_stop(marker_at)])
    assert "antibiotic.nitroimidazole" in drug_classes("metronidazole")
    dl._start_archetype_treatments(stay, run, 4, _start("metronidazole", "500mg IV q8h"))
    dl._start_archetype_treatments(stay, run, 4, _start("famotidine", "20mg IV q12h"))
    assert len(_placed(run, "metronidazole")) == 1
    assert len(_placed(run, "famotidine")) == 1


def test_an_order_dated_before_the_stop_is_placed() -> None:
    """The day's course change is ordered in the morning, before the 13:00 stop of that day."""
    stay = _stay()
    marker_at = (ADMIT + timedelta(days=3)).replace(hour=13, minute=0)
    run = _run([*_running("meropenem", "1g IV q8h", ADMIT), _cdiff_stop(marker_at)])
    dl._start_archetype_treatments(stay, run, 3, _start("piperacillin_tazobactam", "4.5g IV q6h"))
    (order,) = _placed(run, "piperacillin_tazobactam")
    assert order.ordered_datetime < marker_at
