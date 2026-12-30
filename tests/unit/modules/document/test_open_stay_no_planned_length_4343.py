"""The documents of a stay still open at the snapshot state no planned length (Issue #4343, AD-32).

The clinical impressions of an open stay said "Day 5 of 27" ("全27病日"), the
planned length of a stay that had not ended. The narrative pass sizes an open
stay from its states, which end at the snapshot, so the LLM prompt context
gave the snapshot day as the expected length ("day 4 of expected 4") with the
discharge-day phase, and the stable-day progress phrase took the
discharge-eve pool on the snapshot day.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim.locale.loader import load_inpatient_subjective_pool, resolve_localized_display
from clinosim.modules.document.engine import _clinical_impression_records
from clinosim.modules.document.narrative.renderers._composers import select_stable_progress_phrase
from clinosim.modules.document.narrative.replacement_strategy import _build_extra_context
from tests.unit.modules.document.narrative.test_safety_skip_event_types import _make_ctx, _Spec

pytestmark = pytest.mark.unit

ADMITTED = datetime(2026, 6, 26, 7, 2)


def _impressions(in_progress: bool) -> list:
    enc = SimpleNamespace(disease_id="sepsis", severity="severe")
    return _clinical_impression_records(enc, "inpatient", "ENC-1", ADMITTED, 27, in_progress, "DR-1", "US")


@pytest.mark.parametrize(("field", "total"), [("description", " of 27 "), ("description_ja", "全27病日")])
def test_an_open_stay_impression_states_no_planned_total(field: str, total: str) -> None:
    texts = [getattr(ci, field) for ci in _impressions(in_progress=True)]
    assert all(total not in text for text in texts), texts[4]


def test_an_open_stay_impression_states_the_hospital_day() -> None:
    ci = _impressions(in_progress=True)[4]
    assert ci.description.startswith("Day 5 inpatient clinical assessment for sepsis")
    assert ci.description_ja.startswith("入院第5病日 臨床評価")


@pytest.mark.parametrize(("field", "total"), [("description", "Day 5 of 27 "), ("description_ja", "第5病日／全27病日")])
def test_a_completed_stay_impression_keeps_its_length(field: str, total: str) -> None:
    assert total in getattr(_impressions(in_progress=False)[4], field)


def _open_ctx(lang: str, *, day_index: int, los_days: int, status: str = "in_progress") -> SimpleNamespace:
    ctx = _make_ctx([], target_lang=lang, doc_type="progress_note")
    ctx.encounter.status = status
    ctx.encounter.discharge_datetime = None if status == "in_progress" else datetime(2026, 7, 1, 10)
    ctx.encounter.discharge_disposition = ""
    ctx.day_index, ctx.los_days = day_index, los_days
    return ctx


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_the_prompt_of_an_open_stay_states_no_expected_length(lang: str) -> None:
    extra = _build_extra_context(_open_ctx(lang, day_index=4, los_days=4), _Spec("progress_note"))
    assert "length_of_stay_days" not in extra
    progress = extra["stay_progress"]
    assert "expected" not in progress and "予定" not in progress
    assert "discharge" not in progress.lower() and "退院" not in progress
    assert ("4" if lang == "en" else "5") in progress


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_the_prompt_of_a_completed_stay_keeps_its_length(lang: str) -> None:
    extra = _build_extra_context(_open_ctx(lang, day_index=4, los_days=5, status="completed"), _Spec("progress_note"))
    assert extra["length_of_stay_days"] == "5"
    assert "5" in extra["stay_progress"]


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_the_snapshot_day_phrase_of_an_open_stay_is_not_the_discharge_eve(lang: str) -> None:
    pool = load_inpatient_subjective_pool()
    eve = {resolve_localized_display(p, lang, fallback="") for p in pool.get("eve") or []}
    late = {resolve_localized_display(p, lang, fallback="") for p in pool.get("late") or []}
    for day_index in (3, 4):  # the snapshot day and the one before it, los_days 4 (states through the snapshot)
        phrase = select_stable_progress_phrase(_open_ctx(lang, day_index=day_index, los_days=4), lang=lang)
        assert phrase and phrase not in eve | late, phrase
