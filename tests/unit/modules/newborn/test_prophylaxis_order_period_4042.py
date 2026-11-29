"""Issue #4042: a newborn prophylaxis order's period covers every dose charted under it."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.newborn import enrich_newborn
from clinosim.types.clinical import ConditionEvent
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit


def _newborn_record(los_days: int) -> CIFPatientRecord:
    admit = datetime(2026, 6, 1, 10, 0)
    enc = Encounter(
        encounter_id="ENC-BABY-1",
        patient_id="POP-000001-BABY",
        encounter_type=EncounterType.INPATIENT,
        admission_datetime=admit,
        discharge_datetime=admit + timedelta(days=los_days),
    )
    return CIFPatientRecord(
        patient=PatientProfile(patient_id="POP-000001-BABY", sex="M", age=0),
        encounters=[enc],
        condition_event=ConditionEvent(
            condition_id="COND-POP-000001-BABY-BIRTH",
            condition_type="newborn_birth",
            ground_truth_diseases=["Z38.0"],
        ),
    )


def _enrich(country: str, los_days: int) -> CIFPatientRecord:
    rec = _newborn_record(los_days)
    from types import SimpleNamespace

    enrich_newborn(SimpleNamespace(records=[rec], config=SimpleNamespace(country=country), roster=None))
    return rec


@pytest.mark.parametrize("country", ["JP", "US"])
@pytest.mark.parametrize("los_days", [3, 7, 9])
def test_every_prophylaxis_dose_is_inside_its_order_period(country: str, los_days: int) -> None:
    rec = _enrich(country, los_days)
    orders = {o.order_id: o for o in rec.orders}
    assert rec.medication_administrations
    for mar in rec.medication_administrations:
        order = orders[mar.order_id]
        given = mar.actual_datetime or mar.scheduled_datetime
        assert order.end_datetime is not None and given <= order.end_datetime, (mar.order_id, given)


def test_jp_two_dose_order_ends_at_the_last_dose() -> None:
    rec = _enrich("JP", 7)
    vitk = [m for m in rec.medication_administrations if m.order_id.endswith("-VITK")]
    assert len(vitk) == 2
    order = next(o for o in rec.orders if o.order_id.endswith("-VITK"))
    assert order.end_datetime == max(m.actual_datetime for m in vitk)
