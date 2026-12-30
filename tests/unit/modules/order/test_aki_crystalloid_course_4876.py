"""The AKI crystalloid is a bounded fluid challenge, not a stay-long infusion (Issue #4876).

The AKI protocol's first-line crystalloid ("200-500 mL/h IV (if prerenal, fluid-responsive)") used
to run at 500 mL/h for the whole stay, also in an anuric, hyperkalemic patient on dialysis. The
entry now states ``regimen: challenge``; the order carries it, and ``end_crystalloid_courses``
ends it at the first of the course length, an anuric day, a potassium at the treatment
threshold and the start of dialysis.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml

import clinosim
from clinosim.modules.order.crystalloid_course import (
    end_crystalloid_courses,
    is_crystalloid_challenge,
    load_crystalloid_course_rules,
)
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.maintenance_iv_fluid import load_maintenance_iv_fluid_rules
from clinosim.types.encounter import IntakeOutputRecord, Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_AKI = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data" / "acute_kidney_injury.yaml"
_START = datetime(2025, 10, 10, 5, 27)


def _challenge(regimen: str = "challenge", start: datetime = _START) -> Order:
    return Order(
        order_id="O1",
        order_type=OrderType.MEDICATION,
        display_name="Lactated Ringer solution",
        drug_id="lactated_ringer_solution",
        fluid_regimen=regimen,
        status=OrderStatus.PLACED,
        ordered_datetime=start,
    )


def _io(day: date, urine: int) -> IntakeOutputRecord:
    return IntakeOutputRecord(date=day, output_urine_ml=urine)


def _end(order: Order, **kw) -> list[Order]:
    args = {"day_start": datetime(2025, 10, 10), "io_records": [], "potassium": [], "dialysis_starts": []}
    args.update(kw)
    return end_crystalloid_courses([order], **args)


@pytest.mark.parametrize("country", ["japan", "us"])
def test_the_aki_crystalloid_is_placed_as_a_challenge(country: str) -> None:
    protocol = yaml.safe_load(_AKI.read_text(encoding="utf-8"))
    placed = place_admission_orders(
        protocol, "P1", "E1", datetime(2025, 3, 1, 9), country, np.random.default_rng(0), patient_weight_kg=70.0
    )
    fluids = [o for o in placed if o.drug_id in {"normal_saline", "lactated_ringer_solution"}]
    assert len(fluids) == 1
    assert fluids[0].fluid_regimen == "challenge" == load_crystalloid_course_rules().challenge_regimen
    assert is_crystalloid_challenge(fluids[0])
    assert "challenge" in load_maintenance_iv_fluid_rules().fluid_regimens


def test_the_course_ends_after_its_hours_when_nothing_else_ends_it() -> None:
    order = _challenge()
    assert _end(order) == [order]
    assert order.administration_end == _START + timedelta(hours=load_crystalloid_course_rules().course_hours)


def test_a_second_pass_changes_nothing() -> None:
    order = _challenge()
    _end(order)
    until = order.administration_end
    assert _end(order) == []
    assert order.administration_end == until


def test_an_anuric_day_ends_the_course_at_the_next_midnight() -> None:
    order = _challenge()
    anuric = load_crystalloid_course_rules().anuria_ml_per_day - 1
    _end(order, day_start=datetime(2025, 10, 11), io_records=[_io(date(2025, 10, 10), anuric)])
    # The midnight is earlier than the course length from 05:27.
    assert order.administration_end <= datetime(2025, 10, 11)


def test_a_day_with_urine_does_not_end_the_course() -> None:
    order = _challenge()
    enough = load_crystalloid_course_rules().anuria_ml_per_day
    _end(order, day_start=datetime(2025, 10, 11), io_records=[_io(date(2025, 10, 10), enough)])
    assert order.administration_end == _START + timedelta(hours=load_crystalloid_course_rules().course_hours)


def test_a_potassium_at_the_treatment_threshold_ends_the_course_at_its_result() -> None:
    order = _challenge()
    at = _START + timedelta(hours=1)
    _end(order, potassium=[(_START + timedelta(minutes=10), 5.9), (at, 6.0)])
    assert order.administration_end == at


def test_a_potassium_below_the_threshold_does_not_end_the_course() -> None:
    order = _challenge()
    _end(order, potassium=[(_START + timedelta(hours=1), 5.9)])
    assert order.administration_end == _START + timedelta(hours=load_crystalloid_course_rules().course_hours)


def test_the_start_of_dialysis_ends_the_course_at_the_session() -> None:
    order = _challenge()
    session = _START + timedelta(hours=2)
    _end(order, dialysis_starts=[session + timedelta(days=2), session])
    assert order.administration_end == session


def test_a_course_ends_at_the_earliest_of_the_ends() -> None:
    order = _challenge()
    _end(
        order,
        potassium=[(_START + timedelta(hours=3), 6.5)],
        dialysis_starts=[_START + timedelta(hours=2)],
    )
    assert order.administration_end == _START + timedelta(hours=2)


def test_a_course_never_ends_before_it_starts() -> None:
    order = _challenge()
    _end(order, dialysis_starts=[_START - timedelta(hours=5)])
    assert order.administration_end is None or order.administration_end >= _START


def test_only_challenge_orders_are_read() -> None:
    maintenance = _challenge("maintenance")
    assert _end(maintenance, dialysis_starts=[_START + timedelta(hours=1)]) == []
    assert maintenance.administration_end is None
    stopped = _challenge()
    stopped.status = OrderStatus.STOPPED
    assert _end(stopped) == []


def test_the_rules_are_data() -> None:
    rules = load_crystalloid_course_rules()
    assert 0 < rules.course_hours <= 24
    assert rules.anuria_ml_per_day > 0


def test_the_daily_loop_step_and_the_mar_give_no_fluid_after_the_first_end() -> None:
    from types import SimpleNamespace

    from clinosim import determinism
    from clinosim.modules.order.mar import generate_mar
    from clinosim.simulator import daily_loop as dl
    from clinosim.types.clinical import PhysiologicalState
    from clinosim.types.patient import PatientProfile
    from clinosim.types.procedure import ProcedureRecord

    class _Roster:
        members: list = []

        def get_by_role(self, role: str, department: str | None = None) -> list:
            return []

    admit = datetime(2025, 10, 10, 8, 26)
    order = Order(
        order_id="O-LR",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name="Lactated Ringer solution",
        drug_id="lactated_ringer_solution",
        fluid_regimen="challenge",
        status=OrderStatus.PLACED,
        ordered_datetime=datetime(2025, 10, 10, 5, 27),
        dose_quantity=500.0,
        dose_unit="mL/h",
        route="IV",
        frequency="CONTINUOUS",
        frequency_per_day=24,
    )
    stay = SimpleNamespace(admission_datetime=admit)
    session = ProcedureRecord(
        procedure_type=crystalloid_course_rules_procedure(),
        start_datetime=datetime(2025, 10, 12, 14),
    )
    run = dl._Run(state=PhysiologicalState(), differential=None, orders=[order], dvt_prophylaxis_planned=False)
    run.escalation_procedures.append(session)
    dl._end_crystalloid_challenge(stay, run, 0)
    assert order.administration_end is not None and order.administration_end < datetime(2025, 10, 11)
    patient = PatientProfile(patient_id="P1")
    for day in range(6):
        given = generate_mar(
            patient,
            [order],
            day,
            admit,
            department="internal_medicine",
            roster=_Roster(),
            rng=determinism.default_rng(1),
        )
        assert all(m.scheduled_datetime < order.administration_end for m in given), day
        if day >= 1:
            assert given == []


def crystalloid_course_rules_procedure() -> str:
    from clinosim.modules.renal.renal_replacement import load_renal_replacement_rules

    return load_renal_replacement_rules().procedure_type
