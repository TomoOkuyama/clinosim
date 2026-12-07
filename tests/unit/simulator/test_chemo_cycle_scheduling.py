"""Issue #957 Tier-3-A — chemotherapy cycle scheduling.

Guards the population healthcare-calendar generator's ``chemo_visit``
event emission for chronic-cancer carriers whose per-patient deterministic
sub-RNG assigns them an active chemo regimen from
``chemo_regimens.yaml``. Slice-1 scope: Encounter + Procedure emit at
the correct cycle cadence (no per-cycle drug MedicationAdministration
yet — that's a follow-up slice).

Determinism contract (RNG-shape neutrality):
    ``_chemo_cycle_events`` MUST consume zero calls on the calendar's
    shared per-person ``prng``; every random draw uses
    ``chemotherapy_regimen_seed(person_id, cancer_code)``. Adding this
    scheduler MUST NOT shift any pre-existing calendar event stream.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from clinosim.modules.population.engine import (
    PopulationRegistry,
    _chemo_cycle_events,
    generate_healthcare_calendar,
)
from clinosim.types.population import LifeEvent, PersonRecord

pytestmark = pytest.mark.unit


def _make_person(pid: str, sex: str, age: int, chronic_codes: list[str]) -> PersonRecord:
    """Minimal PersonRecord: only the fields _chemo_cycle_events reads
    (person_id, chronic_conditions). All physiology / lifestyle fields
    default; is_alive defaults to True."""
    return PersonRecord(
        person_id=pid,
        household_id="HH-000001",
        age=age,
        sex=sex,
        date_of_birth=date(2026 - age, 1, 1),
        chronic_conditions=list(chronic_codes),
    )


# ---------------------------------------------------------------------------
# _chemo_cycle_events — regimen selection + cycle date math
# ---------------------------------------------------------------------------


def test_no_cancer_conditions_emits_no_chemo_events() -> None:
    """A patient without any cancer chronic code produces zero chemo_visit
    events (baseline: non-cancer patients are untouched)."""
    person = _make_person("POP-000001", "F", 65, ["I10", "E11.9"])  # HTN + DM only
    assert _chemo_cycle_events(person, year=2024) == []


def test_cancer_code_without_by_cancer_entry_emits_nothing() -> None:
    """A cancer code that has NO entry in ``by_cancer`` (e.g. C22 liver
    — first-line Atezolizumab + Bevacizumab requires drugs not yet in
    the chemo catalog) produces zero chemo events. C15/C16 landed
    in #1280 Sub-B; C25/C67/C71 landed in #1280 Sub-D — sole
    remaining un-wired mainstream C-code is C22."""
    for code in ("C22",):
        person = _make_person(f"POP-{code}", "F", 60, [code])
        events = _chemo_cycle_events(person, year=2024)
        assert events == [], f"code {code} should not emit chemo events, got {events}"


def test_c15_c16_folfox_emits_at_14_day_cadence_1280() -> None:
    """Issue #1280 Sub-B: C15 esophageal and C16 gastric both now
    dispatch to the FOLFOX regimen at ~20 % chronic-carrier
    probability. Sweep patient ids to find one who lands on FOLFOX
    (probability=0.20, so ~40 hits per 200 sweep — comfortable
    margin), then assert the emitted events carry the correct
    disease_id + FOLFOX 14-day cadence."""
    for code in ("C15", "C16"):
        found = False
        for i in range(200):
            pid = f"POP-{code}-{i:04d}"
            person = _make_person(pid, "F", 60, [code])
            events = _chemo_cycle_events(person, year=2024)
            if not events:
                continue
            assert all(e.event_type == "chemo_visit" for e in events), events
            assert all(e.disease_id == code for e in events), (code, events)
            assert all(e.protocol_source == "chemo_regimens:FOLFOX" for e in events), events
            dates = sorted(e.timestamp for e in events if e.chemo_day == 1)  # Day 2: Issue #4620
            gaps = [(dates[j + 1] - dates[j]).days for j in range(len(dates) - 1)]
            assert all(g == 14 for g in gaps), f"non-14-day FOLFOX gaps for {code} {pid}: {gaps}"
            found = True
            break
        assert found, f"no FOLFOX assignment across 200 sweeps for {code} — probability drift?"


@pytest.mark.parametrize(
    "code, expected_regimen, expected_interval, max_events",
    [
        ("C25", "GemNabP", 28, 6),  # Von Hoff pancreatic — 6 cycles / 6 months
        ("C67", "BCG_intravesical", 7, 6),  # SWOG 8507 induction — weekly x 6
        ("C71", "Temozolomide_stupp", 28, 6),  # Stupp adjuvant — 6 cycles / 6 months
    ],
)
def test_c25_c67_c71_regimens_emit_at_correct_cadence_1280(
    code, expected_regimen, expected_interval, max_events
) -> None:
    """Issue #1280 sub-D: C25 (pancreatic), C67 (bladder), C71 (glioma)
    now dispatch to real first-line regimens using the drug catalog
    added by #1303. Sweep 200 patient ids to find one whose sub-RNG
    lands on the regimen (probabilities 0.20 / 0.20 / 0.35 → 40-70
    hits per sweep — comfortable margin)."""
    for i in range(200):
        pid = f"POP-{code}-{i:04d}"
        person = _make_person(pid, "F", 60, [code])
        events = _chemo_cycle_events(person, year=2024)
        if not events:
            continue
        if events[0].protocol_source != f"chemo_regimens:{expected_regimen}":
            continue
        assert all(e.event_type == "chemo_visit" for e in events), events
        assert all(e.disease_id == code for e in events), (code, events)
        # The cycle interval is that of the Day-1 visits (GemNabP also has Days 8 and 15, Issue #4640).
        events = [e for e in events if e.chemo_day == 1]
        dates = sorted(e.timestamp for e in events)
        gaps = [(dates[j + 1] - dates[j]).days for j in range(len(dates) - 1)]
        assert all(g == expected_interval for g in gaps), (
            f"non-{expected_interval}-day {expected_regimen} gaps for {code} {pid}: {gaps}"
        )
        # course_cycles caps annual events at max_events
        assert len(events) <= max_events, f"{code} {pid} exceeded cap: {len(events)} > {max_events}"
        return
    pytest.fail(f"no {expected_regimen} assignment across 200 sweeps for {code} — probability drift?")


def test_cancer_code_with_regimen_emits_events_at_cycle_cadence() -> None:
    """A patient whose sub-RNG assigns an active regimen must produce
    chemo_visit events spaced at the regimen's ``cycle_interval_days``."""
    # POP-000042 with C61 (LHRH_q28d, probability=0.35) — with enough patients
    # the assignment WILL fire for at least one. We sweep patient ids to find
    # one whose sub-RNG picks the regimen.
    for i in range(200):
        pid = f"POP-{i:06d}"
        person = _make_person(pid, "M", 72, ["C61"])
        events = _chemo_cycle_events(person, year=2024)
        if events:
            # All events must be chemo_visit tagged for this cancer + regimen
            assert all(e.event_type == "chemo_visit" for e in events), events
            assert all(e.disease_id == "C61" for e in events), events
            assert all(e.protocol_source == "chemo_regimens:LHRH_q28d" for e in events), events
            # Cycle spacing must be exactly 28 days
            dates = sorted(e.timestamp for e in events)
            gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
            assert all(g == 28 for g in gaps), f"non-28-day gaps for {pid}: {gaps}"
            # Course_cycles=24 caps below 365/28=13.04 — annual cap wins
            assert len(events) <= 13, f"{pid} exceeded annual cycle cap: {len(events)}"
            return
    pytest.fail("No C61 patient picked LHRH_q28d across 200 sub-RNG draws — check probability")


