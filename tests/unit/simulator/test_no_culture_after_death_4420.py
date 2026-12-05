"""No culture is reported after the patient's death (Issue #4420).

A culture is reported two or three days after its collection, so a culture
drawn on the last days of a stay that ends in death would be reported after
the death. The lab rule of Issue #3280 applies: a report timed after the death
is not in the record, and the order whose specimen it reports is cancelled.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim import fired_counters
from clinosim.modules.clinical_course.terminal_course import drop_cultures_after_death
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.microbiology import MicrobiologyResult

pytestmark = pytest.mark.unit

ENC = "ENC-T4420"
DEATH = datetime(2026, 4, 20, 0, 23)


def culture_order(oid: str, name: str, at: datetime) -> Order:
    return Order(
        order_id=oid,
        encounter_id=ENC,
        order_type=OrderType.LAB,
        display_name=name,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
    )


def culture(specimen: str, collected: datetime, days: int) -> MicrobiologyResult:
    return MicrobiologyResult(
        encounter_id=ENC,
        specimen=specimen,
        collected_datetime=collected,
        reported_datetime=collected + timedelta(days=days),
    )


def test_a_culture_reported_after_the_death_is_dropped_and_its_order_cancelled() -> None:
    early = DEATH - timedelta(days=4)
    late = DEATH - timedelta(days=1)
    orders = [
        culture_order("blood-early", "Blood_culture_x2", early),
        culture_order("blood-late-1", "Blood_culture_x2", late),
        culture_order("blood-late-2", "Blood_culture_x2", late),
        culture_order("sputum-late", "Sputum_culture", late),
        culture_order("cbc-late", "CBC", late),
    ]
    microbiology = [culture("blood", early, 2), culture("blood", late, 2), culture("sputum", late, 3)]
    fired_counters.reset()

    drop_cultures_after_death(orders, microbiology, DEATH)

    assert [(m.specimen, m.collected_datetime) for m in microbiology] == [("blood", early)]
    status = {o.order_id: o.status for o in orders}
    assert status == {
        "blood-early": OrderStatus.PLACED,
        "blood-late-1": OrderStatus.CANCELLED,
        "blood-late-2": OrderStatus.CANCELLED,
        "sputum-late": OrderStatus.CANCELLED,
        "cbc-late": OrderStatus.PLACED,
    }
    assert fired_counters.snapshot() == {"microbiology.after_death.dropped": 2}


def test_a_culture_reported_at_the_death_is_kept() -> None:
    at = DEATH - timedelta(days=2)
    orders = [culture_order("blood", "Blood_culture", at)]
    microbiology = [culture("blood", at, 2)]

    drop_cultures_after_death(orders, microbiology, DEATH)

    assert len(microbiology) == 1
    assert orders[0].status == OrderStatus.PLACED


def test_a_forced_death_has_no_culture_reported_after_it() -> None:
    """The stays of the issue: severe bacterial pneumonia in a man of 90 with CKD stage 5; among the
    first eight stays of seed 47 (US, sudden deterioration) a stay dies with a blood culture of the day
    before still out (seed 47 since the discharge holds of Issue #4574 changed the random course; eight
    since the perfusion readers of Issue #4539 did)."""
    scenario = ForcedScenario(
        disease_id="bacterial_pneumonia",
        count=8,
        severity="severe",
        archetype="sudden_deterioration",
        patient_overrides={"age": 90, "sex": "M", "chronic_conditions": ["N18.5"]},
    )
    dataset = run_forced(scenario, SimulatorConfig(random_seed=47, country="US"))
    dead = [r for r in dataset.patients if r.patient.death_datetime is not None]
    assert dead, "the scenario no longer produces a death; pick a stay that does"
    for record in dead:
        death = record.patient.death_datetime
        assert [m.reported_datetime for m in record.microbiology if m.reported_datetime > death] == []
    assert fired_counters.snapshot().get("microbiology.after_death.dropped", 0) >= 1
