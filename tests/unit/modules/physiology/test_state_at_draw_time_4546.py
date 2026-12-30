"""A lab or vital sign reads the state at its own time (Issue #4546).

The daily loop applies a whole day of change and then derived every lab and
vital sign of the day from the end-of-day state. Physiology's ``state_at``
blends the states before and after a step; ``state_during_stay`` places a
time on the stay's hospital days (day 0 from the admission, then midnight to
midnight); ``lab_state_lag`` gives CRP its delay behind the inflammation.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta

import pytest

from clinosim.modules.physiology._lab_derivation_thresholds import CRP_STATE_LAG_HOURS
from clinosim.modules.physiology.engine import lab_state_lag, state_at, state_during_stay
from clinosim.types.clinical import PhysiologicalState

pytestmark = pytest.mark.unit

T0 = datetime(2025, 3, 1, 10, 0)


def _pre() -> PhysiologicalState:
    return PhysiologicalState(state_datetime=T0, inflammation_level=0.8, ph_status=-0.6, glycemic_control=0.4)


def _post() -> PhysiologicalState:
    return PhysiologicalState(
        state_datetime=T0 + timedelta(days=1), inflammation_level=0.4, ph_status=-0.2, glycemic_control=0.4
    )


def test_fraction_zero_is_the_state_before_and_one_the_state_after() -> None:
    pre, post = _pre(), _post()
    assert asdict(state_at(pre, post, 0.0)) == asdict(pre)
    assert asdict(state_at(pre, post, 1.0)) == asdict(post)
    # Clamped outside [0, 1].
    assert asdict(state_at(pre, post, -0.5)) == asdict(pre)
    assert asdict(state_at(pre, post, 3.0)) == asdict(post)


def test_a_fraction_inside_the_step_moves_every_variable_linearly() -> None:
    pre, post = _pre(), _post()
    mid = state_at(pre, post, 0.25)
    assert mid.inflammation_level == pytest.approx(0.7)
    assert mid.ph_status == pytest.approx(-0.5)
    assert mid.state_datetime == T0 + timedelta(hours=6)
    # The inputs are not changed and the result is a new object.
    assert pre.inflammation_level == 0.8 and post.inflammation_level == 0.4
    assert mid is not pre and mid is not post


def test_a_variable_unset_on_one_side_keeps_the_state_after() -> None:
    pre, post = _pre(), _post()
    pre.glycemic_control = None
    assert state_at(pre, post, 0.5).glycemic_control == 0.4


def _day_states() -> list[PhysiologicalState]:
    # Admission 10:00 on 1 March; day 0 ends at midnight, day 1 the next midnight.
    return [PhysiologicalState(inflammation_level=v) for v in (0.8, 0.6, 0.2)]


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (T0, 0.8),  # admission: the presenting state
        (T0 - timedelta(hours=3), 0.8),  # before the admission: the admission state
        (T0 + timedelta(hours=7), 0.7),  # 17:00 on day 0: half of the 14 h day
        (datetime(2025, 3, 2, 0, 0), 0.6),  # midnight: the end of day 0
        (datetime(2025, 3, 2, 6, 0), 0.5),  # the 06:00 draw of day 1: a quarter of the day
        (datetime(2025, 3, 5, 6, 0), 0.2),  # after the last day: the last state
    ],
)
def test_a_time_is_placed_on_the_hospital_days(when: datetime, expected: float) -> None:
    assert state_during_stay(_day_states(), T0, when).inflammation_level == pytest.approx(expected)


def test_a_single_state_is_returned_for_any_time() -> None:
    only = PhysiologicalState(inflammation_level=0.3)
    got = state_during_stay([only], T0, T0 + timedelta(days=2))
    assert got.inflammation_level == 0.3 and got is not only


def test_crp_reads_the_state_a_day_before_its_draw_and_other_labs_none() -> None:
    assert lab_state_lag("CRP") == timedelta(hours=CRP_STATE_LAG_HOURS) == timedelta(days=1)
    assert lab_state_lag("WBC") == timedelta(0)
    assert lab_state_lag("HCO3") == timedelta(0)
