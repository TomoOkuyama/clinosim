"""The output view at the end date: every cut of the simulation's whole stays lives in ``snapshot_view``."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from clinosim.simulator.engine import finish_run, simulate_forward
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.allergy import Allergy
from clinosim.types.antibiotic import AntibioticRegimen
from clinosim.types.config import SimulatorConfig
from clinosim.types.device import DeviceRecord
from clinosim.types.drug_safety import SafetySkipEntry
from clinosim.types.encounter import (
    EncounterStatus,
    EncounterType,
    MedicationAdministration,
    Order,
    OrderResult,
    OrderStatus,
    OrderType,
)
from clinosim.types.imaging import ImagingStudyRecord, RadiologyReport
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import HeldMedication, TemporalStatePeriod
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
    assert rec.vital_signs and all(v.recorded_datetime <= CUTOFF for v in rec.vital_signs)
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


def _regimen(regimen_id: str, start: datetime, **kw: object) -> AntibioticRegimen:
    return AntibioticRegimen(regimen_id=regimen_id, start_datetime=start, **kw)  # type: ignore[arg-type]


def test_antibiotic_regimen_starting_after_the_cutoff_is_dropped_and_the_present_one_kept() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    rec.extensions["antibiotic"] = [
        _regimen("present", datetime(2025, 6, 12, 8)),
        _regimen("future", datetime(2025, 6, 20, 8)),
    ]
    view_records_at([rec], CUTOFF)
    assert [r.regimen_id for r in rec.extensions["antibiotic"]] == ["present"]


def test_antibiotic_discontinuation_after_the_cutoff_is_cleared() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    later = _regimen("later", datetime(2025, 6, 12, 8), discontinuation_datetime=datetime(2025, 6, 19, 8))
    earlier = _regimen("earlier", datetime(2025, 6, 12, 8), discontinuation_datetime=datetime(2025, 6, 14, 8))
    rec.extensions["antibiotic"] = [later, earlier]
    view_records_at([rec], CUTOFF)
    assert later.discontinuation_datetime is None
    assert earlier.discontinuation_datetime == datetime(2025, 6, 14, 8)


def test_antibiotic_doses_of_a_regimen_are_truncated_at_the_cutoff() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    rec.extensions["antibiotic"] = [_regimen("r", datetime(2025, 6, 15, 8))]
    rec.medication_administrations = [
        MedicationAdministration(order_id="ABX", scheduled_datetime=t, actual_datetime=t)
        for t in (datetime(2025, 6, 16, 8), datetime(2025, 6, 17, 8), datetime(2025, 6, 18, 8))
    ]
    view_records_at([rec], CUTOFF)
    assert [m.scheduled_datetime.day for m in rec.medication_administrations] == [16, 17]


def test_device_placed_after_the_cutoff_is_dropped_and_a_later_removal_is_cleared() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    kept = DeviceRecord("D1", "ENC-1", "cvc", "1", "2025-06-12", "2025-06-22", "icu", removal_indication="dwell")
    future = DeviceRecord("D2", "ENC-1", "foley", "2", "2025-06-20", None, "icu")
    rec.extensions["device"] = [kept, future]
    view_records_at([rec], CUTOFF)
    assert rec.extensions["device"] == [kept] and kept.removal_date is None
    assert kept.removal_indication == ""


def test_imaging_report_issued_after_the_cutoff_is_removed_and_a_later_study_dropped() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    reported = ImagingStudyRecord(
        study_id="S1",
        started_datetime=datetime(2025, 6, 17, 22, 0),
        report=RadiologyReport(issued_datetime=datetime(2025, 6, 18, 1, 0)),
    )
    later = ImagingStudyRecord(study_id="S2", started_datetime=datetime(2025, 6, 18, 9, 0))
    rec.extensions["imaging"] = [reported, later]
    view_records_at([rec], CUTOFF)
    assert rec.extensions["imaging"] == [reported] and reported.report is None


def test_held_medication_ended_after_the_cutoff_is_open_and_one_held_after_it_is_dropped() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    open_again = HeldMedication(hold_date=date(2025, 6, 12), hold_end_date=date(2025, 6, 21), outcome="resumed")
    future = HeldMedication(hold_date=date(2025, 6, 25))
    rec.patient.held_medications = [open_again, future]
    view_records_at([rec], CUTOFF)
    assert rec.patient.held_medications == [open_again]
    assert open_again.hold_end_date is None and open_again.outcome == ""


def _skip(stamp: str) -> SafetySkipEntry:
    return SafetySkipEntry("ENC-1", "d", "d", "c", "c", "avoid", None, None, None, stamp)  # type: ignore[arg-type]


def test_safety_skip_logged_after_the_cutoff_is_dropped() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    rec.patient.safety_skip_log = [_skip("2025-06-12T10:00:00"), _skip("2025-06-19T10:00:00")]
    view_records_at([rec], CUTOFF)
    assert [e.timestamp for e in rec.patient.safety_skip_log] == ["2025-06-12T10:00:00"]


def test_order_ending_after_the_cutoff_is_still_running() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    ends_later = Order(order_id="M1", ordered_datetime=datetime(2025, 6, 12), end_datetime=datetime(2025, 6, 25))
    ended = Order(order_id="M2", ordered_datetime=datetime(2025, 6, 12), end_datetime=datetime(2025, 6, 14))
    rec.orders += [ends_later, ended]
    view_records_at([rec], CUTOFF)
    assert ends_later.end_datetime is None and ended.end_datetime == datetime(2025, 6, 14)


def test_order_stopped_after_the_cutoff_is_running_with_no_stop_reason() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    later = Order(
        order_id="M1",
        ordered_datetime=datetime(2025, 6, 12),
        end_datetime=datetime(2025, 6, 25),
        status=OrderStatus.STOPPED,
        stop_reason="superseded",
    )
    earlier = Order(
        order_id="M2",
        ordered_datetime=datetime(2025, 6, 12),
        end_datetime=datetime(2025, 6, 14),
        status=OrderStatus.STOPPED,
        stop_reason="superseded",
    )
    cancelled = Order(
        order_id="M3",
        ordered_datetime=datetime(2025, 6, 12),
        end_datetime=datetime(2025, 6, 25),
        status=OrderStatus.CANCELLED,
        stop_reason="no longer needed",
    )
    rec.orders += [later, earlier, cancelled]
    view_records_at([rec], CUTOFF)
    assert (cancelled.status, cancelled.end_datetime, cancelled.stop_reason) == (OrderStatus.PLACED, None, "")
    assert (later.status, later.end_datetime, later.stop_reason) == (OrderStatus.PLACED, None, "")
    assert (earlier.status, earlier.end_datetime, earlier.stop_reason) == (
        OrderStatus.STOPPED,
        datetime(2025, 6, 14),
        "superseded",
    )


def test_ed_visit_crossing_midnight_of_the_end_day_is_shown_open() -> None:
    rec = inpatient_record(admit="2025-06-17T23:10", discharge="2025-06-18T00:30")
    rec.encounters[0].encounter_type = EncounterType.EMERGENCY
    view_records_at([rec], CUTOFF)
    enc = rec.encounters[0]
    assert enc.status == EncounterStatus.IN_PROGRESS and enc.discharge_datetime is None
    assert rec.discharge_prescription is None


def _newborn_ext(birth: datetime) -> dict:
    return {
        "apgar": [{"minute": 1, "timestamp": birth}],
        "bilirubin": [
            {"day": 1, "timestamp": birth + timedelta(hours=24), "value_mg_dl": 5.0},
            {"day": 2, "timestamp": birth + timedelta(hours=48), "value_mg_dl": 7.0},
        ],
        "cchd_pulse_ox": [{"site": "foot", "timestamp": birth + timedelta(hours=24), "value_pct": 98}],
    }


def test_newborn_born_on_the_end_day_loses_the_later_bilirubin_and_cchd_readings() -> None:
    _, baby = delivery_records(delivered="2025-06-17T03:00", discharge="2025-06-21T10:00")
    baby.extensions["newborn"] = _newborn_ext(datetime(2025, 6, 17, 3, 0))
    view_records_at([baby], CUTOFF)
    nb = baby.extensions["newborn"]
    assert len(nb["apgar"]) == 1 and nb["bilirubin"] == [] and nb["cchd_pulse_ox"] == []


def test_newborn_born_earlier_keeps_the_readings_up_to_the_end_day() -> None:
    _, baby = delivery_records(delivered="2025-06-15T03:00", discharge="2025-06-21T10:00")
    baby.extensions["newborn"] = _newborn_ext(datetime(2025, 6, 15, 3, 0))
    view_records_at([baby], CUTOFF)
    nb = baby.extensions["newborn"]
    assert [e["day"] for e in nb["bilirubin"]] == [1, 2] and len(nb["cchd_pulse_ox"]) == 1


def test_an_allergy_with_an_onset_after_the_end_day_is_dropped() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    known = Allergy(allergy_id="A1", onset_date=date(2025, 3, 1))
    undated = Allergy(allergy_id="A2")
    future = Allergy(allergy_id="A3", onset_date=date(2025, 6, 18))
    rec.patient.allergies = [known, undated, future]
    view_records_at([rec], CUTOFF)
    assert rec.patient.allergies == [known, undated]


def test_a_state_period_starting_after_the_end_day_is_dropped_and_a_running_one_keeps_its_plan() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-25T10:00")
    running = TemporalStatePeriod(
        "pregnancy", date(2025, 2, 1), date(2025, 10, 20), metadata={"edd": "2025-10-20", "delivery_date": "2025-10-20"}
    )
    future = TemporalStatePeriod("pregnancy", date(2025, 6, 20), None, period_seq=1)
    rec.patient.state_periods = [running, future]
    view_records_at([rec], CUTOFF)
    assert rec.patient.state_periods == [running]
    assert running.end_date == date(2025, 10, 20) and running.metadata["edd"] == "2025-10-20"


def test_a_run_without_snapshot_date_hides_no_death() -> None:
    cfg = SimulatorConfig(
        catchment_population=120,
        time_range=("2025-01-01", "2025-06-30"),
        random_seed=11,
        country="US",
        snapshot_date=None,
    )
    forward = simulate_forward(cfg)
    persons = forward.ctx.population.persons
    deaths = {pid: p.date_of_death for pid, p in persons.items() if p.date_of_death is not None}
    ds = finish_run(forward)
    seen = 0
    for rec in ds.patients:
        died = deaths.get(rec.patient.patient_id)
        if died is not None:
            seen += 1
            assert rec.patient.date_of_death == died
    assert seen, "no record of a person who died; widen the run"
