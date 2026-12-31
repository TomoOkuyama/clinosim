"""Issue #4099: the lab result pipeline tells the result-time rule which orders were collected in the ED.

A stay admitted through the ED carries its ED window ``[ED arrival, admission)``;
a routine specimen collected at night inside it is resulted with the
turnaround cap from its collection, not at the morning run. A night specimen
outside the window (the ward) is still deferred, and a stay with no ED window
is unchanged. The stay's stream draws the same numbers either way, so the
value, the technician and the flag of every result are the same.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.modules.facility.hospital_state import load_hospital_operations
from clinosim.modules.order.engine import morning_run_start
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator.daily_loop import _Stay
from clinosim.simulator.lab_pipeline import _run_lab_result_pipeline
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_ADMISSION = datetime(2024, 6, 15, 4, 1)
_ED_WINDOW = (_ADMISSION - timedelta(minutes=210), _ADMISSION)
_TRUE_LABS = {"Na": 140.0, "LDL": 120.0, "Triglycerides": 150.0}


def _routine_cap() -> float:
    return float(load_hospital_operations()["delay_limits"]["lab"]["max_delay_minutes"]["routine"])


def _lab(order_id: str, test: str, at: datetime) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="ENC-1",
        patient_id="POP-000001",
        order_type=OrderType.LAB,
        display_name=test,
        urgency="routine",
        ordered_datetime=at,
        status=OrderStatus.PLACED,
    )


def _orders() -> tuple[list[Order], dict[str, list[Order]], set[str]]:
    """A scalar order and a two-analyte panel collected at 00:34 in the ED, and a
    scalar order collected at 05:00 on the ward (after the admission)."""
    ed_scalar = _lab("ORD-ENC-1-ADM-L00", "Na", datetime(2024, 6, 15, 0, 34))
    ward_scalar = _lab("ORD-ENC-1-D00-L01", "Na", datetime(2024, 6, 15, 5, 0))
    parent = _lab("ORD-ENC-1-ADM-P02", "Lipid panel", datetime(2024, 6, 15, 0, 34))
    children = [
        _lab("ORD-ENC-1-ADM-P02-C00", "LDL", parent.ordered_datetime),
        _lab("ORD-ENC-1-ADM-P02-C01", "Triglycerides", parent.ordered_datetime),
    ]
    return [ed_scalar, ward_scalar], {parent.order_id: children}, {c.order_id for c in children}


def _run(patient, ed_window, seed: int = 5) -> dict[str, Order]:
    orders, panels, child_ids = _orders()
    roster = generate_roster("medium", "US", determinism.default_rng(1))
    _run_lab_result_pipeline(
        orders,
        panels,
        child_ids,
        dict(_TRUE_LABS),
        patient,
        "us",
        roster,
        None,
        None,
        determinism.default_rng(seed),
        ed_window=ed_window,
    )
    return {o.order_id: o for o in [*orders, *(c for kids in panels.values() for c in kids)]}


def test_ed_window_night_orders_are_resulted_within_the_cap_and_ward_orders_still_wait(patient_factory) -> None:
    cap = timedelta(minutes=_routine_cap())
    seen = 0
    for seed in range(8):
        resulted = _run(patient_factory(), _ED_WINDOW, seed)
        for oid in ("ORD-ENC-1-ADM-L00", "ORD-ENC-1-ADM-P02-C00", "ORD-ENC-1-ADM-P02-C01"):
            order = resulted[oid]
            if order.status == OrderStatus.CANCELLED:  # a rejected specimen has no result
                continue
            assert order.result is not None, oid
            seen += 1
            assert order.ordered_datetime < order.result.result_datetime <= order.ordered_datetime + cap, oid
            run = morning_run_start(order)
            assert run is not None and order.result.result_datetime < run, oid
        ward = resulted["ORD-ENC-1-D00-L01"]
        run = morning_run_start(ward)
        if ward.status != OrderStatus.CANCELLED:
            assert ward.result is not None and run is not None
            assert ward.result.result_datetime >= run
    assert seen


def test_no_ed_window_defers_every_night_order(patient_factory) -> None:
    seen = 0
    for seed in range(8):
        for order in _run(patient_factory(), None, seed).values():
            if order.status == OrderStatus.CANCELLED:
                continue
            run = morning_run_start(order)
            assert order.result is not None and run is not None
            assert order.result.result_datetime >= run
            seen += 1
    assert seen


def test_only_the_result_time_moves(patient_factory) -> None:
    for seed in range(8):
        with_ed = _run(patient_factory(), _ED_WINDOW, seed)
        without = _run(patient_factory(), None, seed)
        for oid, order in with_ed.items():
            other = without[oid]
            assert order.status == other.status
            if order.result is None:
                continue
            assert (order.result.value, order.result.performed_by, order.result.flag) == (
                other.result.value,
                other.result.performed_by,
                other.result.flag,
            )
        ward = "ORD-ENC-1-D00-L01"
        if with_ed[ward].result is not None:
            assert with_ed[ward].result.result_datetime == without[ward].result.result_datetime


def test_stay_ed_window_is_the_ed_arrival_to_the_admission() -> None:
    via_ed = SimpleNamespace(ed_start=_ED_WINDOW[0], admission_datetime=_ADMISSION)
    direct = SimpleNamespace(ed_start=None, admission_datetime=_ADMISSION)
    assert _Stay.ed_window.fget(via_ed) == _ED_WINDOW
    assert _Stay.ed_window.fget(direct) is None


def test_forced_via_ed_admission_reports_its_night_ed_labs_within_the_cap() -> None:
    """Admitted through the ED, a stay's routine specimens collected at night
    before the admission are resulted within the turnaround cap. The hour of
    arrival differs from run to run, so the check pools ten runs and needs
    night specimens among them."""
    from clinosim.simulator.engine import run_forced
    from clinosim.types.config import ForcedComplication, ForcedScenario, SimulatorConfig

    cap = timedelta(minutes=_routine_cap())
    seen = 0
    for seed in range(42, 52):
        scenario = ForcedScenario(
            disease_id="acute_mi",
            severity="severe",
            patient_overrides={"age": 66, "sex": "M"},
            force_complications=[ForcedComplication(name="cardiogenic_shock", day=1)],
        )
        record = run_forced(scenario, SimulatorConfig(random_seed=seed, country="US")).patients[0]
        admission = record.encounters[0].admission_datetime
        night_ed = [
            o
            for o in record.orders
            if o.order_type == OrderType.LAB
            and o.result is not None
            and o.ordered_datetime < admission
            and morning_run_start(o) is not None
        ]
        seen += len(night_ed)
        for order in night_ed:
            assert order.result.result_datetime <= order.ordered_datetime + cap, order.order_id
    assert seen, "no run collects a routine specimen at night in the ED"