def test_folfox_c18_cycle_interval_is_14_days() -> None:
    """FOLFOX regimen for C18 must space cycles 14 days apart."""
    for i in range(200):
        pid = f"POP-{i:06d}"
        person = _make_person(pid, "F", 65, ["C18"])
        events = _chemo_cycle_events(person, year=2024)
        if events and events[0].protocol_source == "chemo_regimens:FOLFOX":
            dates = sorted(e.timestamp for e in events if e.chemo_day == 1)  # Day 2: Issue #4620
            gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
            assert all(g == 14 for g in gaps), f"non-14-day gaps: {gaps}"
            # course_cycles=12 caps the year
            assert len([e for e in events if e.chemo_day == 1]) <= 12
            return
    pytest.fail("No C18 patient picked FOLFOX across 200 draws")


def test_regimen_selection_is_deterministic_per_patient() -> None:
    """Same person_id + cancer_code always selects the same regimen
    (RNG-neutral: no dependency on when the scheduler runs)."""
    person = _make_person("POP-000042", "M", 72, ["C61"])
    events_a = _chemo_cycle_events(person, year=2024)
    events_b = _chemo_cycle_events(person, year=2024)
    assert len(events_a) == len(events_b)
    for a, b in zip(events_a, events_b):
        assert a.timestamp == b.timestamp
        assert a.protocol_source == b.protocol_source


