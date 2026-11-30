"""Issue #4280: a lab trend compares two results against one reference range.

After warfarin is stopped or held, the INR of the stop day is judged against
the therapeutic range (in range, no flag) and the next day's lower INR against
the general range (H). The change of flag comes from the change of range, not
from the value: judged against today's range, the higher previous value carries
the same flag. A fall toward the general range is therefore an improvement,
never "Key labs worsening".
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.document.narrative._progress_course import lab_course_lines
from clinosim.modules.document.narrative.lab_timeseries import lab_trend

pytestmark = pytest.mark.unit

ADMIT = "2026-04-13T08:00:00"


def _lab(value, flag, at):
    return {"lab_name": "PT_INR", "value": value, "unit": "{INR}", "flag": flag, "result_datetime": at}


def _ctx(labs, *, day, lang):
    return SimpleNamespace(
        target_lang=lang,
        day_index=day,
        lab_results=labs,
        encounter={"admission_datetime": ADMIT},
        disease_protocol=SimpleNamespace(expected_lab_distributions={"admission": {"PT_INR": {}}}),
    )


AFTER_HOLD = [_lab(2.0, None, "2026-04-13T09:00:00"), _lab(1.6, "H", "2026-04-14T07:00:00")]


def test_inr_falling_after_a_hold_is_improving() -> None:
    (entry,) = lab_trend(AFTER_HOLD, ADMIT, 1)
    assert entry["direction"] == "improving"


@pytest.mark.parametrize(
    "lang,expected",
    [("en", "Key labs improving (PT-INR 2.0 → 1.6)."), ("ja", "主要検査は改善傾向 (PT-INR 2.0 → 1.6)。")],
)
def test_course_line_names_the_fall_as_improving(lang: str, expected: str) -> None:
    lines = lab_course_lines(_ctx(AFTER_HOLD, day=1, lang=lang), None)
    assert lines == [expected]


def test_a_new_high_flag_on_a_rising_value_is_still_worsening() -> None:
    labs = [_lab(1.0, None, "2026-04-13T09:00:00"), _lab(1.6, "H", "2026-04-14T07:00:00")]
    (entry,) = lab_trend(labs, ADMIT, 1)
    assert entry["direction"] == "worsening"


def test_a_new_low_flag_on_a_rising_value_is_improving() -> None:
    # Judged against today's range, the lower previous value was low as well.
    labs = [_lab(1.2, "H", "2026-04-13T09:00:00"), _lab(1.5, "L", "2026-04-14T07:00:00")]
    (entry,) = lab_trend(labs, ADMIT, 1)
    assert entry["direction"] == "improving"


def test_a_new_low_flag_on_a_falling_value_is_still_worsening() -> None:
    labs = [_lab(2.4, None, "2026-04-13T09:00:00"), _lab(1.6, "L", "2026-04-14T07:00:00")]
    (entry,) = lab_trend(labs, ADMIT, 1)
    assert entry["direction"] == "worsening"
