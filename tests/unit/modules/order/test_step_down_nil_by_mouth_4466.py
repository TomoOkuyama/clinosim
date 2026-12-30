"""Issue #4466: a parenteral course continues while its oral step-down cannot be swallowed.

The asthma exacerbation's IV methylprednisolone is followed in hospital by an
oral corticosteroid (Issue #4113). Every oral dose scheduled while the patient
is nil by mouth (on the ventilator, on non-invasive ventilation, a P / U AVPU
reading) is held (Issue #3552), so a ventilated patient went 60 to 108 hours
without a systemic corticosteroid. GINA 2023 report, chapter 4: "Intravenous
corticosteroids can be administered when patients are too dyspneic to
swallow; if the patient is vomiting; or when patients require non-invasive
ventilation or intubation."

``continue_parenteral_while_nil_by_mouth`` runs before each day's MAR: while
the patient is nil by mouth at the switch, the IV course continues and the
switch moves to the oral drug's slot on the next day; when the oral drug has
started and the patient is nil by mouth at its dose time, the IV drug is
given again from that dose until the next one, extended day by day.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.order.step_down import continue_parenteral_while_nil_by_mouth
from clinosim.simulator.oral_intake import apply_oral_intake_holds
from clinosim.types.encounter import MedicationAdministration, Order
from clinosim.types.patient import PatientProfile
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

_ADMIT = datetime(2026, 3, 2, 9, 30)
_ORAL = {"us": "prednisone", "japan": "prednisolone"}
_STEROIDS = {"methylprednisolone", "prednisone", "prednisolone"}


@pytest.fixture
def patient(patient_factory) -> PatientProfile:
    return patient_factory(patient_id="P1", age=45, sex="F")


def _orders(country: str) -> list[Order]:
    return place_admission_orders(
        load_disease_protocol("asthma_exacerbation").model_dump(),
        "P1",
        "E1",
        _ADMIT,
        country,
        np.random.default_rng(7),
        ordered_by="DR1",
        patient_weight_kg=60.0,
    )


def _steroid_orders(orders: list[Order], country: str) -> tuple[Order, Order]:
    (iv,) = [o for o in orders if o.drug_id == "methylprednisolone" and not o.single_dose]
    (oral,) = [o for o in orders if o.drug_id == _ORAL[country]]
    return iv, oral


def _ventilated(start: datetime, end: datetime) -> Callable[[datetime], bool]:
    return lambda at: start <= at < end


def _run(
    patient: PatientProfile, orders: list[Order], days: int, npo: Callable[[datetime], bool]
) -> list[MedicationAdministration]:
    """The stay's MAR, day by day as the daily loop runs it: the step-down
    check before the day's MAR, the nil-by-mouth hold after it."""
    mars: list[MedicationAdministration] = []
    for day in range(days):
        on = _ADMIT.date() + timedelta(days=day)
        orders.extend(continue_parenteral_while_nil_by_mouth(orders, on, npo))
        today = generate_mar(patient, orders, day, _ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day))
        apply_oral_intake_holds(today, [], npo)
        mars.extend(today)
    return mars


def _given(mars: list[MedicationAdministration]) -> list[datetime]:
    return sorted(m.scheduled_datetime for m in mars if m.status == "given" and m.drug_id in _STEROIDS)