def test_regimen_selection_stable_across_years() -> None:
    """Same patient in 2024 vs 2025 gets identical regimen assignment
    (year affects only the timestamps, not whether/which regimen fires)."""
    person = _make_person("POP-000042", "M", 72, ["C61"])
    events_2024 = _chemo_cycle_events(person, year=2024)
    events_2025 = _chemo_cycle_events(person, year=2025)
    # Either both fire (with same regimen) or both are empty.
    assert bool(events_2024) == bool(events_2025)
    if events_2024:
        assert events_2024[0].protocol_source == events_2025[0].protocol_source


# ---------------------------------------------------------------------------
# generate_healthcare_calendar — end-to-end RNG-neutrality contract
# ---------------------------------------------------------------------------


def _seed_registry(persons: list[PersonRecord]) -> PopulationRegistry:
    reg = PopulationRegistry()
    for p in persons:
        reg.persons[p.person_id] = p
    return reg


def test_chemo_scheduler_does_not_shift_non_chemo_calendar_stream() -> None:
    """RNG-neutrality regression: calendar events for non-cancer patients
    (and non-chemo events for cancer patients) must be byte-identical
    whether or not the ``_chemo_cycle_events`` block runs.

    Strategy: generate the calendar twice, once with an all-non-cancer
    population and once with a mixed population. The non-cancer patient
    slice's events must match position-by-position between the two runs.
    """
    non_cancer = [_make_person(f"POP-N{i:04d}", "F", 60, ["I10"]) for i in range(20)]
    cancer_slice = [_make_person(f"POP-C{i:04d}", "M", 72, ["C61"]) for i in range(20)]

    reg_a = _seed_registry(non_cancer)
    reg_b = _seed_registry(non_cancer + cancer_slice)

    events_a = generate_healthcare_calendar(reg_a, year=2024, country="JP", rng=np.random.default_rng(42))
    events_b = generate_healthcare_calendar(reg_b, year=2024, country="JP", rng=np.random.default_rng(42))

    def by_person(evs: list[LifeEvent], pid_prefix: str) -> list[tuple[str, date, str, str]]:
        return sorted(
            (e.person_id, e.timestamp, e.event_type, e.disease_id) for e in evs if e.person_id.startswith(pid_prefix)
        )

    non_cancer_a = by_person(events_a, "POP-N")
    non_cancer_b = by_person(events_b, "POP-N")
    assert non_cancer_a == non_cancer_b, (
        f"Adding cancer patients shifted non-cancer patients' calendar streams: "
        f"len_a={len(non_cancer_a)} len_b={len(non_cancer_b)}"
    )


def test_chemo_events_actually_emit_in_healthcare_calendar() -> None:
    """Positive baseline: a population of C61 chronic carriers must
    produce SOME chemo_visit events via ``generate_healthcare_calendar``
    (the top-level entry point) — proves the scheduler is wired in."""
    cohort = [_make_person(f"POP-{i:06d}", "M", 72, ["C61"]) for i in range(50)]
    reg = _seed_registry(cohort)
    events = generate_healthcare_calendar(reg, year=2024, country="JP", rng=np.random.default_rng(42))
    chemo = [e for e in events if e.event_type == "chemo_visit"]
    assert chemo, "healthcare calendar produced zero chemo_visit events for a C61-heavy cohort"
    # Every chemo event must reference a valid regimen and a chemo_infusion condition_type
    for e in chemo:
        assert e.condition_type == "chemo_infusion", e
        assert e.protocol_source.startswith("chemo_regimens:"), e
        assert e.encounter_type == "outpatient", e


# ---------------------------------------------------------------------------
# Per-cycle drug MedicationRequest + MedicationAdministration emit
# ---------------------------------------------------------------------------


