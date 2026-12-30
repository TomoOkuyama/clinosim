"""A bleed hold decided before the stroke plan's start of the same day is recorded (Issue #4566).

On the ``sudden_deterioration`` course of a cerebral infarction the day-2 decline records the
stay's intracranial-bleed hold at the loop day's order time; for an admission after noon the
plan's first aspirin is ordered at that same time, after the hold in the day loop's call order.
The start is not given (the hold rules it out), but with no running order to stop no marker was
written, so nothing in the record said the antithrombotic was held. The suppressed start now
leaves a hold marker of the planned drug, which names no order (none was ever placed) and
carries the hold's stop action; a start that came before the hold is held as before.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.codes.drugs import drug_classes
from clinosim.modules.clinical_course.complication_actions import held_antithrombotics, is_hold_marker
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.stop_marker import STOP_REASON_COMPLICATION_HOLD, is_stop_marker, stopped_drug
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import OrderType
from tests.unit.simulator.test_complication_treatment_3864 import _run
from tests.unit.simulator.test_stroke_plan_step_on_its_calendar_day_4336 import _stroke_stay

pytestmark = pytest.mark.unit

_DECLINE = load_disease_protocol("cerebral_infarction").course_archetypes["sudden_deterioration"][
    "treatment_modifications"
]["day_2"]
_ANTITHROMBOTIC = {"anticoagulant", "antiplatelet"}


def _plan_starts(run) -> list:  # type: ignore[no-untyped-def]
    return [
        o
        for o in run.orders
        if o.order_type == OrderType.MEDICATION
        and not is_stop_marker(o)
        and _ANTITHROMBOTIC & set(drug_classes(o.drug_id or o.display_name))
    ]


def _hold_markers(run) -> list:  # type: ignore[no-untyped-def]
    return [o for o in run.orders if is_hold_marker(o) and _ANTITHROMBOTIC & set(drug_classes(stopped_drug(o)))]


def _decline_then_plan(stay, run, day: int) -> None:  # type: ignore[no-untyped-def]
    """The day loop's order of the day: the archetype's changes, then the plan's step."""
    dl._stop_archetype_medications(stay, run, day, _DECLINE)
    dl._apply_antithrombotic_plan(stay, run, day)


@pytest.mark.parametrize("country", ["us", "japan"])
def test_a_hold_decided_before_the_start_of_the_same_day_is_written_against_the_planned_drug(country: str) -> None:
    stay, run = _stroke_stay(country, datetime(2024, 6, 15, 15, 35)), _run()
    assert dl._antithrombotic_plan_step(stay.admission_datetime, 2) is not None
    _decline_then_plan(stay, run, 2)
    assert _plan_starts(run) == [], "the hold rules the start out"
    (marker,) = _hold_markers(run)
    assert marker.stop_reason == STOP_REASON_COMPLICATION_HOLD
    assert marker.stop_action == "hold_antithrombotics"
    assert marker.stops_order_id == "", "no order of the drug was ever placed"
    assert stopped_drug(marker).lower().startswith("aspirin")
    assert marker.ordered_datetime == dl.loop_day_order_time(stay.admission_datetime, 2)
    assert marker.clinical_intent and "{" not in marker.clinical_intent
    assert marker.clinical_intent_ja and "{" not in marker.clinical_intent_ja


def test_the_marker_is_written_once_for_the_step_not_on_every_later_day() -> None:
    stay, run = _stroke_stay("us", datetime(2024, 6, 15, 15, 35)), _run()
    _decline_then_plan(stay, run, 2)
    for day in range(3, 9):
        dl._apply_antithrombotic_plan(stay, run, day)
    assert len(_hold_markers(run)) == 1


def test_without_the_hold_the_plan_starts_its_aspirin_and_writes_no_marker() -> None:
    stay, run = _stroke_stay("us", datetime(2024, 6, 15, 15, 35)), _run()
    dl._apply_antithrombotic_plan(stay, run, 2)
    assert _plan_starts(run), "control: the plan's aspirin is started"
    assert _hold_markers(run) == []


def test_a_start_before_the_hold_is_held_by_the_marker_that_names_its_order() -> None:
    """A morning admission: the day-1 aspirin runs, and the day-2 decline holds that order."""
    stay, run = _stroke_stay("us", datetime(2024, 6, 15, 9, 0)), _run()
    dl._apply_antithrombotic_plan(stay, run, 1)
    started = {o.order_id for o in _plan_starts(run) if o.drug_id == "aspirin"}
    assert started
    dl._stop_archetype_medications(stay, run, 2, _DECLINE)
    (marker,) = _hold_markers(run)
    assert marker.stops_order_id in started
    dl._apply_antithrombotic_plan(stay, run, 2)
    assert len(_hold_markers(run)) == 1, "the step after the hold adds no second marker"


def test_the_marker_of_a_planned_start_does_not_change_the_discharge_hold_reading() -> None:
    """``held_antithrombotics`` reads markers that name an oral order: a marker of no order adds none."""
    stay, run = _stroke_stay("us", datetime(2024, 6, 15, 15, 35)), _run()
    _decline_then_plan(stay, run, 2)
    assert held_antithrombotics(run.orders) == []
