"""The output view at the end date: every cut of the simulation's whole stays lives in ``snapshot_view``."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from clinosim.simulator.engine import finish_run, simulate_forward
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterStatus, EncounterType, Order, OrderResult, OrderStatus, OrderType
from clinosim.types.output import CIFPatientRecord
from tests.factories.views import delivery_records, inpatient_record

pytestmark = pytest.mark.unit

CUTOFF = datetime(2025, 6, 17, 23, 59, 59)


def test_open_stay_is_shown_in_progress() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-20T11:00", died=True)
    view_records_at([rec], CUTOFF)
    enc = rec.encounters[0]
    assert enc.status == EncounterStatus.IN_PROGRESS and enc.discharge_datetime is None
    assert enc.discharge_disposition == "" and enc.discharging_physician_id == ""
    assert rec.discharge_prescription is None
    assert not rec.deceased and rec.death_day is None
    assert rec.vital_signs and all(v.timestamp <= CUTOFF for v in rec.vital_signs)
    assert all(m.scheduled_datetime <= CUTOFF for m in rec.medication_administrations)
    assert all(a.date <= CUTOFF.date() for a in rec.adl_assessments)
    assert all(p.start_datetime <= CUTOFF for p in rec.procedures)


def test_closed_stay_keeps_its_discharge_and_death() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-15T11:00", died=True)
    view_records_at([rec], CUTOFF)
    enc = rec.encounters[0]
    assert enc.status == EncounterStatus.COMPLETED and enc.discharge_datetime == datetime(2025, 6, 15, 11, 0)
    assert rec.deceased and rec.discharge_prescription is not None


def test_result_after_cutoff_withheld_on_a_closed_stay() -> None:
    rec = inpatient_record(admit="2025-06-15T09:00", discharge="2025-06-17T10:00", lab_reported="2025-06-18T08:00")
    view_records_at([rec], CUTOFF)
    (lab,) = [o for o in rec.orders if o.order_id == "LAB-1"]
    assert lab.result is None and lab.status == OrderStatus.IN_PROGRESS


def test_result_by_cutoff_is_kept() -> None:
    rec = inpatient_record(admit="2025-06-15T09:00", discharge="2025-06-17T10:00", lab_reported="2025-06-17T12:00")
    view_records_at([rec], CUTOFF)
    (lab,) = [o for o in rec.orders if o.order_id == "LAB-1"]
    assert isinstance(lab.result, OrderResult)


def test_an_order_placed_after_the_cutoff_is_dropped() -> None:
    rec = inpatient_record(admit="2025-06-15T09:00", discharge="2025-06-20T10:00")
    rec.orders.append(Order(order_id="LAB-2", order_type=OrderType.LAB, ordered_datetime=CUTOFF + timedelta(hours=1)))
    view_records_at([rec], CUTOFF)
    assert [o.order_id for o in rec.orders] == ["LAB-1"]


def test_delivery_stay_open_at_cutoff() -> None:
    mother, baby = delivery_records(delivered="2025-06-16T03:00", discharge="2025-06-20T10:00")
    view_records_at([mother, baby], CUTOFF)
    assert {r.encounters[0].status for r in (mother, baby)} == {EncounterStatus.IN_PROGRESS}
    assert baby.patient.name.given_name == ""
    assert baby.patient.name.phonetic == "Sato"


def test_newborn_past_the_naming_window_keeps_the_given_name() -> None:
    _, baby = delivery_records(delivered="2025-05-20T03:00", discharge="2025-05-23T10:00")
    view_records_at([baby], CUTOFF)
    assert baby.patient.name.given_name == "Aiko"
    assert baby.patient.name.phonetic == "Sato Aiko"


def test_death_after_the_cutoff_is_hidden_from_the_patient() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-20T11:00", died=True)
    rec.patient.date_of_death = date(2025, 6, 20)
    rec.patient.death_datetime = datetime(2025, 6, 20, 11, 0)
    view_records_at([rec], CUTOFF)
    assert rec.patient.date_of_death is None and rec.patient.death_datetime is None


def test_view_is_a_noop_without_snapshot() -> None:
    cfg = SimulatorConfig(
        catchment_population=60,
        time_range=("2025-01-01", "2025-03-31"),
        random_seed=7,
        country="US",
        snapshot_date=None,
    )
    ds = finish_run(simulate_forward(cfg))
    stays = [r for r in ds.patients if r.encounters and r.encounters[0].encounter_type == EncounterType.INPATIENT]
    assert all(r.encounters[0].status != EncounterStatus.IN_PROGRESS for r in stays)
    assert all(r.encounters[0].discharge_datetime is not None for r in stays)


def test_forward_run_keeps_every_stay_whole() -> None:
    cfg = SimulatorConfig(
        catchment_population=200,
        time_range=("2025-01-01", "2025-02-15"),
        random_seed=7,
        country="US",
        snapshot_date="2025-02-15",
    )
    forward = simulate_forward(cfg)
    records: list[CIFPatientRecord] = forward.ctx.patient_records
    stays = [r for r in records if r.encounters and r.encounters[0].encounter_type == EncounterType.INPATIENT]
    assert stays
    assert all(r.encounters[0].discharge_datetime is not None for r in stays)
    assert all(r.encounters[0].status == EncounterStatus.COMPLETED for r in stays)
