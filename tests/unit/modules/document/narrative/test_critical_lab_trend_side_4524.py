"""Issue #4524: the direction of a flagged lab follows the side of its abnormality.

The observation engine flags a panic value ``critical`` on either side of the
range (``panic_thresholds`` of ``observation/reference_data/lab_constants.yaml``):
K below 2.5 or at least 6.5 mmol/L, Hb below 7.0 g/dL, and so on. A low-side
value that falls further is worsening and one that rises toward the range is
improving; a high-side value the reverse. The side of a ``critical`` / ``!``
result is read from its value against the panic thresholds that set the flag,
never from the flag string alone. The Issue #4280 rule (compare within today's
range) applies to the hemolysed-specimen flags ``H*`` / ``L*`` as it does to
``H`` / ``L``.
"""

from __future__ import annotations

import pytest

from clinosim.modules.document.narrative import lab_timeseries
from clinosim.modules.document.narrative._progress_course import lab_course_lines
from clinosim.modules.document.narrative._state_change import LabReading, Transition, classify_transition
from clinosim.modules.document.narrative.lab_timeseries import lab_trend
from tests.unit.modules.document.narrative.test_lab_draws_and_course_3457 import ADMIT, _ctx, _lab

pytestmark = pytest.mark.unit

_DAY0 = "2026-04-13T09:00:00"
_DAY1 = "2026-04-14T07:00:00"


def _direction(name: str, unit: str, prior: tuple[float, str], current: tuple[float, str]) -> str:
    labs = [_lab(name, prior[0], prior[1], _DAY0, unit), _lab(name, current[0], current[1], _DAY1, unit)]
    (entry,) = lab_trend(labs, ADMIT, 1)
    return entry["direction"]


@pytest.mark.parametrize(
    ("name", "unit", "prior", "current", "expected"),
    [
        # Low side: a falling critical low is worsening, a rising one improving.
        ("K", "mmol/L", (2.4, "critical"), (2.0, "critical"), "worsening"),
        ("K", "mmol/L", (2.0, "critical"), (2.4, "critical"), "improving"),
        ("K", "mmol/L", (2.0, "critical"), (2.6, "L"), "improving"),
        ("K", "mmol/L", (2.4, "!"), (2.0, "!"), "worsening"),
        # Issue #4558: moves large enough to be a meaningful change (relative 0.2).
        ("Hb", "g/dL", (6.5, "critical"), (5.0, "critical"), "worsening"),
        ("Na", "mmol/L", (118.0, "critical"), (104.0, "critical"), "worsening"),
        ("Glucose", "mg/dL", (38.0, "critical"), (30.0, "critical"), "worsening"),
        # High side: unchanged.
        ("K", "mmol/L", (6.8, "critical"), (7.6, "critical"), "worsening"),
        ("K", "mmol/L", (7.6, "critical"), (6.8, "critical"), "improving"),
        ("Glucose", "mg/dL", (700.0, "critical"), (540.0, "critical"), "improving"),
        # A critical high that became a critical low: the current side decides.
        ("K", "mmol/L", (7.0, "critical"), (2.0, "critical"), "worsening"),
    ],
)
def test_a_critical_lab_moves_by_the_side_of_its_value(name, unit, prior, current, expected) -> None:
    assert _direction(name, unit, prior, current) == expected


@pytest.mark.parametrize(
    ("lang", "expected"),
    [("en", "Key labs worsening (K 2.4 → 2.0 mmol/L)."), ("ja", "主要検査は増悪 (K 2.4 → 2.0 mmol/L)。")],
)
def test_course_line_names_a_falling_critical_low_potassium_worsening(lang: str, expected: str) -> None:
    labs = [_lab("K", 2.4, "critical", _DAY0, "mmol/L"), _lab("K", 2.0, "critical", _DAY1, "mmol/L")]
    assert lab_course_lines(_ctx(labs, ["K"], day=1, lang=lang), None) == [expected]


def test_rule_reads_the_side_of_a_panic_flag_from_the_reading() -> None:
    rule = lab_timeseries.LAB_FLAG_TREND
    low = (LabReading("critical", 2.4, "low"), LabReading("critical", 2.0, "low"))
    high = (LabReading("critical", 7.0, "high"), LabReading("critical", 6.0, "high"))
    assert classify_transition(*low, rule) is Transition.WORSENING
    assert classify_transition(*high, rule) is Transition.IMPROVING


def test_a_panic_flag_without_a_side_states_no_direction() -> None:
    # The flag string alone does not say which side the value is on.
    prev, cur = LabReading("critical", 20.0), LabReading("critical", 15.0)
    assert classify_transition(prev, cur, lab_timeseries.LAB_FLAG_TREND) is Transition.STABLE


@pytest.mark.parametrize(
    ("prior", "current", "expected"),
    [
        # Issue #4280 range rule for the hemolysed-specimen flags: H* now and
        # lower (L* now and higher) was out of today's range on the same side
        # before, so the less severe previous flag counts as equal.
        ((2.0, ""), (1.6, "H*"), "improving"),
        ((1.2, "H"), (1.5, "L*"), "improving"),
        # A value that rose into a new H*, or fell into a new L*, is still worsening.
        ((1.0, ""), (1.6, "H*"), "worsening"),
        ((2.4, ""), (1.6, "L*"), "worsening"),
    ],
)
def test_range_rule_applies_to_hemolysed_flags(prior, current, expected) -> None:
    assert _direction("PT_INR", "{INR}", prior, current) == expected