def _longest_gap(times: list[datetime]) -> timedelta:
    return max(b - a for a, b in zip(times, times[1:]))


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_iv_course_continues_until_the_patient_can_swallow(country: str, patient: PatientProfile) -> None:
    """Ventilated from day 1 to the start of day 5: the switch (day 3, 08:00)
    moves to day 5, 08:00; the IV course is given until then and the oral
    course of 5 days follows."""
    orders = _orders(country)
    iv, oral = _steroid_orders(orders, country)
    switch = oral.administration_start
    assert switch == datetime(2026, 3, 5, 8, 0)
    extubated = datetime(2026, 3, 7)
    mars = _run(patient, orders, 14, _ventilated(datetime(2026, 3, 3, 10), extubated))
    assert oral.administration_start == iv.administration_end == datetime(2026, 3, 7, 8, 0)
    # no oral dose is held: none was due while the patient was ventilated
    assert not [m for m in mars if m.order_id == oral.order_id and m.status != "given"]
    oral_due = sorted(m.scheduled_datetime for m in mars if m.order_id == oral.order_id)
    assert len(oral_due) == 5 and oral_due[0] == datetime(2026, 3, 7, 8, 0)
    iv_due = sorted(m.scheduled_datetime for m in mars if m.order_id == iv.order_id and m.status == "given")
    assert iv_due[-1] < oral_due[0] and iv_due[-1].date() == date(2026, 3, 6)
    # up to the first oral dose, no pause longer than the IV course's own
    # dosing interval; the oral drug follows once a day
    up_to_switch = [t for t in _given(mars) if t <= oral_due[0]]
    assert _longest_gap(up_to_switch) <= _longest_gap(iv_due)
    assert _longest_gap(_given(mars)) <= timedelta(days=1)
    # no IV order was added: the course itself continued
    assert not [o for o in orders if o.order_id.startswith(f"{iv.order_id}-") and o.order_id != oral.order_id]


@pytest.mark.parametrize("country", ["us", "japan"])
def test_the_iv_drug_is_given_again_when_the_patient_cannot_swallow_after_the_switch(
    country: str, patient: PatientProfile
) -> None:
    """Ventilated from day 4, 12:00 to the start of day 7: the oral drug was
    given on days 3 and 4; from day 5, 08:00 (its dose time) the IV drug is
    given again until day 7, 08:00, when the oral drug is given again."""
    orders = _orders(country)
    iv, oral = _steroid_orders(orders, country)
    mars = _run(patient, orders, 14, _ventilated(datetime(2026, 3, 6, 12), datetime(2026, 3, 8)))
    resumed = [o for o in orders if o.order_id.startswith(f"{iv.order_id}-RESUMED")]
    assert len(resumed) == 1
    (again,) = resumed
    assert again.drug_id == "methylprednisolone" and again.route == iv.route
    assert again.administration_start == datetime(2026, 3, 7, 8, 0)
    assert again.administration_end == datetime(2026, 3, 8, 8, 0)
    assert again.first_dose_at_start
    again_due = sorted(m.scheduled_datetime for m in mars if m.order_id == again.order_id and m.status == "given")
    assert again_due[0] == datetime(2026, 3, 7, 8, 0) and again_due[-1] < datetime(2026, 3, 8, 8, 0)
    # the oral doses due while ventilated are held as before (Issue #3552)
    held = sorted(m.scheduled_datetime for m in mars if m.order_id == oral.order_id and m.status == "held")
    assert held == [datetime(2026, 3, 7, 8, 0)]
    # no pause longer than the oral drug's own interval (once daily)
    assert _longest_gap(_given(mars)) <= timedelta(days=1)


def test_nothing_changes_when_the_patient_can_swallow(patient: PatientProfile) -> None:
    orders = _orders("us")
    before = [(o.order_id, o.administration_start, o.administration_end) for o in orders]
    mars = _run(patient, orders, 14, lambda at: False)
    assert [(o.order_id, o.administration_start, o.administration_end) for o in orders] == before
    assert mars


def test_an_oral_drug_that_is_no_step_down_is_not_changed() -> None:
    """Only the oral order of a step-down (``prior_order_id`` = its parenteral
    course) moves; another oral order keeps its schedule (and is held, Issue #3552)."""
    oral = Order(
        order_id="O1",
        drug_id="prednisone",
        route="PO",
        frequency_per_day=1,
        duration_days=5,
        administration_start=datetime(2026, 3, 5, 8, 0),
        first_dose_at_start=True,
    )
    oral.order_type = oral.order_type.MEDICATION
    assert continue_parenteral_while_nil_by_mouth([oral], date(2026, 3, 5), lambda at: True) == []
    assert oral.administration_start == datetime(2026, 3, 5, 8, 0)
