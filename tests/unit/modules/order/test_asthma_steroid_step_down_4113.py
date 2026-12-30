"""Issue #4113: the systemic steroid of an asthma exacerbation continues after the IV course.

The protocol gives IV methylprednisolone for 3 days (``drugs.first_line``,
``duration_days: 3``) and the oral steroid (prednisolone in Japan, prednisone in
the US) only on the discharge prescription (``drugs.discharge_oral``). In
between, the patient stayed in hospital with no systemic steroid: 112 h (US)
and 230 h (Japan) on the forced corpus. The IV entry now names its oral
step-down (``step_down``: the drug of a ``discharge_oral`` entry), which is
ordered with the IV course and given in hospital from the oral drug's first
scheduled dose at or after the end of the IV course; the IV course runs until
then (``administration_end``). The discharge prescription continues the days of
the oral course that remain at discharge, none once it ended in hospital.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.mar import generate_mar
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import Order
from clinosim.types.patient import PatientProfile
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 2, 9, 30)
_ORAL = {"us": "prednisone", "japan": "prednisolone"}


@pytest.fixture
def patient(patient_factory) -> PatientProfile:
    return patient_factory(patient_id="P1", age=45, sex="F")


def _orders(country: str) -> tuple[Order, Order]:
    orders = place_admission_orders(
        load_disease_protocol("asthma_exacerbation").model_dump(),
        "P1",
        "E1",
        _ADMIT,
        country,
        np.random.default_rng(7),
        ordered_by="DR1",
        patient_weight_kg=60.0,
    )
    (iv,) = [o for o in orders if o.drug_id == "methylprednisolone"]
    oral = [o for o in orders if o.drug_id == _ORAL[country]]
    assert len(oral) == 1, "the oral steroid is ordered with the IV course"
    return iv, oral[0]


def _given(patient: PatientProfile, orders: list[Order], days: int) -> list[tuple[datetime, datetime, str]]:
    """(given, scheduled, order id) of every dose given, in time order."""
    out: list[tuple[datetime, datetime, str]] = []
    for day in range(days):
        for m in generate_mar(patient, orders, day, _ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day)):
            if m.status == "given":
                out.append((m.actual_datetime or m.scheduled_datetime, m.scheduled_datetime, m.order_id))
    return sorted(out)


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_oral_steroid_is_ordered_with_the_iv_course_and_starts_at_its_first_dose_after_it(country: str) -> None:
    iv, oral = _orders(country)
    # "duration_days: 3": the IV course is given on three calendar days from
    # the day it starts; the oral drug's first scheduled dose (once daily,
    # 08:00) is on the day after
    first_day = max(iv.ordered_datetime.date(), _ADMIT.date())
    switch = datetime.combine(first_day + timedelta(days=3), datetime.min.time()) + timedelta(hours=8)
    assert iv.administration_end == switch
    assert oral.administration_start == switch
    assert oral.route == "PO" and oral.duration_days == 5  # the discharge_oral entry's course
    assert oral.prior_order_id == iv.order_id  # the oral order replaces the IV course
    assert oral.ordered_datetime == iv.ordered_datetime


@pytest.mark.parametrize("country", ["us", "japan"])
def test_no_gap_in_the_systemic_steroid_at_the_switch(country: str, patient: PatientProfile) -> None:
    iv, oral = _orders(country)
    given = _given(patient, [iv, oral], 12)
    iv_times = [t for t, _, oid in given if oid == iv.order_id]
    oral_times = [t for t, _, oid in given if oid == oral.order_id]
    assert iv_times and oral_times
    assert iv_times[-1] < oral_times[0]
    # the first oral dose is due at the switch, where the IV course stops
    assert min(s for _, s, oid in given if oid == oral.order_id) == iv.administration_end
    # the switch leaves no longer pause than the IV course's own dosing
    # interval (doses as scheduled, before the charting jitter)
    iv_due = sorted(s for _, s, oid in given if oid == iv.order_id)
    longest_iv_interval = max(b - a for a, b in zip(iv_due, iv_due[1:]))
    assert iv.administration_end - iv_due[-1] <= longest_iv_interval
    # one oral dose a day for the five days of the course
    assert len(oral_times) == 5
    oral_due = sorted(s for _, s, oid in given if oid == oral.order_id)
    assert all(b - a == timedelta(days=1) for a, b in zip(oral_due, oral_due[1:]))


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_iv_course_keeps_its_doses(country: str, patient: PatientProfile) -> None:
    """The IV course gives the doses of its three days as before; only the oral
    course follows it."""
    iv, oral = _orders(country)
    alone = replace(iv, administration_end=None)
    with_switch = [s for _, s, oid in _given(patient, [iv, oral], 12) if oid == iv.order_id]
    assert with_switch == [s for _, s, _ in _given(patient, [alone], 12)]


def test_an_iv_course_written_in_the_ed_the_evening_before_counts_from_the_admission_day(
    patient: PatientProfile,
) -> None:
    from clinosim.modules.order.step_down import link_step_down

    iv, oral = _orders("japan")
    iv.ordered_datetime = oral.ordered_datetime = _ADMIT - timedelta(hours=11)  # 22:30 the day before
    link_step_down([iv], [oral], _ADMIT)
    assert oral.administration_start == datetime(2026, 3, 5, 8, 0)  # admission day + 3 days, 08:00
    given = _given(patient, [iv, oral], 8)
    # the MAR gives the course from the admission day (Issue #3640): three days
    assert {s.date() for _, s, oid in given if oid == iv.order_id} == {datetime(2026, 3, d).date() for d in (2, 3, 4)}


def test_the_days_of_the_oral_course_left_at_discharge(patient: PatientProfile) -> None:
    """The course's days less the days on which the stay charted a dose of it."""
    from clinosim.modules.order.step_down import step_down_days_left

    iv, oral = _orders("us")
    mars = [
        m
        for day in range(12)
        for m in generate_mar(patient, [iv, oral], day, _ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day))
    ]

    def charted_until(end: datetime) -> list:
        return [m for m in mars if m.scheduled_datetime < end]

    start = oral.administration_start
    # discharged before the switch: the whole course is left
    assert step_down_days_left([iv, oral], charted_until(start)) == {"prednisone": 5}
    # three doses charted (days 1-3 of 5): two days left
    assert step_down_days_left([iv, oral], charted_until(start + timedelta(days=2, hours=3))) == {"prednisone": 2}
    # a held dose is a day of the course too
    held = charted_until(start + timedelta(days=2, hours=3))
    next(m for m in held if m.order_id == oral.order_id).status = "held"
    assert step_down_days_left([iv, oral], held) == {"prednisone": 2}
    # discharged after the course: nothing left
    assert step_down_days_left([iv, oral], mars) == {"prednisone": 0}
    # an order that was cancelled is not a course
    oral.status = oral.status.CANCELLED
    assert step_down_days_left([iv, oral], mars) == {}


