"""A stay still open at the snapshot holds nothing dated after it (Issue #4038, AD-32).

The simulated stay runs to its planned end; the snapshot cut drops what lies
after the snapshot day. Labs, vitals, orders and administrations were already
cut; procedures, rehabilitation sessions, intake / output records and the
documents of the document enricher were not.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from clinosim import determinism
from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_demographics
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.healthcare_system.loader import load_healthcare_config
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.population.engine import LifeEvent
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator.encounter_setup import snapshot_end_of_day
from clinosim.simulator.enrichers import register_builtin_enrichers
from clinosim.simulator.inpatient import _simulate_patient
from clinosim.simulator.snapshot_view import cut_open_stay_at_snapshot, view_records_at
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterStatus, IntakeOutputRecord
from clinosim.types.output import CIFPatientRecord
from clinosim.types.population import PersonRecord
from clinosim.types.procedure import ProcedureRecord, RehabSession

pytestmark = pytest.mark.unit

SNAPSHOT = datetime(2026, 6, 30, 23, 59, 59)


def procedure(pid: str, start: datetime, minutes: int = 210) -> ProcedureRecord:
    return ProcedureRecord(
        procedure_id=pid,
        procedure_type="dialysis_acute",
        start_datetime=start,
        end_datetime=start + timedelta(minutes=minutes),
        duration_minutes=minutes,
    )


def test_a_procedure_that_starts_after_the_snapshot_is_dropped() -> None:
    before = procedure("P1", datetime(2026, 6, 29, 14, 0))
    on_day = procedure("P2", datetime(2026, 6, 30, 14, 0))
    after = procedure("P3", datetime(2026, 7, 1, 0, 0))
    procedures, _, _ = cut_open_stay_at_snapshot(SNAPSHOT, [before, on_day, after], [], [])
    assert [p.procedure_id for p in procedures] == ["P1", "P2"]


def test_a_procedure_still_running_at_the_snapshot_ends_at_it() -> None:
    running = procedure("P1", datetime(2026, 6, 30, 22, 30), minutes=210)
    (kept,), _, _ = cut_open_stay_at_snapshot(SNAPSHOT, [running], [], [])
    assert kept.end_datetime == SNAPSHOT
    assert kept.duration_minutes == int((SNAPSHOT - kept.start_datetime).total_seconds() // 60)


def test_a_rehab_session_after_the_snapshot_is_dropped() -> None:
    early = RehabSession(session_id="R1", session_datetime=datetime(2026, 6, 30, 10, 0), duration_minutes=40)
    late = RehabSession(session_id="R2", session_datetime=datetime(2026, 7, 1, 10, 0), duration_minutes=40)
    _, sessions, _ = cut_open_stay_at_snapshot(SNAPSHOT, [], [early, late], [])
    assert [s.session_id for s in sessions] == ["R1"]


def test_an_intake_output_record_after_the_snapshot_day_is_dropped() -> None:
    days = [IntakeOutputRecord(date=date(2026, 6, 29) + timedelta(days=i)) for i in range(4)]
    _, _, records = cut_open_stay_at_snapshot(SNAPSHOT, [], [], days)
    assert [r.date for r in records] == [date(2026, 6, 29), date(2026, 6, 30)]


# --- end to end: the whole simulated stay -----------------------------------------------------

DISEASE = "bacterial_pneumonia"
EVENT_DATE = datetime(2026, 5, 24)


def simulate_stay(snapshot: date | None) -> CIFPatientRecord:
    config = SimulatorConfig(random_seed=7, country="US", snapshot_date=snapshot.isoformat() if snapshot else None)
    rng = determinism.default_rng(7)
    healthcare = load_healthcare_config("US")
    roster = generate_roster(config.hospital_scale, "US", rng)
    demo = load_demographics("US")
    register_builtin_enrichers()
    person = PersonRecord(
        person_id="POP-T4038",
        household_id="HH-T4038",
        age=78,
        sex="M",
        date_of_birth=date(1948, 1, 1),
        family_name=t("module_text.test_family", lang_for("US")),
        given_name=t("module_text.test_given", lang_for("US"), n=1),
    )
    patient = activate_patient(person, rng, demo)
    event = LifeEvent(
        person_id=patient.patient_id,
        event_type="forced",
        event_date=EVENT_DATE,
        severity=0.5,
        disease_id=DISEASE,
        requires_hospital=True,
        condition_type="known_disease",
    )
    record = _simulate_patient(
        patient,
        event,
        DISEASE,
        load_disease_protocol(DISEASE),
        healthcare,
        roster,
        config,
        determinism.default_rng(11),
    )
    if snapshot is not None:
        view_records_at([record], snapshot_end_of_day(snapshot.isoformat()))  # the stay is whole; the view cuts it
    return record


def dated_items(record: CIFPatientRecord) -> list[tuple[str, date]]:
    items = [("document", datetime.fromisoformat(d.authored_datetime).date()) for d in record.documents]
    items += [("clinical_impression", c.date.date()) for c in record.extensions.get("clinical_impressions", [])]
    items += [("io", r.date) for r in record.intake_output_records]
    items += [("procedure.start", p.start_datetime.date()) for p in record.procedures]
    items += [("procedure.end", p.end_datetime.date()) for p in record.procedures]
    items += [("rehab", s.session_datetime.date()) for s in record.rehab_sessions]
    return items


def test_an_open_stay_holds_nothing_after_the_snapshot_day() -> None:
    complete = simulate_stay(None)
    stay_end = complete.encounters[0].discharge_datetime.date()
    snapshot = EVENT_DATE.date() + timedelta(days=2)
    assert stay_end > snapshot + timedelta(days=1), "the scenario must outlast the snapshot"
    # Teeth: the stay generates items after the snapshot day when it is not cut.
    assert any(day > snapshot for _, day in dated_items(complete))

    record = simulate_stay(snapshot)
    assert record.encounters[0].status == EncounterStatus.IN_PROGRESS
    late = [(kind, day) for kind, day in dated_items(record) if day > snapshot]
    assert late == []
    assert any(kind == "document" for kind, _ in dated_items(record))
