"""Issue #4560: a note states only the drug-safety events logged by its authored
time. An event without a hospital-day number (an avoidance logged when a later
order was written) is placed by the time it was logged; a whole-stay document
(the discharge summary) keeps every event."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.document.narrative._safety_skips import known_by_hospital_day, progress_note_safety_skips
from clinosim.modules.document.narrative.context import _build_safety_skips

_ADMITTED = datetime(2026, 7, 1, 10, 0)
# Logged on hospital day 5, with no day number (an avoidance of a later order).
_LOGGED = datetime(2026, 7, 5, 14, 30)


def _avoid(timestamp: datetime | None = _LOGGED) -> dict:
    return {
        "considered": "Ibuprofen",
        "considered_ja": "イブプロフェン",
        "avoided_due_to": "Warfarin",
        "avoided_due_to_ja": "ワルファリン",
        "substituted_with": "Acetaminophen",
        "substituted_with_ja": "アセトアミノフェン",
        "severity": "major",
        "event_type": "avoid",
        "stopped_on_day": None,
        "rule_id": "nsaid-anticoagulant",
        "timestamp": None if timestamp is None else timestamp.isoformat(),
    }


def test_the_reshaped_entry_carries_the_logged_time() -> None:
    entry = SimpleNamespace(
        encounter_id="ENC-1",
        candidate_drug="Ibuprofen",
        candidate_drug_ja="イブプロフェン",
        active_conflict="Warfarin",
        active_conflict_ja="ワルファリン",
        verdict=None,
        substituted_with=None,
        substituted_with_ja=None,
        context_hint=None,
        timestamp=_LOGGED.isoformat(),
        event_type="avoid",
        stopped_on_day=None,
    )
    patient = SimpleNamespace(safety_skip_log=[entry])
    [skip] = _build_safety_skips(patient, SimpleNamespace(id="ENC-1"))
    assert skip["timestamp"] == _LOGGED.isoformat()


def test_an_event_without_a_day_logged_on_day_5_is_not_in_the_day_1_note() -> None:
    day_1_note = datetime(2026, 7, 1, 17, 0)
    assert progress_note_safety_skips([_avoid()], hospital_day=1, as_of=day_1_note) == []
    assert known_by_hospital_day([_avoid()], 1, as_of=day_1_note) == []


def test_the_same_event_is_in_the_note_written_after_it() -> None:
    day_5_evening = datetime(2026, 7, 5, 17, 0)
    assert len(progress_note_safety_skips([_avoid()], hospital_day=5, as_of=day_5_evening)) == 1


def test_an_event_and_a_note_on_the_same_day_are_ordered_by_time() -> None:
    day_5_morning = datetime(2026, 7, 5, 9, 0)
    assert progress_note_safety_skips([_avoid()], hospital_day=5, as_of=day_5_morning) == []


def test_an_event_without_a_logged_time_is_kept() -> None:
    assert len(progress_note_safety_skips([_avoid(None)], hospital_day=1, as_of=datetime(2026, 7, 1, 17, 0))) == 1


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_template_progress_note_and_discharge_summary(lang: str) -> None:
    """The day-1 progress note's plan does not state it; the discharge summary's
    prompt (whole stay) does."""
    from clinosim.modules.document.narrative._template_helpers import _render_safety_skips_line
    from clinosim.modules.document.narrative.replacement_strategy import _build_extra_context
    from tests.unit.modules.document.narrative.test_safety_skip_event_types import _make_ctx, _Spec

    kept = progress_note_safety_skips([_avoid()], hospital_day=1, as_of=datetime(2026, 7, 1, 17, 0))
    assert _render_safety_skips_line(kept, lang) == ""
    ctx = _make_ctx([_avoid()], target_lang=lang, doc_type="progress_note")
    ctx.authored_datetime = datetime(2026, 7, 7, 11, 0)
    assert "considered_but_not_prescribed" in _build_extra_context(ctx, _Spec("discharge_summary"))


def test_llm_prompt_of_a_progress_note_omits_a_later_event_without_a_day() -> None:
    from clinosim.modules.document.narrative.replacement_strategy import _build_extra_context
    from tests.unit.modules.document.narrative.test_safety_skip_event_types import _make_ctx, _Spec

    early = _make_ctx([_avoid()], doc_type="progress_note")
    early.authored_datetime = datetime(2026, 7, 1, 17, 0)
    assert "considered_but_not_prescribed" not in _build_extra_context(early, _Spec("progress_note"))
    late = _make_ctx([_avoid()], doc_type="progress_note")
    late.day_index = 4
    late.authored_datetime = datetime(2026, 7, 5, 17, 0)
    assert "Ibuprofen" in _build_extra_context(late, _Spec("progress_note"))["considered_but_not_prescribed"]
