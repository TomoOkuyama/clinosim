"""Issue #4763: a patient is in one place at a time; an ED visit does not overlap a visit of the same day."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.simulator._scheduling_thresholds import OUTPATIENT_SAME_DAY_GAP_MINUTES
from clinosim.simulator.phases import _ed_slot
from clinosim.simulator.phases._healthcare_calendar import (
    note_visit_span,
    place_outpatient_visit,
    visit_clash_end,
)

pytestmark = pytest.mark.unit

_DAY = datetime(2025, 12, 13)
_GAP = timedelta(minutes=OUTPATIENT_SAME_DAY_GAP_MINUTES)


def _visit_of(start: datetime, end: datetime) -> SimpleNamespace:
    return SimpleNamespace(encounters=[SimpleNamespace(admission_datetime=start, discharge_datetime=end)])


def test_clash_end_is_the_latest_end_of_the_spans_the_period_overlaps() -> None:
    spans: dict = {}
    note_visit_span(spans, "P1", _visit_of(_DAY.replace(hour=10, minute=42), _DAY.replace(hour=10, minute=54)))
    note_visit_span(spans, "P1", _visit_of(_DAY.replace(hour=15), _DAY.replace(hour=16)))
    assert visit_clash_end(
        spans, "P1", _DAY.replace(hour=10, minute=2), _DAY.replace(hour=13, minute=8)
    ) == _DAY.replace(hour=10, minute=54)
    assert visit_clash_end(spans, "P1", _DAY.replace(hour=8), _DAY.replace(hour=10, minute=42)) is None  # touching
    assert visit_clash_end(spans, "P1", _DAY.replace(hour=11), _DAY.replace(hour=14)) is None
    assert visit_clash_end(spans, "P2", _DAY.replace(hour=10), _DAY.replace(hour=13)) is None


def test_an_open_ended_record_is_not_a_span() -> None:
    spans: dict = {}
    note_visit_span(spans, "P1", SimpleNamespace(encounters=[SimpleNamespace(discharge_datetime=None)]))
    assert spans == {}


def test_a_visit_planned_inside_an_ed_visit_starts_after_it() -> None:
    spans: dict = {}
    note_visit_span(spans, "P1", _visit_of(_DAY.replace(hour=10, minute=2), _DAY.replace(hour=13, minute=8)))
    start = place_outpatient_visit(spans, "P1", _DAY.replace(hour=10, minute=42))
    assert start == _DAY.replace(hour=13, minute=8) + _GAP


class _Stays:
    def active_at(self, _records, _person_id, _when):
        return None


def _dispatch(monkeypatch: pytest.MonkeyPatch, spans: dict, hours: float = 3.0) -> tuple[list, list]:
    person = SimpleNamespace(is_in_population_at=lambda _d: True)
    ctx = SimpleNamespace(
        population=SimpleNamespace(get_person=lambda _pid: person),
        inpatient_stays=_Stays(),
        patient_records=[],
        visit_day_spans=spans,
        patient_cache={},
        master_seed=1,
        demo=None,
        roster=None,
        config=SimpleNamespace(country="US"),
    )
    sampler = SimpleNamespace(ctx=ctx, conditions=[], condition=lambda _s: ({}, None))
    draws: list = []

    def simulate(_patient, _cond, when, _roster, rng, **_kw):
        draws.append((when, float(rng.random())))
        return _visit_of(when, when + timedelta(hours=hours))

    monkeypatch.setattr(_ed_slot, "_activate_cached_person", lambda *a, **k: object())
    monkeypatch.setattr(_ed_slot, "is_neonate_excluded", lambda *a, **k: False)
    monkeypatch.setattr(_ed_slot, "_simulate_ed_visit", simulate)
    monkeypatch.setattr(_ed_slot, "schedule_wound_followup", lambda *a, **k: None)
    slot = SimpleNamespace(slot_datetime=_DAY.replace(hour=10, minute=2), person_id="P1", rng=np.random.default_rng(5))
    _ed_slot.dispatch_ed_slot(slot, sampler)  # type: ignore[arg-type]
    return ctx.patient_records, draws


def test_an_ed_visit_that_would_contain_a_visit_starts_after_it(monkeypatch: pytest.MonkeyPatch) -> None:
    spans: dict = {}
    note_visit_span(spans, "P1", _visit_of(_DAY.replace(hour=10, minute=42), _DAY.replace(hour=10, minute=54)))
    records, draws = _dispatch(monkeypatch, spans)
    assert len(records) == 1
    assert records[0].encounters[0].admission_datetime == _DAY.replace(hour=10, minute=54) + _GAP
    # the shifted visit is drawn from the same random state as the first attempt
    assert [d[1] for d in draws][0] == draws[-1][1] and len(draws) == 2
    # and the ED visit is itself on the patient's day for the visits that follow
    assert visit_clash_end(spans, "P1", _DAY.replace(hour=11), _DAY.replace(hour=12)) is not None


def test_an_ed_visit_clear_of_the_visits_keeps_its_time(monkeypatch: pytest.MonkeyPatch) -> None:
    spans: dict = {}
    note_visit_span(spans, "P1", _visit_of(_DAY.replace(hour=15), _DAY.replace(hour=15, minute=30)))
    records, draws = _dispatch(monkeypatch, spans, hours=1.0)
    assert records[0].encounters[0].admission_datetime == _DAY.replace(hour=10, minute=2)
    assert len(draws) == 1
