"""Issue #4558: one rule for when a lab result counts as changed.

The progress note's key-lab course line and the per-lab trend line (the LLM
context ``lab_trend_today``) both read ``lab_trend``: a direction is stated
when the flag severity changes or the value leaves the stable band, and the
move is meaningful by the analyte's absolute change or the relative change
(``progress_course.yaml`` ``lab_course``). A flag crossing by a small change is
stated in neither place; a meaningful change in both."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.document.narrative import _progress_course, lab_timeseries
from clinosim.modules.document.narrative._progress_course import lab_course_lines
from clinosim.modules.document.narrative._replacement_renderers import _render_lab_trend_today
from clinosim.modules.document.narrative.lab_timeseries import lab_trend

pytestmark = pytest.mark.unit

ADMIT = "2026-04-13T08:00:00"


def _lab(name, value, unit, flag, at):
    return {"lab_name": name, "value": value, "unit": unit, "flag": flag, "result_datetime": at}


def _ctx(labs, name, *, lang):
    return SimpleNamespace(
        target_lang=lang,
        day_index=1,
        lab_results=labs,
        encounter={"admission_datetime": ADMIT},
        disease_protocol=SimpleNamespace(expected_lab_distributions={"admission": {name: {}}}),
    )


# Glucose 106 -> 114 mg/dL crosses the flag (normal -> H) by 7.5 %: below the
# relative change of lab_course and with no absolute change listed.
SMALL_CROSSING = [
    _lab("Glucose", 106, "mg/dL", None, "2026-04-13T09:00:00"),
    _lab("Glucose", 114, "mg/dL", "H", "2026-04-14T07:00:00"),
]
# CRP 2.77 -> 0.38 mg/dL: H -> normal, a large move.
MEANINGFUL = [
    _lab("CRP", 2.77, "mg/dL", "H", "2026-04-13T09:00:00"),
    _lab("CRP", 0.38, "mg/dL", None, "2026-04-14T07:00:00"),
]
# Creatinine 4.0 -> 4.35 mg/dL, both H: 8.75 % (inside the stable band) but at
# least the analyte's absolute change of 0.3 mg/dL. The band still applies to a
# same-flag move, so it is stable.
SAME_FLAG_INSIDE_BAND = [
    _lab("Creatinine", 4.0, "mg/dL", "H", "2026-04-13T09:00:00"),
    _lab("Creatinine", 4.35, "mg/dL", "H", "2026-04-14T07:00:00"),
]


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_a_flag_crossing_by_a_small_change_is_stated_in_neither_place(lang: str) -> None:
    (entry,) = lab_trend(SMALL_CROSSING, ADMIT, 1)
    assert entry["direction"] == "stable"
    assert lab_course_lines(_ctx(SMALL_CROSSING, "Glucose", lang=lang), None) == []
    trend_line = _render_lab_trend_today(SMALL_CROSSING, 1, ADMIT, lang=lang)
    assert "worsening" not in trend_line and "悪化" not in trend_line


@pytest.mark.parametrize(
    "lang,course,trend_word",
    [
        ("en", "Key labs improving (CRP 2.77 → 0.38 mg/dL).", "improving"),
        ("ja", "主要検査は改善傾向 (CRP 2.77 → 0.38 mg/dL)。", "改善"),
    ],
)
def test_a_meaningful_change_is_stated_in_both(lang: str, course: str, trend_word: str) -> None:
    (entry,) = lab_trend(MEANINGFUL, ADMIT, 1)
    assert entry["direction"] == "improving"
    assert lab_course_lines(_ctx(MEANINGFUL, "CRP", lang=lang), None) == [course]
    assert trend_word in _render_lab_trend_today(MEANINGFUL, 1, ADMIT, lang=lang)


def test_a_same_flag_move_inside_the_band_stays_stable() -> None:
    (entry,) = lab_trend(SAME_FLAG_INSIDE_BAND, ADMIT, 1)
    assert entry["direction"] == "stable"


def test_the_stable_band_is_the_yaml() -> None:
    rules = _progress_course.load_progress_course_rules().lab_course
    assert lab_timeseries.LAB_FLAG_TREND.stable_relative_delta == rules.stable_relative_change