@pytest.mark.parametrize(("left", "expected"), [(None, 5), (2, 2), (0, None)])
def test_the_discharge_prescription_continues_the_days_left(
    left: int | None, expected: int | None, patient: PatientProfile
) -> None:
    rx = build_discharge_rx(
        patient,
        "asthma_exacerbation",
        load_disease_protocol("asthma_exacerbation"),
        "DR1",
        _ADMIT,
        np.random.default_rng(0),
        encounter_id="E1",
        country_key="us",
        course_days_left={} if left is None else {"prednisone": left},
    )
    steroid = [it for it in rx.items if it["drug_id"] == "prednisone"] if rx.items else []
    if expected is None:
        assert not steroid
    else:
        assert [it["duration_days"] for it in steroid] == [expected]


def test_a_step_down_names_an_oral_discharge_entry_of_its_country() -> None:
    from clinosim.modules.disease.protocol import validate_first_line_step_down

    drugs = {
        "first_line": {"us": [{"drug_id": "methylprednisolone", "dose": "40mg IV q8h", "duration_days": 3}]},
        "discharge_oral": {"us": [{"drug_id": "prednisone", "dose": "40mg PO daily", "duration_days": 5}]},
    }
    drugs["first_line"]["us"][0]["step_down"] = "prednisone"
    validate_first_line_step_down("d", drugs)
    drugs["first_line"]["us"][0]["step_down"] = "prednisolone"
    with pytest.raises(ValueError, match="step_down"):
        validate_first_line_step_down("d", drugs)
    drugs["first_line"]["us"][0]["step_down"] = "prednisone"
    del drugs["first_line"]["us"][0]["duration_days"]
    with pytest.raises(ValueError, match="duration_days"):
        validate_first_line_step_down("d", drugs)
