"""No order is placed after the patient's death (Issue #4039).

The death time is the midnight after the last hospital day, while a hospital
day runs 24 hours from the admission time, so an evening admission has the
death day's treatment escalation (placed 10 hours into the day), archetype
work-up and medication changes dated after the death. Labs and administrations
were already cut; every other order is now cut too.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_demographics
from clinosim.modules.clinical_course.terminal_course import drop_orders_after_death
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.healthcare_system.loader import load_healthcare_config
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.population.engine import LifeEvent
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator.enrichers import register_builtin_enrichers
from clinosim.simulator.inpatient import _simulate_patient
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import Order, OrderType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

DEATH = datetime(2026, 4, 20, 0, 23)


def order(oid: str, at: datetime, kind: OrderType = OrderType.MEDICATION) -> Order:
    return Order(order_id=oid, order_type=kind, display_name=oid, ordered_datetime=at)


def test_an_order_placed_after_the_death_is_dropped() -> None:
    orders = [
        order("before", DEATH - timedelta(hours=3)),
        order("at", DEATH),
        order("escalation", DEATH + timedelta(hours=8)),
        order("imaging", DEATH + timedelta(hours=9), OrderType.IMAGING),
        order("diet", DEATH + timedelta(minutes=1), OrderType.DIET),
    ]
    drop_orders_after_death(orders, DEATH)
    assert [o.order_id for o in orders] == ["before", "at"]


DISEASE = "sepsis"
EVENT = datetime(2026, 4, 16)
SEEDS = (1, 9)  # evening admissions: the day-3 escalation (and for seed 9 the archetype changes) follow the death


def simulate_death_on_day_three(rng_seed: int) -> CIFPatientRecord:
    config = SimulatorConfig(random_seed=7, country="US", snapshot_date="2027-01-01")
    rng = determinism.default_rng(7)
    roster = generate_roster(config.hospital_scale, "US", rng)
    register_builtin_enrichers()
    person = PersonRecord(
        person_id="POP-T4039",
        household_id="HH-T4039",
        age=78,
        sex="M",
        date_of_birth=date(1948, 1, 1),
        family_name="F",
        given_name="G",
    )
    patient = activate_patient(person, rng, load_demographics("US"))
    event = LifeEvent(
        person_id=patient.patient_id,
        event_type="forced",
        event_date=EVENT,
        severity=0.8,
        disease_id=DISEASE,
        requires_hospital=True,
        condition_type="known_disease",
    )
    return _simulate_patient(
        patient,
        event,
        DISEASE,
        load_disease_protocol(DISEASE),
        load_healthcare_config("US"),
        roster,
        config,
        determinism.default_rng(rng_seed),
        population_death_date=(EVENT + timedelta(days=4)).date(),
    )


@pytest.mark.parametrize("rng_seed", SEEDS)
def test_a_death_on_the_escalation_day_leaves_no_order_after_the_death(rng_seed: int) -> None:
    record = simulate_death_on_day_three(rng_seed)
    assert record.deceased
    death = record.encounters[0].discharge_datetime
    assert record.encounters[0].admission_datetime.hour >= 16
    assert [o.order_id for o in record.orders if o.ordered_datetime > death] == []
    assert record.orders
