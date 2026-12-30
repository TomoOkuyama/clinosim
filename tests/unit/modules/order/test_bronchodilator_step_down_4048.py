"""Issue #4048: the short-acting bronchodilator of a COPD exacerbation steps down over the stay.

The nebulised albuterol of the exacerbation ran at six administrations a day
for the whole stay. Its ``drugs.first_line`` entry now carries a ``schedule``
on the course clock (ADR AD-73): every 4 hours, then every 6 hours, then as
needed (charted on a respiratory-distress trigger), and no step with a fixed
clock runs on the day of discharge.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

import pytest

from clinosim import determinism
from clinosim.codes.drugs import is_same_drug
from clinosim.modules.clinical_course.engine import course_time_scale
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.dose_steps import end_scheduled_steps, step_end_days
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.order.mar_schedule import is_triggered_prn, prn_category
from clinosim.modules.order.prn_bronchodilator import is_bronchodilator_due
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig
from clinosim.types.encounter import Order, VitalSignRecord

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 2, 9, 30)


def _albuterol(country: str, severity: str = "moderate") -> list[Order]:
    protocol = load_disease_protocol("copd_exacerbation")
    orders = place_admission_orders(
        protocol.model_dump(),
        "P1",
        "E1",
        _ADMIT,
        country=country,
        rng=determinism.default_rng(1),
        course_time_scale=course_time_scale("copd_exacerbation", severity),
    )
    return [o for o in orders if o.drug_id and is_same_drug(o.display_name, "albuterol")] or [
        o for o in orders if "albuterol" in (o.display_name or "").lower()
    ]


@pytest.mark.parametrize("country", ["us", "japan"])
def test_albuterol_is_ordered_in_three_steps(country: str) -> None:
    steps = sorted(_albuterol(country), key=lambda o: o.order_id)
    assert [o.order_id.rsplit("-", 1)[1] for o in steps] == ["STEP1", "STEP2", "STEP3"]
    assert [o.frequency_per_day for o in steps] == [6, 4, 6]
    assert [is_triggered_prn(o) for o in steps] == [False, False, True]
    # each step starts when the one before ends, and replaces it
    assert steps[0].administration_end == steps[1].administration_start
    assert steps[1].administration_end == steps[2].administration_start
    assert steps[1].prior_order_id == steps[0].order_id and steps[2].prior_order_id == steps[1].order_id
    assert steps[2].administration_end is None
    # a step is dated its start: one step of the drug runs at a time (invariant medication.ingredient_running_twice)
    assert [o.ordered_datetime for o in steps[1:]] == [o.administration_start for o in steps[1:]]


def test_steps_end_on_the_course_clock() -> None:
    schedule = {
        "clock": "course",
        "steps": [{"dose": "a", "until_day": 4}, {"dose": "b", "until_day": 8}, {"dose": "c"}],
    }
    assert step_end_days(schedule, 2.4) == [2, 3, None]
    assert step_end_days(schedule, 1.0) == [4, 8, None]  # a scale of 1 is the authored course
    assert step_end_days({**schedule, "clock": "calendar"}, 2.4) == [4, 8, None]  # the default clock is the calendar
    # a faster course never collapses two steps onto one day
    assert step_end_days(schedule, 10.0) == [1, 2, None]


def test_slower_course_steps_down_later() -> None:
    severe = sorted(_albuterol("us", "severe"), key=lambda o: o.order_id)
    mild = sorted(_albuterol("us", "mild"), key=lambda o: o.order_id)
    assert severe[0].administration_end > mild[0].administration_end  # scale 2.25 against 2.67


def _mar_per_day(orders: list[Order], days: int, patient) -> dict[int, int]:
    from clinosim.types.staff import StaffRoster

    out: Counter[int] = Counter()
    for day in range(days):
        for m in generate_mar(
            patient,
            orders,
            day,
            _ADMIT,
            department="pulmonology",
            roster=StaffRoster(),
            rng=determinism.default_rng(day),
        ):
            if m.status == "given":
                out[(m.scheduled_datetime.date() - _ADMIT.date()).days] += 1
    return dict(out)


def test_administrations_fall_over_the_stay(patient_factory) -> None:
    patient = patient_factory(patient_id="P1", age=70, sex="M")
    per_day = _mar_per_day(_albuterol("us"), 6, patient)
    assert per_day[1] >= 5 and per_day[2] >= 3  # intensive while acutely ill, then every 6 hours
    assert per_day.get(3, 0) == 0 and per_day.get(5, 0) == 0  # as needed: nothing on a fixed clock


def test_a_stepped_order_does_not_run_on_the_discharge_day() -> None:
    orders = _albuterol("us")
    discharge_day_start = datetime(2026, 3, 3)  # the second step still runs there
    assert end_scheduled_steps(orders, discharge_day_start) == 2
    scheduled = [o for o in orders if not is_triggered_prn(o)]
    assert all(o.administration_end <= discharge_day_start for o in scheduled)
    assert [o for o in orders if is_triggered_prn(o)][0].administration_end is None  # the as-needed step stays


def test_prn_bronchodilator_is_charted_on_its_trigger() -> None:
    assert prn_category("Albuterol") == "bronchodilator"
    assert prn_category("Salbutamol") == "bronchodilator"
    assert prn_category("Ipratropium") is None  # scheduled
    assert is_bronchodilator_due(VitalSignRecord(spo2=88.0, respiratory_rate=18))
    assert is_bronchodilator_due(VitalSignRecord(spo2=95.0, respiratory_rate=26))
    assert not is_bronchodilator_due(VitalSignRecord(spo2=94.0, respiratory_rate=18))
    assert not is_bronchodilator_due(VitalSignRecord())  # nothing measured, nothing called for


@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_stay_has_the_acute_schedule_on_the_discharge_day(country: str) -> None:
    dataset = run_forced(
        ForcedScenario(disease_id="copd_exacerbation", count=8, severity="moderate"),
        SimulatorConfig(random_seed=42, country=country),
    )
    for record in dataset.patients:
        orders = {o.order_id: o for o in record.orders}
        for enc in record.encounters:
            if enc.discharge_datetime is None:
                continue
            for m in record.medication_administrations:
                order = orders.get(m.order_id)
                if order is None or order.encounter_id != enc.encounter_id or "albuterol" not in m.drug_name.lower():
                    continue
                if m.scheduled_datetime.date() == enc.discharge_datetime.date():
                    assert is_triggered_prn(order), (m.order_id, m.scheduled_datetime)


def test_a_schedule_with_a_step_down_is_refused() -> None:
    from clinosim.modules.disease.protocol import validate_first_line_schedule

    entry = {"drug_id": "albuterol", "schedule": {"steps": [{"dose": "a"}]}, "step_down": "x"}
    with pytest.raises(ValueError, match="replaces step_down"):
        validate_first_line_schedule("d", {"first_line": {"us": [entry]}})
    one_of = {"drug_id": "albuterol", "schedule": {"steps": [{"dose": "a"}]}}
    with pytest.raises(ValueError, match="one_of"):
        validate_first_line_schedule("d", {"first_line": {"select": "one_of", "us": [one_of]}})
