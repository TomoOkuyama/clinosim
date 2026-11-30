"""A complication's monitoring labs are drawn while it is active (Issue #4175).

A complication's ``monitoring_labs`` are drawn with the morning labs from the day
after its onset while the complication is active: through the morning of the
resolution the stay records, or to discharge when no resolution is recorded. A
complication with a declared course (``sustained_state``) is recorded resolved on
the first morning none of its declared state variables is held any more.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.clinical_course.complication_monitoring import (
    complications_monitored_on,
    record_complication_resolutions,
)
from clinosim.modules.clinical_course.complications import build_complication

_HELD_COURSE = {"coagulation_status": {"level": 0.85, "driver": "inflammation_level", "release_below": 0.3}}
_COURSE = {"name": "course", "monitoring_labs": ["DIC_panel"], "sustained_state": _HELD_COURSE}
_PLAIN = {"name": "plain", "monitoring_labs": ["Fibrinogen"], "state_impact": {"perfusion_status": -0.1}}
_UNMONITORED = {"name": "unmonitored", "state_impact": {"perfusion_status": -0.1}}


def _occurrence(name: str, onset_day: int) -> dict[str, Any]:
    return build_complication(name=name, onset_day=onset_day, onset_datetime=None, source="daily_loop")


def _names(entries: list[dict[str, Any]], occurred: list[Any], day: int) -> list[str]:
    return [c["name"] for c in complications_monitored_on(entries, occurred, day)]


@pytest.mark.unit
def test_complication_without_a_hold_is_monitored_from_the_day_after_onset_to_discharge() -> None:
    occurred = [_occurrence("plain", 3)]
    assert _names([_PLAIN], occurred, 3) == []  # the onset day's labs were drawn before the onset
    for day in range(4, 30):
        assert _names([_PLAIN], occurred, day) == ["plain"]


@pytest.mark.unit
def test_complication_that_has_not_occurred_or_names_no_labs_is_not_monitored() -> None:
    assert _names([_PLAIN, _UNMONITORED], [], 5) == []
    assert _names([_PLAIN, _UNMONITORED], [_occurrence("unmonitored", 1)], 5) == []
    assert _names([_PLAIN], ["plain"], 5) == []  # a legacy record without an onset day


@pytest.mark.unit
def test_monitoring_runs_through_the_recorded_resolution_day_and_not_after() -> None:
    occurred = [{**_occurrence("plain", 2), "resolution_day": 6, "duration_days": 4}]
    assert [d for d in range(0, 12) if _names([_PLAIN], occurred, d)] == [3, 4, 5, 6]


@pytest.mark.unit
def test_monitored_entries_keep_the_protocol_order() -> None:
    occurred = [_occurrence("plain", 1), _occurrence("course", 1)]
    assert _names([_COURSE, _PLAIN], occurred, 2) == ["course", "plain"]


@pytest.mark.unit
def test_a_declared_course_is_resolved_on_the_first_morning_it_is_not_held() -> None:
    occurred = [_occurrence("course", 2)]
    record_complication_resolutions(occurred, [_COURSE], {("course", "coagulation_status")}, 3)
    assert "resolution_day" not in occurred[0]
    record_complication_resolutions(occurred, [_COURSE], set(), 7)
    assert occurred[0]["resolution_day"] == 7
    assert occurred[0]["duration_days"] == 5
    record_complication_resolutions(occurred, [_COURSE], set(), 8)  # recorded once
    assert occurred[0]["resolution_day"] == 7


@pytest.mark.unit
def test_only_the_declared_course_resolves_a_complication() -> None:
    # The inflammation a complication pushes is its fever, not its course; and a
    # complication without a declared course has no recorded resolution.
    occurred = [_occurrence("plain", 2), _occurrence("course", 2)]
    held = {("course", "coagulation_status"), ("plain", "inflammation_level")}
    record_complication_resolutions(occurred, [_PLAIN, _COURSE], held, 5)
    assert all("resolution_day" not in rec for rec in occurred)
    record_complication_resolutions(occurred, [_PLAIN, _COURSE], set(), 6)
    assert "resolution_day" not in occurred[0]
    assert occurred[1]["resolution_day"] == 6


@pytest.mark.unit
def test_no_resolution_on_or_before_the_onset_day() -> None:
    occurred = [_occurrence("course", 4)]
    record_complication_resolutions(occurred, [_COURSE], set(), 4)
    assert "resolution_day" not in occurred[0]
