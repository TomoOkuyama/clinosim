"""No hospital-acquired infection culture and no imaging report is reported after the patient died (Issue #4448).

Two enrichers that run after the stay make reported results: the culture of a
hospital-acquired infection (reported two days after its onset) and the report
of an imaging study (issued after its read time). The rule of laboratory
results (Issue #3280) and of the stay's cultures applies to both: a report
timed after the death is not in the record and the order it answers is
cancelled. A report at or before the death is kept.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim import fired_counters
from clinosim.modules.hai.enricher import enrich_hai
from clinosim.modules.imaging.engine import imaging_enricher
from clinosim.types.config import ForcedScenario
from clinosim.types.device import DeviceRecord
from clinosim.types.encounter import Encounter, EncounterType, Order, OrderStatus, OrderType
from clinosim.types.output import CIFPatientRecord

pytestmark = pytest.mark.unit

ENC = "enc-4448"
ADMITTED = datetime(2026, 1, 1, 14, 20)
DEATH = datetime(2026, 1, 7, 0, 20)


def deceased_record() -> CIFPatientRecord:
    rec = CIFPatientRecord()
    rec.patient.patient_id = "pt-4448"
    rec.patient.death_datetime = DEATH
    rec.deceased = True
    rec.encounters = [
        Encounter(
            encounter_id=ENC,
            encounter_type=EncounterType.INPATIENT,
            admission_datetime=ADMITTED,
            discharge_datetime=DEATH,
        )
    ]
    rec.extensions["device"] = [
        DeviceRecord(
            device_id=f"dev-{ENC}-cvc-0",
            encounter_id=ENC,
            device_type="cvc",
            snomed_code="52124006",
            placement_date="2026-01-02",
            removal_date="2026-01-07",
            placement_indication="severity_moderate_plus",
        )
    ]
    return rec


def run_hai(rec: CIFPatientRecord, onset_offset_days: int) -> None:
    forced = ForcedScenario(
        disease_id="sepsis",
        force_hai_event={"hai_type": "clabsi", "onset_offset_days": onset_offset_days, "organism_snomed": "3092008"},
    )
    enrich_hai(SimpleNamespace(config=SimpleNamespace(forced_scenarios=[forced]), master_seed=42, records=[rec]))


def hai_culture_orders(rec: CIFPatientRecord) -> list[Order]:
    return [o for o in rec.orders if o.order_id.endswith(tuple(ev.hai_id for ev in rec.extensions["hai"]))]


def test_an_hai_culture_due_after_the_death_is_not_reported_and_its_order_is_cancelled() -> None:
    """Onset on the last line day (2026-01-06 00:00): the culture would be reported on 2026-01-08."""
    rec = deceased_record()
    fired_counters.reset()

    run_hai(rec, onset_offset_days=4)

    [event] = rec.extensions["hai"]
    assert event.onset_date == "2026-01-06"
    assert [m for m in rec.microbiology if m.hai_event_id] == []
    [order] = hai_culture_orders(rec)
    assert order.status == OrderStatus.CANCELLED
    assert order.ordered_datetime == datetime(2026, 1, 6)
    assert fired_counters.snapshot().get("hai.culture.after_death.dropped") == 1


def test_an_hai_culture_reported_before_the_death_is_kept() -> None:
    rec = deceased_record()

    run_hai(rec, onset_offset_days=2)

    [culture] = [m for m in rec.microbiology if m.hai_event_id]
    assert culture.reported_datetime == datetime(2026, 1, 6)
    [order] = hai_culture_orders(rec)
    assert order.status == OrderStatus.PLACED


def test_the_hai_culture_of_a_survivor_is_not_cut() -> None:
    rec = deceased_record()
    rec.deceased = False
    rec.patient.death_datetime = None

    run_hai(rec, onset_offset_days=4)

    [culture] = [m for m in rec.microbiology if m.hai_event_id]
    assert culture.reported_datetime == datetime(2026, 1, 8)


def ct_order(order_id: str, at: datetime) -> Order:
    return Order(
        order_id=order_id,
        encounter_id=ENC,
        patient_id="pt-4448",
        order_type=OrderType.IMAGING,
        display_name="CT chest",
        urgency="stat",
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        imaging_modality="CT",
        imaging_body_site_code="51185008",
        imaging_views=["axial"],
        imaging_spec_meta={"abnormal_rate_by_severity": {"severe": 0.5}, "contrast": False},
    )


def run_imaging(rec: CIFPatientRecord) -> None:
    imaging_enricher(SimpleNamespace(master_seed=42, records=[rec], config=SimpleNamespace()))


def test_an_imaging_report_due_after_the_death_is_not_issued_and_its_order_is_cancelled() -> None:
    """A CT ordered at the death time (an archetype work-up of the death day) is read 30-90 minutes later."""
    rec = deceased_record()
    rec.orders = [ct_order("ORD-early", DEATH - timedelta(hours=5)), ct_order("ORD-at-death", DEATH)]
    fired_counters.reset()

    run_imaging(rec)

    studies = rec.extensions["imaging"]
    assert [s.order_id for s in studies] == ["ORD-early"]
    assert studies[0].report.issued_datetime <= DEATH
    status = {o.order_id: o.status for o in rec.orders}
    assert status == {"ORD-early": OrderStatus.PLACED, "ORD-at-death": OrderStatus.CANCELLED}
    assert fired_counters.snapshot().get("imaging.report.after_death.dropped") == 1


def test_the_imaging_report_of_a_survivor_is_not_cut() -> None:
    rec = deceased_record()
    rec.deceased = False
    rec.patient.death_datetime = None
    rec.orders = [ct_order("ORD-at-death", DEATH)]

    run_imaging(rec)

    [study] = rec.extensions["imaging"]
    assert study.report.issued_datetime > DEATH
    assert rec.orders[0].status == OrderStatus.PLACED


def test_drop_reports_after_death_keeps_a_report_at_the_death_and_one_without_a_time() -> None:
    from clinosim.modules.clinical_course.terminal_course import drop_reports_after_death

    orders = [
        Order(order_id=oid, encounter_id=ENC, order_type=OrderType.LAB, ordered_datetime=DEATH - timedelta(days=1))
        for oid in ("at", "none", "after")
    ]
    reports = [("at", DEATH), ("none", None), ("after", DEATH + timedelta(minutes=1))]
    fired_counters.reset()

    drop_reports_after_death(
        orders,
        reports,
        DEATH,
        reported_at=lambda r: r[1],
        order_id=lambda r: r[0],
        counter="test.after_death.dropped",
    )

    assert [r[0] for r in reports] == ["at", "none"]
    assert {o.order_id: o.status for o in orders} == {
        "at": OrderStatus.PLACED,
        "none": OrderStatus.PLACED,
        "after": OrderStatus.CANCELLED,
    }
    assert fired_counters.snapshot() == {"test.after_death.dropped": 1}
