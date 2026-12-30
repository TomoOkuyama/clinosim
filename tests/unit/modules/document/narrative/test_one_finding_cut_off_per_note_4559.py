"""Issue #4559: one fever cut-off and one low-SpO2 cut-off within a note.

Every reader of a note judges the same statement with the same number of
``observation/reference_data/clinical_findings.yaml``: a fever is present at
38.0 °C and left below its exit threshold (37.5 °C) in the progress note's
Subjective ("trending down"), its course item and the ROS pertinent negative;
a low SpO2 is below 94 % in the exam, the course item, the Subjective and the
outpatient Assessment ("hypoxemia"), and recovered at its exit threshold."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.document.narrative._progress_exam import is_in_exit_band, period_states
from clinosim.modules.document.narrative._ros_contradictions import is_fever_present
from clinosim.modules.document.narrative._visit_reason import vital_findings
from clinosim.modules.observation.findings import _load_table, exit_threshold, finding_threshold
from tests.unit.modules.document.narrative.test_finding_thresholds_characterization_4502 import (
    _ADM,
    _ADULT,
    _patient_ctx,
    _subjective,
    _v,
)

pytestmark = pytest.mark.unit


def test_one_finding_per_statement() -> None:
    names = set(_load_table().findings)
    assert not names & {"fever_unresolved", "spo2_desaturation", "hypoxemia"}
    assert finding_threshold("fever") == 38.0
    assert exit_threshold("fever") == 37.5
    assert finding_threshold("low_spo2") == 94
    assert exit_threshold("low_spo2") == 95  # recovered above it, as the course's exit band


@pytest.mark.parametrize("t, left", [(37.4, True), (37.5, False)])
def test_subjective_and_course_leave_a_fever_at_one_value(t: float, left: bool) -> None:
    text = _subjective([_v(1, 8, temperature_celsius=38.5), _v(2, 8, temperature_celsius=t)])
    assert ("Fever trending down" in text) is left
    ctx = _patient_ctx(_ADULT)
    # Not yet clear of the fever (the course's borderline band) exactly when
    # the Subjective does not call it trending down.
    assert is_in_exit_band(ctx, {"temperature_celsius": t}, "temperature_celsius", "high", _ADM) is not left


@pytest.mark.parametrize("t, present", [(37.4, False), (37.5, True)])
def test_pertinent_negative_uses_the_same_value(t: float, present: bool) -> None:
    assert is_fever_present(SimpleNamespace(vitals=[{"temperature_celsius": t}])) is present


@pytest.mark.parametrize("s, low", [(93.9, True), (94, False)])
def test_subjective_and_exam_judge_spo2_at_one_value(s: float, low: bool) -> None:
    text = _subjective([_v(1, 8, spo2=97), _v(2, 8, spo2=s)])
    assert (f"SpO2 {s:.0f}%" in text) is low
    ctx = _patient_ctx(_ADULT)
    assert ("low" in period_states(ctx, [_v(1, 8, spo2=s)])["spo2"]) is low


@pytest.mark.parametrize("s, recovered", [(94, False), (95, False), (95.1, True)])
def test_subjective_recovers_spo2_where_the_course_leaves_it(s: float, recovered: bool) -> None:
    text = _subjective([_v(1, 8, spo2=91), _v(2, 8, spo2=s)])
    assert ("SpO2 recovering" in text) is recovered
    ctx = _patient_ctx(_ADULT)
    assert is_in_exit_band(ctx, {"spo2": s}, "spo2", "low", _ADM) is not recovered


@pytest.mark.parametrize("s, hypoxemia", [(93.9, True), (94.0, False), (94.6, False)])
def test_outpatient_hypoxemia_is_the_low_spo2_finding(s: float, hypoxemia: bool) -> None:
    ctx = SimpleNamespace(target_lang="en", patient=None, visit_condition_id="", encounter=None, diagnoses=[])
    items = vital_findings(ctx, None, None, s, False)
    assert any("Hypoxemia" in a for a, _p in items) is hypoxemia
