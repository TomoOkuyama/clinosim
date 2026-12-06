"""The doses of the discharge day are charted up to the discharge (Issue #4430).

A MAR day is a calendar day, and the day loop charts hospital days ``0 ..
actual_los - 1``; the discharge falls on the calendar day ``actual_los`` (the
admission date plus the length of stay, 09:00-16:00), which no loop day
charted, so the scheduled morning doses of a patient still in hospital were
not on the record. After the loop, ``daily_loop._discharge_day_doses`` starts
that day like any other (the start-of-day stops) and charts the orders still
running with the day's holds, drawing its staff from a sub-seed of its own;
``medication_pipeline.doses_before_discharge`` keeps the doses at or before
the discharge time. A stay that ends in death charts nothing on that day.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim import determinism
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.renal.aki_response import AkiCourse, aki_response_rules
from clinosim.seeding import discharge_day_mar_seed
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.medication_pipeline import doses_before_discharge
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 3, 1, 14, 22)
LOS = 4
DISCHARGE_DAY_START = datetime(2026, 3, 5)
DISCHARGE = DISCHARGE_DAY_START + timedelta(hours=14)


class _StubRoster:
    members: list = []

    def get_by_role(self, role: str, department: str | None = None) -> list:
        return []


def _q6h(drug: str = "Famotidine 20mg IV q6h") -> Order:
    return Order(
        order_id="ORD-4430-1",
        encounter_id="ENC-4430",
        patient_id="POP-4430",
        order_type=OrderType.MEDICATION,
        display_name=drug,
        ordered_datetime=ADMIT + timedelta(hours=1),
        status=OrderStatus.PLACED,
        route="IV",
        frequency="q6h",
        frequency_per_day=4,
    )


def _discharge_stay() -> SimpleNamespace:
    return SimpleNamespace(
        patient=PatientProfile(patient_id="POP-4430"),
        disease_id="bacterial_pneumonia",
        admission_time=ADMIT,
        department="internal_medicine",
        roster=_StubRoster(),
        child=None,
        ed_start=None,
        encounter_id="ENC-4430",
    )


def _loop_run(orders: list[Order], **kwargs: object) -> dl._Run:
    return dl._Run(
        state=PhysiologicalState(), differential=None, orders=orders, dvt_prophylaxis_planned=False, **kwargs
    )


def test_a_q6h_order_running_at_a_14h_discharge_charts_the_doses_before_it() -> None:
    order = _q6h()
    day_doses = dl._discharge_day_doses(_discharge_stay(), _loop_run([order]), LOS)
    # The whole calendar day of the discharge is charted ...
    assert [m.scheduled_datetime for m in day_doses] == [
        DISCHARGE_DAY_START + timedelta(hours=h) for h in (0, 6, 12, 18)
    ]
    kept = doses_before_discharge(day_doses, DISCHARGE)
    # ... and the doses at or before the 14:00 discharge are kept: 06:00 and 12:00 (and 00:00), none after.
    assert [m.scheduled_datetime.hour for m in kept] == [0, 6, 12]
    assert all((m.actual_datetime or m.scheduled_datetime) <= DISCHARGE for m in kept)
    assert {m.order_id for m in kept} == {order.order_id}


def test_a_dose_jittered_past_the_discharge_is_not_kept() -> None:
    given = MedicationAdministration(
        order_id="O",
        drug_name="X",
        scheduled_datetime=DISCHARGE - timedelta(minutes=5),
        actual_datetime=DISCHARGE + timedelta(minutes=10),
        status="given",
    )
    held = MedicationAdministration(
        order_id="O", drug_name="X", scheduled_datetime=DISCHARGE, actual_datetime=None, status="held"
    )
    assert doses_before_discharge([given, held], DISCHARGE) == [held]


def test_the_discharge_day_draws_its_staff_from_its_own_seed() -> None:
    """The staff draw comes from ``discharge_day_mar_seed``, so the stay's stream is not moved."""
    order = _q6h()
    stay = _discharge_stay()
    day_doses = dl._discharge_day_doses(stay, _loop_run([order]), LOS)
    expected = generate_mar(
        stay.patient,
        [_q6h()],
        LOS,
        ADMIT,
        department=stay.department,
        roster=stay.roster,
        rng=determinism.default_rng(discharge_day_mar_seed(stay.encounter_id)),
    )
    assert day_doses == expected
    assert discharge_day_mar_seed("ENC-4430") != discharge_day_mar_seed("ENC-4431")


def test_the_discharge_day_doses_are_held_by_the_stay_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """The AKI course holds them as on any day, and the vital-sign hold parameters are applied."""
    vital_holds: list[tuple] = []
    monkeypatch.setattr(dl, "apply_vital_holds", lambda mars, vitals, baseline, orders: vital_holds.append(mars))
    aki = AkiCourse(((DISCHARGE_DAY_START - timedelta(hours=10), 2.4, True),))
    day_doses = dl._discharge_day_doses(_discharge_stay(), _loop_run([_q6h("Ibuprofen 400mg PO q6h")], aki=aki), LOS)
    assert day_doses and [(m.status, m.hold_reason) for m in day_doses] == [
        ("held", aki_response_rules().reason)
    ] * len(day_doses)
    assert vital_holds == [day_doses]


def test_a_stay_ending_in_death_charts_no_discharge_day(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no_mar(*args: object, **kwargs: object) -> list:
        raise AssertionError("no MAR on the day after a death")

    monkeypatch.setattr(dl, "generate_mar", _no_mar)
    run = _loop_run([_q6h()], death_occurred=True)
    assert dl._discharge_day_doses(_discharge_stay(), run, LOS) == []
    assert run.orders[0].status == OrderStatus.PLACED


def test_an_order_stopped_at_the_start_of_the_discharge_day_is_not_charted() -> None:
    """The discharge day starts like any day: the maintenance IV fluid whose
    oral-diet grace period ends that day is stopped at its start, so none of its
    doses is charted (Issue #3409's rule)."""
    from clinosim.modules.order.maintenance_iv_fluid import maintenance_iv_fluid_rules

    fluid = Order(
        order_id="ORD-4430-FLUID",
        encounter_id="ENC-4430",
        patient_id="POP-4430",
        order_type=OrderType.MEDICATION,
        display_name="NS 80 mL/h",
        fluid_regimen="maintenance",
        ordered_datetime=ADMIT + timedelta(hours=1),
        status=OrderStatus.PLACED,
        route="IV",
        frequency_per_day=24,
    )
    from clinosim.modules.order.maintenance_iv_fluid import is_maintenance_iv_fluid

    assert is_maintenance_iv_fluid(fluid)
    run = _loop_run([fluid], oral_diet_since_day=LOS - maintenance_iv_fluid_rules().grace_days)
    assert dl._discharge_day_doses(_discharge_stay(), run, LOS) == []
    assert fluid.status == OrderStatus.STOPPED and fluid.end_datetime == DISCHARGE_DAY_START


def test_the_seed_is_a_64_bit_value() -> None:
    seed = discharge_day_mar_seed("ENC-4430")
    assert 0 <= seed < 2**64
    np.random.default_rng(seed)
