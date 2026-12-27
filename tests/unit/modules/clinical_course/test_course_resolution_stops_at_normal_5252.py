"""The authored course does not resolve a toward-zero axis past normal (Issue #5252)."""

from __future__ import annotations

import pytest

from clinosim.modules.clinical_course.engine import clamp_course_resolution, toward_zero_axes
from clinosim.types.clinical import StateChangeDirective


def _directive(**changes: float) -> StateChangeDirective:
    return StateChangeDirective(source="course", changes=dict(changes))


@pytest.mark.unit
def test_the_axes_are_the_signed_ones():
    assert toward_zero_axes() == {"volume_status", "ph_status", "glucose_status"}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("onset", "current", "delta", "expected"),
    [
        (0.3, 0.05, -0.08, -0.05),  # diuresis stops at normal
        (0.3, 0.0, -0.08, 0.0),  # and gives nothing more once there
        (0.3, 0.2, -0.08, -0.08),  # while the overload lasts it applies in full
        (0.3, 0.2, 0.05, 0.05),  # a deterioration applies in full
        (-0.6, -0.02, 0.08, 0.02),  # the same from the other side
        (-0.6, -0.5, 0.08, 0.08),
        (0.0, -0.2, -0.08, -0.08),  # a disturbance that began after the admission is not a resolution
    ],
)
def test_a_resolution_stops_at_zero(onset: float, current: float, delta: float, expected: float):
    out = clamp_course_resolution(_directive(volume_status=delta), {"volume_status": onset}, {"volume_status": current})
    assert out.changes["volume_status"] == pytest.approx(expected)


@pytest.mark.unit
def test_other_axes_pass_through():
    out = clamp_course_resolution(_directive(inflammation_level=-0.2), {"volume_status": 0.3}, {"volume_status": 0.0})
    assert out.changes == {"inflammation_level": -0.2}
