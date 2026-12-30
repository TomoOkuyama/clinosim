"""The transition classifier of the notes (Issue #4503): one ``Transition``
vocabulary, four named rules each reproducing its caller's decision, and a
guard that the course words are written as string literals only in
``_state_change.py`` (phrase keys and label tables are data)."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from clinosim.modules.document.narrative import _progress_course, _progress_symptoms, lab_timeseries
from clinosim.modules.document.narrative._state_change import (
    FindingCourseRule,
    LabMeaningfulChangeRule,
    LabReading,
    LabValue,
    RespiratoryPeriod,
    Transition,
    classify_transition,
)

pytestmark = pytest.mark.unit

_NARRATIVE = Path(__file__).resolve().parents[5] / "clinosim" / "modules" / "document" / "narrative"


@dataclass
class _Period:
    present: list[bool]
    near: list[bool] = field(default_factory=list)
    sustained_present: list[bool] = field(default_factory=list)
    sustained_near: list[bool] = field(default_factory=list)


_RULE = FindingCourseRule(resolved_min_readings=2)


@pytest.mark.parametrize(
    ("prev", "cur", "expected"),
    [
        (_Period([True]), _Period([]), Transition.UNKNOWN),
        (_Period([False], [False]), _Period([True]), Transition.NEW),
        (_Period([], []), _Period([True]), Transition.UNOBSERVED_BEFORE),
        (_Period([True]), _Period([True]), Transition.PERSISTING),
        (_Period([False], [True]), _Period([True]), Transition.PERSISTING),
        (_Period([True]), _Period([False, False], [False, True], [False, False], [False, True]), Transition.BORDERLINE),
        (_Period([True]), _Period([False, False], [False, False], [False, False], [False, False]), Transition.RESOLVED),
        (_Period([True]), _Period([False], [False], [False], [False]), Transition.IMPROVING),
        (_Period([True]), _Period([True, False], [False, False], [True, False], [False, False]), Transition.IMPROVING),
        (_Period([True]), _Period([False, False], [True, False], [False, False], [True, False]), Transition.IMPROVING),
        (_Period([False]), _Period([False]), Transition.ABSENT),
    ],
)
def test_finding_course_rule(prev: _Period, cur: _Period, expected: Transition) -> None:
    assert classify_transition(prev, cur, _RULE) is expected


def test_finding_course_rule_reads_the_sustained_window_only_for_resolution() -> None:
    # Absent over the sustained window (the earlier present reading lies outside it).
    cur = _Period([True, False, False], [False, False, False], [False, False], [False, False])
    assert classify_transition(_Period([True]), cur, _RULE) is Transition.RESOLVED
    assert classify_transition(_Period([True]), cur, FindingCourseRule(resolved_min_readings=3)) is Transition.IMPROVING


@pytest.mark.parametrize(
    ("prev", "cur", "expected"),
    [
        (LabReading("H", 10.0), LabReading("", 5.0), Transition.IMPROVING),
        (LabReading("", 5.0), LabReading("H", 10.0), Transition.WORSENING),
        (LabReading("H", 10.0), LabReading("H", 11.0), Transition.STABLE),
        (LabReading("L", 2.0), LabReading("L", 2.5), Transition.IMPROVING),
        (LabReading("", 2.0), LabReading("H", 1.6), Transition.IMPROVING),
        (LabReading("", 5.0), LabReading("", 7.0), Transition.STABLE),
    ],
)
def test_lab_flag_trend_rule(prev: LabReading, cur: LabReading, expected: Transition) -> None:
    assert classify_transition(prev, cur, lab_timeseries.LAB_FLAG_TREND) is expected


def test_lab_flag_trend_rule_takes_its_band_and_flags_from_lab_timeseries() -> None:
    rule = lab_timeseries.LAB_FLAG_TREND
    assert rule.stable_relative_delta == lab_timeseries._STABLE_RELATIVE_DELTA
    assert rule.flag_severity is lab_timeseries._FLAG_SEVERITY


def test_lab_meaningful_change_rule_is_the_yaml() -> None:
    yaml_rules = _progress_course.load_progress_course_rules().lab_course
    rule = _progress_course.lab_change_rule()
    assert rule.min_relative_change == yaml_rules.min_relative_change
    assert rule.min_absolute_change == {k: (v.value, v.unit) for k, v in yaml_rules.min_absolute_change.items()}


@pytest.mark.parametrize(
    ("prev", "cur", "expected"),
    [
        (LabValue("Creatinine", "mg/dL", 1.0), LabValue("Creatinine", "mg/dL", 1.2), Transition.CHANGED),
        (LabValue("Creatinine", "mg/dL", 2.0), LabValue("Creatinine", "mg/dL", 2.2), Transition.STABLE),
        (LabValue("Creatinine", "mg/dL", 2.0), LabValue("Creatinine", "mg/dL", 2.3), Transition.CHANGED),
        (LabValue("Creatinine", "umol/L", 2.0), LabValue("Creatinine", "umol/L", 2.3), Transition.STABLE),
        (LabValue("CRP", "mg/dL", 0.0), LabValue("CRP", "mg/dL", 1.0), Transition.STABLE),
        (LabValue("CRP", "mg/dL", "n/a"), LabValue("CRP", "mg/dL", 1.0), Transition.STABLE),
    ],
)
def test_lab_meaningful_change_rule(prev: LabValue, cur: LabValue, expected: Transition) -> None:
    rule = LabMeaningfulChangeRule(min_relative_change=0.2, min_absolute_change={"Creatinine": (0.3, "mg/dL")})
    assert classify_transition(prev, cur, rule) is expected


@pytest.mark.parametrize(
    ("prev", "cur", "expected"),
    [
        (
            RespiratoryPeriod({"respiratory_rate": 28}, True),
            RespiratoryPeriod({"respiratory_rate": 25}, True),
            "improving",
        ),
        (
            RespiratoryPeriod({"respiratory_rate": 24}, True),
            RespiratoryPeriod({"respiratory_rate": 26}, True),
            "persisting",
        ),
        (RespiratoryPeriod({"spo2": 92.0}, False), RespiratoryPeriod({"spo2": 90.0}, False), "worsening"),
        (RespiratoryPeriod({}, True), RespiratoryPeriod({}, False), "improving"),
        (RespiratoryPeriod({}, False), RespiratoryPeriod({}, True), "worsening"),
    ],
)
def test_respiratory_direction_rule(prev: RespiratoryPeriod, cur: RespiratoryPeriod, expected: str) -> None:
    assert classify_transition(prev, cur, _progress_symptoms._direction_rule()) == expected


def test_a_transition_is_its_word() -> None:
    assert Transition.IMPROVING == "improving" and f"{Transition.WORSENING}" == "worsening"
    assert {"stable": 1}[Transition.STABLE] == 1


# ---------------------------------------------------------------------------
# Guard: the course words are literals only in _state_change.py
# ---------------------------------------------------------------------------

# Words that name a course in the narrative package and nothing else there.
_COURSE_WORDS = {"improving", "worsening", "resolved", "persisting", "stable", "borderline", "unobserved_before"}
# Words that are also used with other meanings elsewhere in the package
# ("unknown" sex, a "new" nursing key): guarded in the files of the four rules
# and the readers of their result.
_SHARED_WORDS = {"new", "absent", "unknown", "initial"}
_RULE_FILES = (
    "_progress_state.py",
    "_progress_symptoms.py",
    "_progress_exam.py",
    "_progress_course.py",
    "lab_timeseries.py",
    "_replacement_renderers.py",
)


def _literals(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
    ]


def test_course_words_are_literals_only_in_state_change() -> None:
    found = [
        f"{path.relative_to(_NARRATIVE)}:{line}: {value}"
        for path in sorted(_NARRATIVE.rglob("*.py"))
        if path.name != "_state_change.py"
        for line, value in _literals(path)
        if value in _COURSE_WORDS or (path.name in _RULE_FILES and value in _SHARED_WORDS)
    ]
    assert found == []


def test_every_course_word_is_a_transition() -> None:
    assert _COURSE_WORDS | _SHARED_WORDS <= {t.value for t in Transition}
