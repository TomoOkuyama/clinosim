"""Issue #4620: a FOLFOX cycle has a second day. The US oxaliplatin label (2.1)
gives, on Day 2, "leucovorin 200 mg/m 2 as an intravenous infusion over 120
minutes, followed by fluorouracil 400 mg/m 2 as intravenous bolus over 2-4
minutes, followed by fluorouracil 600 mg/m 2 as a 22-hour continuous infusion",
and the Japanese ELPLAT insert states the same (第2日目). The cycle therefore has
a chemotherapy visit the day after Day 1, with its own administrations."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.locale.loader import chemo_orders_of_day, chemo_regimen_days, load_chemo_regimens
from clinosim.modules.document.narrative._visit_reason import _visit_regimen
from clinosim.modules.population.engine import _chemo_cycle_events
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.patient import PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _folfox() -> dict:
    return load_chemo_regimens()["regimens"]["FOLFOX"]


def test_only_folfox_has_a_second_day_and_gemnabp_later_days_and_folfox_day_two_is_the_label_day_two() -> None:
    regimens = load_chemo_regimens()["regimens"]
    assert {n: chemo_regimen_days(r) for n, r in regimens.items() if chemo_regimen_days(r) != [1]} == {
        "FOLFOX": [1, 2],
        "GemNabP": [1, 8, 15],
    }
    day2 = chemo_orders_of_day(_folfox(), 2)
    assert [(e["drug_id"], e["dose"], e.get("infusion_hours"), e.get("starts")) for e in day2] == [
        ("leucovorin", "200mg/m2", None, None),
        ("fluorouracil", "400mg/m2 bolus", None, "after_previous"),
        ("fluorouracil", "600mg/m2 over 22h", 22, "after_previous"),
    ]  # no oxaliplatin: the label's Day 2 gives leucovorin and fluorouracil only


def _person(pid: str, code: str) -> PersonRecord:
    return PersonRecord(
        person_id=pid,
        household_id="HH-000001",
        age=60,
        sex="F",
        date_of_birth=date(1966, 1, 1),
        chronic_conditions=[code],
    )


def _folfox_events(year: int = 2024):
    for i in range(300):
        events = _chemo_cycle_events(_person(f"POP-C18-{i:04d}", "C18"), year)
        if events and events[0].protocol_source == "chemo_regimens:FOLFOX":
            return events
    pytest.fail("no FOLFOX assignment in 300 patients")


def test_every_cycle_has_a_day_two_visit_the_day_after_day_one() -> None:
    events = _folfox_events()
    day1 = {e.chemo_cycle: e for e in events if e.chemo_day == 1}
    day2 = {e.chemo_cycle: e for e in events if e.chemo_day == 2}
    assert day1 and set(day2) <= set(day1)
    for cycle, ev in day2.items():
        assert ev.event_date == day1[cycle].event_date + timedelta(days=1)
        assert ev.event_type == "chemo_visit" and ev.protocol_source == "chemo_regimens:FOLFOX"
    # A day that falls in the next year belongs to that year, so at most the last cycle lacks it.
    assert len(day1) - len(day2) <= 1
    assert [e.event_date for e in day1.values()] == sorted(e.event_date for e in day1.values())
    assert all(
        b.event_date - a.event_date == timedelta(days=14) for a, b in zip(list(day1.values()), list(day1.values())[1:])
    )


def test_a_one_day_regimen_has_only_day_one_visits() -> None:
    for i in range(300):
        events = _chemo_cycle_events(_person(f"POP-C61-{i:04d}", "C61"), 2024)
        if events:
            assert {e.chemo_day for e in events} == {1}
            return
    pytest.fail("no LHRH assignment in 300 patients")


def test_the_day_two_spec_has_its_drugs_and_no_pretreatment_blood_count() -> None:
    day1 = chemo_visit_spec("chemo_regimens:FOLFOX", 3, 1)
    day2 = chemo_visit_spec("chemo_regimens:FOLFOX", 3, 2)
    assert [e["drug_id"] for e in day1["chemo_regimen"]["cycle_orders"]] == [
        "oxaliplatin",
        "leucovorin",
        "fluorouracil",
        "fluorouracil",
    ]
    assert [e["drug_id"] for e in day2["chemo_regimen"]["cycle_orders"]] == [
        "leucovorin",
        "fluorouracil",
        "fluorouracil",
    ]
    assert day1["labs"] == ["CBC"] and "pretreatment" in day1
    assert day2["labs"] == [] and "pretreatment" not in day2
    assert (day1["chemo_cycle"], day1["chemo_day"], day2["chemo_cycle"], day2["chemo_day"]) == (3, 1, 3, 2)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_day_two_visit_records_its_own_administrations(country: str) -> None:
    patient = PatientProfile(patient_id="POP-000001", sex="M", age=64, height_cm=170.0, weight_kg=70.0)
    rec = _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=datetime(2026, 2, 11, 10, 0),
        roster=StaffRoster(),
        rng=determinism.default_rng(42),
        chronic_code="C18",
        followup_spec=chemo_visit_spec("chemo_regimens:FOLFOX", 1, 2),
        country=country,
    )
    assert [o.display_name for o in rec.orders if "-CHEMO-M" in o.order_id] == [
        "Leucovorin",
        "Fluorouracil",
        "Fluorouracil",
    ]
    mars = rec.medication_administrations
    assert [m.drug_name for m in mars] == ["Leucovorin", "Fluorouracil", "Fluorouracil"]
    leucovorin, bolus, pump = mars
    # Leucovorin over 120 minutes, then the bolus, then the pump: the label's order.
    assert leucovorin.actual_datetime + timedelta(minutes=120) <= bolus.actual_datetime < pump.actual_datetime
    assert not [r for r in rec.lab_results if "CBC" in str(getattr(r, "test_name", ""))]
    [proc] = [p for p in rec.procedures if "CHEMO" in p.procedure_id]
    assert proc.end_datetime >= pump.actual_datetime


def test_the_narrative_finds_the_regimen_of_a_day_two_visit() -> None:
    def ctx(*drugs: str):
        return SimpleNamespace(
            medications=[{"drug_name": d, "drug_id": d.lower(), "status": "given"} for d in drugs],
            orders=[],
            target_lang="en",
        )

    assert _visit_regimen(ctx("Leucovorin", "Fluorouracil")) is not None
    assert _visit_regimen(ctx("Leucovorin", "Fluorouracil", "Fluorouracil"))["cycle_interval_days"] == 14  # type: ignore[index]
    assert _visit_regimen(ctx("Leucovorin")) is None