def test_chemo_visit_emits_per_cycle_medication_order_and_admin() -> None:
    """Regression: every ``chemo_visit`` outpatient encounter must emit
    (a) one ``Order`` (order_type=MEDICATION) per drug on the regimen's
    ``cycle_orders`` list, and (b) one ``MedicationAdministration``
    record per drug, with matching ``order_id``.

    Slice-1 upgrade (session 94): moved from Encounter+Procedure only
    to full per-cycle MedicationRequest + MedicationAdministration
    emission so downstream consumers computing "drug-days of chemo"
    or "cycles of X received" get real numbers instead of derived
    approximations.
    """
    from datetime import datetime

    from clinosim.modules.staff.engine import StaffRoster
    from clinosim.simulator.outpatient import _simulate_outpatient_visit
    from clinosim.types.encounter import OrderType
    from clinosim.types.patient import PatientProfile

    patient = PatientProfile(patient_id="POP-000001", sex="M", age=68)
    visit_dt = datetime(2024, 4, 15, 10, 0)
    chemo_spec = {
        "labs": [],
        "visit_reason": {"en": "Chemotherapy infusion", "ja": "化学療法・点滴投与"},
        "chemo_regimen_name": "LHRH_q28d",
        "chemo_regimen": {
            "cycle_interval_days": 28,
            "course_cycles": 12,
            "cycle_orders": [
                {"drug": "Leuprorelin", "drug_ja": "リュープロレリン", "dose": "3.75mg", "route": "SC"},
            ],
        },
        "chemo_procedure": {"jp_code": "G004", "us_code": "96413", "duration_minutes": 60},
    }
    record = _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=visit_dt,
        roster=StaffRoster(),
        rng=np.random.default_rng(42),
        chronic_code="C61",
        followup_spec=chemo_spec,
        country="JP",
        department_id="internal_medicine",
    )

    # Order side: one MEDICATION order per cycle drug
    med_orders = [o for o in record.orders if o.order_type == OrderType.MEDICATION]
    assert len(med_orders) == 1, f"expected 1 med order per cycle drug, got {len(med_orders)}"
    order = med_orders[0]
    assert order.display_name == "Leuprorelin"
    assert order.route == "SC"
    assert order.dose_text_en == "3.75mg"
    assert order.dose_text_ja == "3.75mg"
    assert order.duration_days == 1  # cycle-day-only administration
    assert order.encounter_id == record.encounters[0].encounter_id
    assert order.clinical_intent.startswith("Chemotherapy cycle:")
    assert order.clinical_intent_ja.startswith("化学療法サイクル:")

    # MAR side: one MedicationAdministration per drug, linked by order_id
    assert len(record.medication_administrations) == 1
    mar = record.medication_administrations[0]
    assert mar.order_id == order.order_id
    assert mar.drug_name == "Leuprorelin"
    assert mar.status == "given"
    assert mar.dose == "3.75mg"
    assert mar.route == "SC"


def test_chemo_visit_multi_drug_regimen_emits_one_order_and_mar_per_drug() -> None:
    """Multi-drug regimen (FOLFOX: 3 drugs) must produce 3 Orders + 3
    MedicationAdministrations, all linked to the same encounter."""
    from datetime import datetime

    from clinosim.modules.staff.engine import StaffRoster
    from clinosim.simulator.outpatient import _simulate_outpatient_visit
    from clinosim.types.encounter import OrderType
    from clinosim.types.patient import PatientProfile

    patient = PatientProfile(patient_id="POP-000042", sex="F", age=65)
    visit_dt = datetime(2024, 5, 1, 10, 0)
    chemo_spec = {
        "labs": [],
        "visit_reason": {"en": "Chemotherapy infusion", "ja": "化学療法・点滴投与"},
        "chemo_regimen_name": "FOLFOX",
        "chemo_regimen": {
            "cycle_interval_days": 14,
            "course_cycles": 12,
            "cycle_orders": [
                {"drug": "Oxaliplatin", "drug_ja": "オキサリプラチン", "dose": "85mg/m2", "route": "IV"},
                {"drug": "Leucovorin", "drug_ja": "ロイコボリン", "dose": "400mg/m2", "route": "IV"},
                {"drug": "5-FU", "drug_ja": "フルオロウラシル", "dose": "400mg/m2 bolus", "route": "IV"},
            ],
        },
        "chemo_procedure": {"jp_code": "G004", "us_code": "96413", "duration_minutes": 60},
    }
    record = _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=visit_dt,
        roster=StaffRoster(),
        rng=np.random.default_rng(42),
        chronic_code="C18",
        followup_spec=chemo_spec,
        country="JP",
        department_id="internal_medicine",
    )

    med_orders = [o for o in record.orders if o.order_type == OrderType.MEDICATION]
    assert len(med_orders) == 3, f"expected 3 med orders (FOLFOX has 3 drugs), got {len(med_orders)}"
    assert len(record.medication_administrations) == 3
    # order_id ↔ MAR.order_id 1:1 pairing
    order_ids = {o.order_id for o in med_orders}
    mar_order_ids = {m.order_id for m in record.medication_administrations}
    assert order_ids == mar_order_ids, (
        f"Order.order_id ↔ MAR.order_id mismatch: orders={order_ids} mars={mar_order_ids}"
    )
    # All drugs represented
    assert {o.display_name for o in med_orders} == {"Oxaliplatin", "Leucovorin", "5-FU"}
    assert {m.drug_name for m in record.medication_administrations} == {"Oxaliplatin", "Leucovorin", "5-FU"}
