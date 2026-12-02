"""Issue #4430: the scheduled doses of the discharge day are on the record.

The discharge falls on a calendar day the day loop never charted, so before the
fix a forced pneumonia stay (US) had no administration on the discharge date at
all, although the patient was in hospital until a 09:00-16:00 discharge. Every
discharged stay now has its morning doses charted, none after the discharge
time and none before its order; a stay still open at the snapshot gets nothing
after the snapshot.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.integration


def _scenario(count: int) -> ForcedScenario:
    return ForcedScenario(
        disease_id="bacterial_pneumonia",
        count=count,
        severity="moderate",
        archetype="smooth_recovery",
        patient_overrides={"age": 70, "sex": "F", "chronic_conditions": ["I10"]},
    )


def _when(m):  # type: ignore[no-untyped-def]
    return m.actual_datetime or m.scheduled_datetime


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_discharged_stay_charts_its_discharge_day_doses(country: str) -> None:
    dataset = run_forced(_scenario(6), SimulatorConfig(random_seed=42, country=country))
    stays = 0
    for rec in dataset.patients:
        for enc in rec.encounters:
            if enc.discharge_datetime is None:
                continue
            orders = {o.order_id: o for o in rec.orders if o.encounter_id == enc.encounter_id}
            doses = [m for m in rec.medication_administrations if m.order_id in orders]
            dc = enc.discharge_datetime
            assert all(_when(m) <= dc for m in doses), f"{enc.encounter_id}: a dose after the discharge or death"
            if rec.deceased:
                continue  # a stay ending in death has no discharge day
            stays += 1
            on_discharge_day = [m for m in doses if _when(m).date() == dc.date()]
            assert on_discharge_day, f"{enc.encounter_id}: no dose on the discharge day before {dc}"
            assert all(
                _when(m) >= orders[m.order_id].ordered_datetime for m in doses if orders[m.order_id].ordered_datetime
            ), f"{enc.encounter_id}: a dose before its order"
    assert stays > 0


def test_a_stay_open_at_the_snapshot_has_no_dose_after_it() -> None:
    snapshot = "2024-06-17"
    dataset = run_forced(_scenario(4), SimulatorConfig(random_seed=42, country="US", snapshot_date=snapshot))
    cut = datetime.strptime(snapshot, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
    open_stays = 0
    for rec in dataset.patients:
        for enc in rec.encounters:
            if enc.discharge_datetime is not None:
                continue
            open_stays += 1
            ids = {o.order_id for o in rec.orders if o.encounter_id == enc.encounter_id}
            assert all(_when(m) <= cut for m in rec.medication_administrations if m.order_id in ids)
    assert open_stays > 0
