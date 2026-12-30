"""A dose started during the hospital day honours the stay's holds (Issue #4174).

The daily MAR pass charts the stay's running orders against the stay's
hyperkalemia hold, AKI course and lactate course. An order started later in
the same day (a complication's antibiotic or treatment, a vasopressor) is
charted for that day by ``daily_loop.chart_new_orders``; its doses are held by
the same three hold sources, so a scheduled dose is held by the patient's
state at its time whichever step placed the order.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.drug_safety.hyperkalemia import PotassiumHold
from clinosim.modules.renal.aki_response import AkiCourse, LactateCourse, load_aki_response_rules
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 3, 1, 14, 0)
DAY = 2
DAY_START = ADMIT.replace(hour=0) + timedelta(days=DAY)
#: The hold source resulted early on the day, before every scheduled slot.
RESULTED = DAY_START + timedelta(hours=1)


class _StubRoster:
    members: list = []

    def get_by_role(self, role: str, department: str | None = None) -> list:
        return []


def _run(*, potassium: PotassiumHold | None = None, aki: AkiCourse | None = None, lactate: LactateCourse | None = None):
    return SimpleNamespace(mars=[], potassium_hold=potassium, aki=aki, lactate=lactate, sodium=None)


def _order(drug: str) -> Order:
    return Order(
        order_id=f"ORD-4174-{drug.split()[0].upper()}",
        encounter_id="ENC-4174",
        patient_id="POP-4174",
        order_type=OrderType.MEDICATION,
        display_name=drug,
        ordered_datetime=DAY_START,
        status=OrderStatus.PLACED,
        route="PO",
        frequency_per_day=1,
    )


def _chart(run: SimpleNamespace, drug: str) -> list:
    """Chart ``drug`` started on ``DAY`` with the stay arguments ``chart_new_orders`` reads."""
    stay = SimpleNamespace(
        patient=PatientProfile(patient_id="POP-4174"),
        admission_datetime=ADMIT,
        department="internal_medicine",
        roster=_StubRoster(),
        child=None,
        rng=np.random.default_rng(4174),
    )
    dl.chart_new_orders(stay, run, [_order(drug)], DAY)
    assert run.mars, f"{drug}: no dose charted"
    return run.mars


def test_a_potassium_held_drug_started_after_the_potassium_result_is_held() -> None:
    hold = PotassiumHold(hold_start=RESULTED, value=6.5)
    doses = _chart(_run(potassium=hold), "Candesartan 8mg")
    assert [m.status for m in doses] == ["held"] * len(doses)
    assert all(m.hold_reason == hold.reason_at(m.scheduled_datetime) for m in doses)
    assert all(m.actual_datetime is None for m in doses)


def test_an_aki_held_drug_started_during_an_active_injury_is_held() -> None:
    doses = _chart(_run(aki=AkiCourse(((RESULTED, 2.4, True),))), "Ibuprofen 400mg PO daily")
    assert [(m.status, m.hold_reason) for m in doses] == [("held", load_aki_response_rules().reason)] * len(doses)


def test_metformin_started_while_the_lactate_is_high_is_held() -> None:
    doses = _chart(_run(lactate=LactateCourse(((RESULTED, 5.0),))), "Metformin 500mg PO daily")
    held = ("held", load_aki_response_rules().lactate_hold.reason)
    assert [(m.status, m.hold_reason) for m in doses] == [held] * len(doses)


def test_no_hold_state_leaves_the_day_start_doses_given_or_refused() -> None:
    doses = _chart(_run(), "Candesartan 8mg")
    assert all(m.status in ("given", "refused") for m in doses)
