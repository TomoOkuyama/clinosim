"""Issue #4680: outpatient rehabilitation courses after a home discharge."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.disease import known_disease_ids
from clinosim.modules.encounter.protocol import load_all_encounter_conditions, recurring_schedule
from clinosim.seeding import PHASE_OUTPATIENT_CAL, derive_phase_rng
from clinosim.simulator import rehab_courses as rc
from clinosim.simulator._dispatch import InpatientStayIndex
from clinosim.simulator.phases._healthcare_calendar import dispatch_calendar_event
from clinosim.types.population import LifeEvent
from tests.unit.simulator.test_no_visit_during_stay_2996 import _stay

pytestmark = pytest.mark.unit

_DISCHARGE = datetime(2024, 3, 4, 11, 0)


def _discharged(
    disease: str = "acute_mi",
    disposition: str = "home",
    deceased: bool = False,
    age: int = 66,
    pid: str = "P-1",
    enc: str = "E-1",
) -> SimpleNamespace:
    return SimpleNamespace(
        procedures=[],
        deceased=deceased,
        patient=SimpleNamespace(patient_id=pid, age=age),
        condition_event=SimpleNamespace(ground_truth_diseases=[disease]),
        encounters=[
            SimpleNamespace(encounter_id=enc, discharge_datetime=_DISCHARGE, discharge_disposition=disposition)
        ],
    )


@pytest.fixture
def everyone_takes_part(monkeypatch: pytest.MonkeyPatch) -> None:
    rules = rc._load_rules()
    everyone = rules.model_copy(
        update={"courses": {d: c.model_copy(update={"participation": 1.0}) for d, c in rules.courses.items()}}
    )
    monkeypatch.setattr(rc, "_load_rules", lambda: everyone)


class _FixedRng:
    """A generator that always draws the same end of every range: ``high``
    picks the last band and the largest value, else the first and smallest."""

    def __init__(self, high: bool) -> None:
        self._high = high

    def random(self) -> float:
        return 0.999 if self._high else 0.0

    def integers(self, lo: int, hi: int | None = None) -> int:
        if hi is None:
            lo, hi = 0, lo
        return hi - 1 if self._high else lo


def _events(record: SimpleNamespace, country: str = "US") -> list[LifeEvent]:
    return rc.rehab_visit_events(record, country, 42)


def test_the_table_names_only_diseases_that_exist_and_protocols_with_a_schedule() -> None:
    protocols = load_all_encounter_conditions()
    assert set(rc._load_rules().courses) <= set(known_disease_ids())
    for disease in set(rc._load_rules().courses):
        protocol = rc.course_protocol(disease)
        assert protocol in protocols and protocols[protocol].get("recurring_schedule")


def test_the_qualifying_stays_are_the_ones_the_issue_names() -> None:
    assert set(rc._load_rules().courses) == {
        "acute_mi",
        "hip_fracture",
        "vertebral_compression_fracture",
        "wrist_fracture_surgical",
        "elective_knee_arthroplasty",
        "cerebral_infarction",
        "hemorrhagic_stroke",
    }
    assert rc.course_protocol("acute_mi") == "cardiac_rehabilitation"
    assert rc.course_protocol("hip_fracture") == "rehabilitation_outpatient"
    assert rc.course_protocol("heart_failure_exacerbation") is None


def test_a_participating_home_discharge_gets_the_course_after_the_post_discharge_visit(
    everyone_takes_part: None,
) -> None:
    events = _events(_discharged())
    days = [e.event_date for e in events]
    assert 1 <= len(days) <= 36 and days == sorted(days)
    assert days[0] >= date(2024, 3, 19)  # discharge + 15 days: after the day-14 clinic visit
    patterns = [set(p) for p in recurring_schedule("cardiac_rehabilitation").weekday_patterns]
    assert any(all(d.weekday() in p for d in days) for p in patterns)
    assert {(e.event_type, e.disease_id, e.encounter_type) for e in events} == {
        (rc.REHAB_VISIT_EVENT, "cardiac_rehabilitation", "outpatient")
    }


def test_a_cardiac_course_is_three_a_week_and_a_full_one_is_36_sessions(everyone_takes_part: None) -> None:
    assert recurring_schedule("cardiac_rehabilitation").visits_per_week == 3
    us = rc.course_days(_FixedRng(True), "acute_mi", _DISCHARGE.date(), "US")
    assert len(us) == 36
    assert len({d.isocalendar()[:2] for d in us}) <= 13  # about 12 weeks
    # JP: the 150-day limit counted from the first session does not cut a 12-week course.
    assert len(rc.course_days(_FixedRng(True), "acute_mi", _DISCHARGE.date(), "JP")) == 36


def test_the_jp_limit_of_150_days_ends_a_long_course(
    everyone_takes_part: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = rc._load_rules().protocols["cardiac_rehabilitation"]
    longer = spec.model_copy(
        update={"session_bands": [rc._SessionBand(min=200, max=200, weight=1.0)]},
    )
    rules = rc._load_rules()
    monkeypatch.setattr(
        rc,
        "_load_rules",
        lambda: rules.model_copy(update={"protocols": {**rules.protocols, "cardiac_rehabilitation": longer}}),
    )
    jp = rc.course_days(_FixedRng(True), "acute_mi", _DISCHARGE.date(), "JP")
    assert spec.max_course_days["jp"] - 7 <= (jp[-1] - jp[0]).days < spec.max_course_days["jp"]
    us = rc.course_days(_FixedRng(True), "acute_mi", _DISCHARGE.date(), "US")
    assert spec.max_course_days["jp"] < (us[-1] - us[0]).days < spec.max_course_days["us"]


def test_a_discharge_to_a_facility_or_a_death_has_no_course(everyone_takes_part: None) -> None:
    assert _events(_discharged(disposition="snf")) == []
    assert _events(_discharged(disposition="exp", deceased=True)) == []
    assert _events(_discharged(deceased=True)) == []


def test_a_disease_without_a_course_and_a_patient_below_the_minimum_age_have_none(everyone_takes_part: None) -> None:
    assert _events(_discharged(disease="heart_failure_exacerbation")) == []
    assert _events(_discharged(age=30)) == []  # cardiac_rehabilitation: adults_50plus
    assert _events(_discharged(disease="hip_fracture", age=12)) == []  # rehabilitation_outpatient: adults


def _draw(i: int, procedures: set[str] | None = None) -> list[date]:
    rng = derive_phase_rng(42, PHASE_OUTPATIENT_CAL, f"P-{i}|rehab_course|E-{i}")
    return rc.course_days(rng, "acute_mi", date(2024, 3, 4), "US", procedures)


@pytest.mark.parametrize(
    ("procedures", "share"),
    [
        (None, 0.071),
        ({"urinary_catheter"}, 0.071),
        ({"coronary_pci"}, 0.345),
        ({"coronary_artery_bypass"}, 0.345),
    ],
)
def test_participation_is_the_yamls_share(procedures: set[str] | None, share: float) -> None:
    n = 4000
    assert abs(sum(bool(_draw(i, procedures)) for i in range(n)) / n - share) < 0.02


def test_the_same_stay_gets_the_same_course() -> None:
    assert _draw(9) == _draw(9)


def test_session_counts_follow_the_source_bands() -> None:
    counts = [len(days) for i in range(6000) if (days := _draw(i, {"coronary_pci"}))]
    assert len(counts) > 500
    assert abs(sum(c >= 36 for c in counts) / len(counts) - 0.265) < 0.05
    assert abs(sum(c >= 25 for c in counts) / len(counts) - 0.56) < 0.06


def test_a_stay_covering_the_session_start_or_end_replaces_it() -> None:
    records = [_stay("P1", datetime(2024, 5, 6, 8, 0), datetime(2024, 5, 9, 11, 0))]
    args = ("cardiac_rehabilitation", "US")
    assert rc.session_overlaps_stay(InpatientStayIndex(), records, "P1", datetime(2024, 5, 7, 9, 30), *args)
    assert not rc.session_overlaps_stay(InpatientStayIndex(), records, "P1", datetime(2024, 5, 10, 9, 30), *args)
    later = [_stay("P1", datetime(2024, 5, 10, 10, 15), datetime(2024, 5, 14, 11, 0))]
    assert rc.session_overlaps_stay(InpatientStayIndex(), later, "P1", datetime(2024, 5, 10, 9, 30), *args)


def test_dispatch_holds_no_session_during_a_stay() -> None:
    records = [_stay("P1", datetime(2024, 6, 10, 9, 0), datetime(2024, 6, 15, 10, 0))]

    class _Person:
        person_id = "P1"

        def is_in_population_at(self, when) -> bool:
            return True

    ctx = SimpleNamespace(
        population=SimpleNamespace(get_person=lambda pid: _Person()),
        patient_records=records,
        inpatient_stays=InpatientStayIndex(),
        visit_day_spans={},
        master_seed=42,
        config=SimpleNamespace(country="US"),
    )
    event = LifeEvent(
        person_id="P1",
        event_type=rc.REHAB_VISIT_EVENT,
        event_date=date(2024, 6, 12),
        disease_id="rehabilitation_outpatient",
    )
    assert dispatch_calendar_event(event, ctx) is None
    assert len(records) == 1


def test_dispatch_drops_a_session_dated_after_the_person_left_the_population() -> None:
    class _Gone:
        person_id = "P1"

        def is_in_population_at(self, when) -> bool:
            return False

    ctx = SimpleNamespace(population=SimpleNamespace(get_person=lambda pid: _Gone()), patient_records=[])
    event = LifeEvent(
        person_id="P1",
        event_type=rc.REHAB_VISIT_EVENT,
        event_date=date(2024, 6, 12),
        disease_id="cardiac_rehabilitation",
    )
    assert dispatch_calendar_event(event, ctx) is None
    assert ctx.patient_records == []
