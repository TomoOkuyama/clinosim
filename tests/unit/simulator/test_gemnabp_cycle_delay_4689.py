"""Issue #4689: a GemNabP Day-1 dose delayed for a low blood count is re-checked by a visit of the
same cycle day and the cycle moves; a dose level a toxicity left carries to the next cycle.
ABRAXANE label (openFDA set id 24d10449-2936-4cd3-b7db-a7683db721e4) 2.6, Table 3 (dose levels,
"If additional dose reduction required: Discontinue"), Table 4 (Day 1 "Delay doses until
recovery") and Table 5 ("resume at next lower dose level")."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_chemo_regimens
from clinosim.modules.order.chemo_count_dose import (
    CountDose,
    carried_level,
    has_any_delay,
    recheck_days,
    rulesets_for,
    with_carried_level,
)
from clinosim.modules.population.engine import LifeEvent
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator import outpatient
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.phases._healthcare_calendar import chemo_cycle_move, chemo_recheck_event, chemo_visit_spec
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit


def _antineoplastic(records):
    """The administrations of the antineoplastic drugs: not the antiemetic premedication (Issue #4878)."""
    return [m for m in records if "-CHEMO-A" not in m.order_id]


_RULE = load_chemo_regimens()["regimens"]["GemNabP"]["count_dose_rule"]
_US = rulesets_for(_RULE, "US")[0]


def test_a_cycle_starts_from_the_level_the_last_earlier_cycle_gave() -> None:
    assert carried_level({}, 1) == 0
    assert carried_level({1: 1}, 1) == 0
    assert carried_level({1: 1}, 2) == 1
    assert carried_level({1: 1, 2: 2}, 3) == 2
    assert carried_level({1: 2, 3: 0}, 2) == 2  # only earlier cycles count


def test_a_dose_given_steps_down_by_the_carried_levels_to_the_lowest_level() -> None:
    assert with_carried_level(CountDose("ok", 0), 1, _US) == CountDose("ok", 1)
    assert with_carried_level(CountDose("reduce", 1), 1, _US).level == 2
    assert with_carried_level(CountDose("reduce", 2), 2, _US).level == 2  # no level below the 2nd reduction
    assert with_carried_level(CountDose("withhold", None, "withhold"), 2, _US).level is None
    assert with_carried_level(CountDose("ok", 0), 0, _US).level == 0
    # gemcitabine of the Japanese insert has no dose levels: nothing to step down to
    jp_gem = next(r for r in rulesets_for(_RULE, "JP") if r["name"] == "gemcitabine")
    assert with_carried_level(CountDose("ok", 0), 2, jp_gem).level == 0


def test_a_day_1_delay_of_any_ruleset_delays_the_visit() -> None:
    assert has_any_delay({"a": CountDose("", 0), "b": CountDose("", None, "delay")})
    assert not has_any_delay({"a": CountDose("", 0), "b": CountDose("ok", None, "withhold")})
    assert recheck_days(_RULE) == 7


def _visit(monkeypatch: pytest.MonkeyPatch, country: str, cycle: int, day: int, plt: float, prof, when: datetime):
    orig = outpatient._visit_true_labs
    monkeypatch.setattr(
        outpatient, "_visit_true_labs", lambda *a, **k: {**orig(*a, **k), "Plt": plt, "WBC": 6000.0, "ANC": 3000.0}
    )
    return _simulate_outpatient_visit(
        patient=prof,
        visit_type="chemo_visit",
        visit_date=when,
        roster=StaffRoster(),
        rng=determinism.default_rng(1),
        chronic_code="C25",
        followup_spec=chemo_visit_spec("chemo_regimens:GemNabP", cycle, day),
        country=country,
    )


def _prof(pid: str) -> PatientProfile:
    return PatientProfile(patient_id=pid, sex="M", age=66, height_cm=170.0, weight_kg=70.0)


def _doses(rec) -> list[str]:
    return [o.dose_text_en for o in rec.orders if o.order_type.value == "medication" and "-CHEMO-A" not in o.order_id]


def test_a_dose_level_a_reduction_left_starts_the_next_cycle(monkeypatch) -> None:
    prof = _prof("POP-F-4689a")
    _visit(monkeypatch, "US", 1, 1, 250, prof, datetime(2024, 3, 4, 10))
    d8 = _visit(monkeypatch, "US", 1, 8, 62, prof, datetime(2024, 3, 11, 10))  # platelets 62,000: 1 level
    assert _doses(d8) == ["100mg/m2", "800mg/m2"]
    # next cycle: counts fine, the reduced level stands
    d1 = _visit(monkeypatch, "US", 2, 1, 250, prof, datetime(2024, 4, 1, 10))
    assert _doses(d1) == ["100mg/m2", "800mg/m2"]
    assert [m.status for m in _antineoplastic(d1.medication_administrations)] == ["given", "given"]
    # a reduction again in the second cycle goes one level further down, and carries on
    d8b = _visit(monkeypatch, "US", 2, 8, 62, prof, datetime(2024, 4, 8, 10))
    assert _doses(d8b) == ["75mg/m2", "600mg/m2"]
    d1c = _visit(monkeypatch, "US", 3, 1, 250, prof, datetime(2024, 4, 29, 10))
    assert _doses(d1c) == ["75mg/m2", "600mg/m2"]


def test_a_course_without_a_reduction_stays_at_the_full_dose(monkeypatch) -> None:
    prof = _prof("POP-F-4689b")
    _visit(monkeypatch, "US", 1, 8, 250, prof, datetime(2024, 3, 11, 10))
    d1 = _visit(monkeypatch, "US", 2, 1, 250, prof, datetime(2024, 4, 1, 10))
    assert _doses(d1) == ["125mg/m2", "1000mg/m2"]


def test_a_dose_level_does_not_carry_to_the_next_years_course(monkeypatch) -> None:
    prof = _prof("POP-F-4689y")
    _visit(monkeypatch, "US", 1, 8, 62, prof, datetime(2024, 3, 11, 10))
    d1 = _visit(monkeypatch, "US", 2, 1, 250, prof, datetime(2025, 4, 1, 10))
    assert _doses(d1) == ["125mg/m2", "1000mg/m2"]


def test_jp_gemcitabine_is_delayed_with_the_nab_paclitaxel(monkeypatch) -> None:
    # platelets 90,000: below 100,000 delays nab-paclitaxel, above 70,000 does not delay gemcitabine
    # alone, but the combination is delayed as a whole
    prof = _prof("POP-F-4689c")
    rec = _visit(monkeypatch, "JP", 1, 1, 90, prof, datetime(2024, 3, 4, 10))
    assert [m.status for m in _antineoplastic(rec.medication_administrations)] == ["held", "held"]
    assert prof.visit_ledger.chemo_day1_delayed


def test_a_day_1_visit_that_gave_its_dose_sets_no_delay(monkeypatch) -> None:
    prof = _prof("POP-F-4689d")
    _visit(monkeypatch, "US", 1, 1, 70, prof, datetime(2024, 3, 4, 10))
    assert prof.visit_ledger.chemo_day1_delayed
    _visit(monkeypatch, "US", 1, 1, 250, prof, datetime(2024, 3, 11, 10))
    assert not prof.visit_ledger.chemo_day1_delayed


def _event(day: int, cycle: int, when: date, recheck: int = 0) -> LifeEvent:
    return LifeEvent(
        person_id="P1",
        event_type="chemo_visit",
        event_date=when,
        disease_id="C25",
        protocol_source="chemo_regimens:GemNabP",
        chemo_cycle=cycle,
        chemo_day=day,
        chemo_recheck=recheck,
    )


def test_a_delayed_day_1_queues_a_recheck_and_moves_the_cycle(monkeypatch) -> None:
    prof = _prof("POP-F-4689e")
    day1 = _event(1, 1, date(2024, 3, 4))
    visit_time = datetime(2024, 3, 4, 10)
    _visit(monkeypatch, "US", 1, 1, 70, prof, visit_time)
    recheck = chemo_recheck_event(prof, day1, visit_time)
    assert recheck is not None
    assert (recheck.event_date, recheck.chemo_cycle, recheck.chemo_day, recheck.chemo_recheck) == (
        date(2024, 3, 11),
        1,
        1,
        1,
    )
    # Day 8 and 15 of the cycle and the next cycle's Day 1 follow the moved Day 1
    assert chemo_cycle_move(prof, _event(8, 1, date(2024, 3, 11))) == date(2024, 3, 18)
    assert chemo_cycle_move(prof, _event(15, 1, date(2024, 3, 18))) == date(2024, 3, 25)
    assert chemo_cycle_move(prof, _event(1, 2, date(2024, 4, 1))) == date(2024, 4, 8)
    # the re-check is on its day; the delay is read once
    assert chemo_cycle_move(prof, recheck) is None
    assert chemo_recheck_event(prof, day1, visit_time) is None


def test_a_second_delay_moves_the_cycle_a_second_week(monkeypatch) -> None:
    prof = _prof("POP-F-4689f")
    day1 = _event(1, 1, date(2024, 3, 4))
    _visit(monkeypatch, "US", 1, 1, 70, prof, datetime(2024, 3, 4, 10))
    first = chemo_recheck_event(prof, day1, datetime(2024, 3, 4, 10))
    assert first is not None
    _visit(monkeypatch, "US", 1, 1, 80, prof, datetime(2024, 3, 11, 10))
    second = chemo_recheck_event(prof, first, datetime(2024, 3, 11, 10))
    assert second is not None and second.event_date == date(2024, 3, 18) and second.chemo_recheck == 2
    assert chemo_cycle_move(prof, _event(8, 1, date(2024, 3, 11))) == date(2024, 3, 25)
    # the recovered re-check gives the dose and queues nothing
    _visit(monkeypatch, "US", 1, 1, 250, prof, datetime(2024, 3, 18, 10))
    assert chemo_recheck_event(prof, second, datetime(2024, 3, 18, 10)) is None
    assert chemo_cycle_move(prof, _event(8, 1, date(2024, 3, 11))) == date(2024, 3, 25)


def test_a_recheck_in_the_next_year_is_not_queued_and_the_cycle_does_not_move(monkeypatch) -> None:
    prof = _prof("POP-F-4689g")
    visit_time = datetime(2024, 12, 28, 10)
    _visit(monkeypatch, "US", 1, 1, 70, prof, visit_time)
    assert chemo_recheck_event(prof, _event(1, 1, date(2024, 12, 28)), visit_time) is None
    assert replace(_event(8, 1, date(2024, 12, 28)), event_date=date(2024, 12, 28)).chemo_recheck == 0


def test_no_delay_before_a_visit_moves_nothing() -> None:
    prof = SimpleNamespace(visit_ledger=_prof("x").visit_ledger)
    assert chemo_cycle_move(prof, _event(8, 1, date(2024, 3, 11))) is None


def test_a_day_15_visit_does_not_read_the_day_8_band_of_a_previous_years_cycle(monkeypatch) -> None:
    """Issue #4704: cycle numbers restart each year; a Day 8 not seen this year reads as not seen."""
    prof = _prof("POP-F-4704")
    _visit(monkeypatch, "US", 1, 8, 62, prof, datetime(2024, 3, 11, 10))  # a reduced Day 8 of last year's cycle 1
    d15 = _visit(monkeypatch, "US", 1, 15, 250, prof, datetime(2025, 3, 18, 10))  # this year's Day 8 was not seen
    assert _doses(d15) == ["125mg/m2", "1000mg/m2"]
