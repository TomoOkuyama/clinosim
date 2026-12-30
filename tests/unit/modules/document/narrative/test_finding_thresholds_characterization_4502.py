"""Characterization of every reader of a vital-sign finding threshold (Issue
#4502).

The readers moved their cut-offs to one table
(``observation/reference_data/clinical_findings.yaml``). These grids pin
each reader's result on both sides of each threshold, at the threshold, for
an adult and a child, as it was before the move; the expected values are
written out here from the numbers the readers used, so a change of a number
or of a reader's inclusive / strict convention fails here.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.document.narrative._nursing_shift_items import ShiftData, _item_desaturation, _item_fever
from clinosim.modules.document.narrative._progress_exam import is_in_exit_band, period_states
from clinosim.modules.document.narrative._ros_contradictions import is_fever_present
from clinosim.modules.document.narrative._visit_reason import vital_findings
from clinosim.modules.document.narrative.renderers._composers import (
    compose_progress_subjective_from_state,
    compose_today_vitals_line,
)
from clinosim.modules.document.narrative.renderers.section_builders.outpatient_soap import _is_tachycardic
from clinosim.modules.observation.pediatric_ranges import age_in_completed_months, pediatric_vital_range
from tests.unit.modules.document.narrative.test_progress_exam_course_3235_3247 import _ADM, _ctx, _v

pytestmark = pytest.mark.unit

_ADULT = "1950-01-01"
_CHILD = "2021-03-01"  # 62 months old at admission: a banded child, not a newborn


def _child_band(vital: str):
    band = pediatric_vital_range(vital, age_in_completed_months(_CHILD, _ADM))
    assert band is not None
    return band


def _patient_ctx(dob: str, vitals: list[dict] | None = None, disease_id: str = "sepsis", lang: str = "en"):
    ctx = _ctx(vitals or [], day=1, lang=lang)
    ctx.patient = {"date_of_birth": dob}
    ctx.disease_protocol = SimpleNamespace(disease_id=disease_id)
    return ctx


def _state(dob: str, vital: str, value: float, disease_id: str = "sepsis") -> set[str]:
    ctx = _patient_ctx(dob, disease_id=disease_id)
    return period_states(ctx, [_v(1, 8, **{vital: value})])[vital]


def _expect(value: float, low: float | None, high: float | None, high_inclusive: bool = False) -> set[str]:
    out = set()
    if low is not None and value < low:
        out.add("low")
    if high is not None and (value >= high if high_inclusive else value > high):
        out.add("high")
    return out or {"normal"}


# --- progress note exam / course: period_states (progress_exam.yaml limits) ---

_ADULT_GRID = [
    ("temperature_celsius", [37.9, 38.0, 38.1], None, 38.0, True),
    ("heart_rate", [59, 60, 61, 99, 100, 101], 60, 100, False),
    ("respiratory_rate", [11, 12, 13, 19, 20, 21], 12, 20, False),
    ("spo2", [93, 94, 95], 94, None, False),
    ("systolic_bp", [89, 90, 91], 90, None, False),
    ("pain_score", [3, 4], None, 3, False),
]


@pytest.mark.parametrize("vital, values, low, high, inclusive", _ADULT_GRID)
def test_progress_period_state_adult(vital: str, values: list[float], low, high, inclusive: bool) -> None:
    for value in values:
        assert _state(_ADULT, vital, value) == _expect(value, low, high, inclusive), (vital, value)


@pytest.mark.parametrize("value", [87, 88, 89, 93])
def test_progress_period_state_copd_spo2_floor(value: float) -> None:
    assert _state(_ADULT, "spo2", value, "copd_exacerbation") == _expect(value, 88, None)


@pytest.mark.parametrize("vital", ["heart_rate", "respiratory_rate", "systolic_bp"])
def test_progress_period_state_child(vital: str) -> None:
    band = _child_band(vital)
    # Systolic pressure: the low limit of a child is the band's critical_low
    # (a reading is low below critical_low + 1); the band's high applies too.
    low = band.critical_low + 1 if vital == "systolic_bp" else band.low
    for value in (low - 1, low, low + 1, band.high - 1, band.high, band.high + 1):
        assert _state(_CHILD, vital, value) == _expect(value, low, band.high), (vital, value)


def test_progress_period_state_child_temperature_and_spo2_use_adult_limits() -> None:
    assert _state(_CHILD, "temperature_celsius", 38.0) == {"high"}
    assert _state(_CHILD, "temperature_celsius", 37.9) == {"normal"}
    assert _state(_CHILD, "spo2", 93) == {"low"}
    assert _state(_CHILD, "spo2", 94) == {"normal"}


# --- exit band (hysteresis of the course statements) ---

_EXIT_GRID = [
    # Issue #4559: the fever's exit margin is 0.5 (exit 37.5 °C).
    ("temperature_celsius", "high", [37.4, 37.5, 37.6, 37.7, 37.9, 38.0], None, 38.0, 0.5),
    ("heart_rate", "high", [94, 95, 96, 100, 101], 60, 100, 5),
    ("heart_rate", "low", [59, 60, 64, 65, 66], 60, 100, 5),
    ("respiratory_rate", "high", [17, 18, 19, 20, 21], 12, 20, 2),
    ("respiratory_rate", "low", [11, 12, 14, 15], 12, 20, 2),
    ("spo2", "low", [93, 94, 95, 96], 94, None, 1),
    ("spo2", "high", [99, 100], 94, None, 1),
    ("systolic_bp", "low", [89, 90, 95, 96], 90, None, 5),
    ("pain_score", "high", [2, 3, 4], None, 3, None),
]


def _expect_exit(value: float, state: str, low, high, margin, inclusive: bool) -> bool:
    if margin is None or _expect(value, low, high, inclusive) != {"normal"}:
        return False
    if state == "high":
        return high is not None and value >= high - margin
    return low is not None and value <= low + margin


@pytest.mark.parametrize("vital, state, values, low, high, margin", _EXIT_GRID)
def test_progress_exit_band_adult(vital: str, state: str, values: list[float], low, high, margin) -> None:
    ctx = _patient_ctx(_ADULT)
    inclusive = vital == "temperature_celsius"
    for value in values:
        got = is_in_exit_band(ctx, _v(1, 8, **{vital: value}), vital, state, _ADM)
        assert got is _expect_exit(value, state, low, high, margin, inclusive), (vital, state, value)


def test_progress_exit_band_copd_and_child() -> None:
    copd = _patient_ctx(_ADULT, disease_id="copd_exacerbation")
    assert [is_in_exit_band(copd, _v(1, 8, spo2=x), "spo2", "low", _ADM) for x in (87, 88, 89, 90)] == [
        False,
        True,
        True,
        False,
    ]
    child = _patient_ctx(_CHILD)
    band = _child_band("heart_rate")
    got = [
        is_in_exit_band(child, _v(1, 8, heart_rate=x), "heart_rate", "high", _ADM) for x in (band.high - 6, band.high)
    ]
    assert got == [False, True]


# --- Objective extremes (progress_vitals.yaml extremes) ---

_NORMAL = {"temperature_celsius": 36.8, "heart_rate": 80, "respiratory_rate": 16, "systolic_bp": 120, "spo2": 98}


def _extreme_shown(dob: str, vital: str, value: float, latest: float | None = None) -> bool:
    now = _NORMAL[vital] if latest is None else latest
    with_extreme = compose_today_vitals_line(_patient_ctx(dob, [_v(1, 2, **{vital: value}), _v(1, 8, **{vital: now})]))
    plain = compose_today_vitals_line(_patient_ctx(dob, [_v(1, 2, **{vital: now}), _v(1, 8, **{vital: now})]))
    return with_extreme != plain


_EXTREME_GRID = [
    ("temperature_celsius", {37.9: False, 38.0: True, 38.1: True, 34.0: False}),
    ("heart_rate", {59: True, 60: False, 100: False, 101: True}),
    ("respiratory_rate", {11: False, 20: False, 21: True}),
    ("systolic_bp", {89: True, 90: False, 200: False}),
    ("spo2", {93: True, 94: False}),
]


@pytest.mark.parametrize("vital, cases", _EXTREME_GRID)
def test_progress_objective_extremes_adult(vital: str, cases: dict[float, bool]) -> None:
    for value, shown in cases.items():
        assert _extreme_shown(_ADULT, vital, value) is shown, (vital, value)


def test_progress_objective_extremes_child() -> None:
    hr, sbp = _child_band("heart_rate"), _child_band("systolic_bp")
    assert _extreme_shown(_CHILD, "heart_rate", hr.high, hr.median) is False
    assert _extreme_shown(_CHILD, "heart_rate", hr.high + 1, hr.median) is True
    assert _extreme_shown(_CHILD, "heart_rate", hr.low - 1, hr.median) is True
    assert _extreme_shown(_CHILD, "systolic_bp", sbp.critical_low + 1, sbp.median) is False
    assert _extreme_shown(_CHILD, "systolic_bp", sbp.critical_low, sbp.median) is True
    # The COPD floor does not apply to the printed extremes.
    copd = [_v(1, 2, spo2=90), _v(1, 8, spo2=98)]
    plain = [_v(1, 2, spo2=98), _v(1, 8, spo2=98)]
    ctx_x, ctx_p = (_patient_ctx(_ADULT, v, "copd_exacerbation") for v in (copd, plain))
    assert compose_today_vitals_line(ctx_x) != compose_today_vitals_line(ctx_p)


# --- Subjective trend (progress_vitals.yaml trend) ---


def _subjective(vitals: list[dict], disease_id: str = "sepsis") -> str:
    ctx = _ctx(vitals, day=2, lang="en")
    ctx.disease_protocol = SimpleNamespace(disease_id=disease_id)
    return compose_progress_subjective_from_state(ctx)


@pytest.mark.parametrize("t, fever", [(37.9, False), (38.0, True), (38.1, True)])
def test_subjective_fever(t: float, fever: bool) -> None:
    text = _subjective([_v(1, 8, temperature_celsius=36.8), _v(2, 8, temperature_celsius=t)])
    assert ("New-onset fever" in text) is fever


def test_subjective_fever_peak_resolved_below_fever() -> None:
    text = _subjective([_v(2, 2, temperature_celsius=38.0), _v(2, 8, temperature_celsius=37.9)])
    assert "below the fever threshold" in text


@pytest.mark.parametrize("t, hypothermia", [(34.9, True), (35.0, False)])
def test_subjective_hypothermia(t: float, hypothermia: bool) -> None:
    text = _subjective([_v(1, 8, temperature_celsius=36.8), _v(2, 8, temperature_celsius=t)])
    assert ("Hypothermia" in text) is hypothermia


@pytest.mark.parametrize("prev, t, resolving", [(38.0, 37.4, True), (38.0, 37.5, False), (37.9, 37.0, False)])
def test_subjective_fever_resolving(prev: float, t: float, resolving: bool) -> None:
    text = _subjective([_v(1, 8, temperature_celsius=prev), _v(2, 8, temperature_celsius=t)])
    assert ("Fever trending down" in text) is resolving


# Issue #4559: the Subjective judges SpO2 by the low_spo2 finding (below 94 %),
# recovered above its exit threshold (95 %), as the course item does.
@pytest.mark.parametrize("s, desat", [(93, True), (94, False)])
def test_subjective_spo2_desaturation(s: float, desat: bool) -> None:
    text = _subjective([_v(1, 8, spo2=97), _v(2, 8, spo2=s)])
    assert (f"SpO2 {s:.0f}%" in text) is desat


@pytest.mark.parametrize("s, recovering", [(95, False), (96, True)])
def test_subjective_spo2_recovering(s: float, recovering: bool) -> None:
    text = _subjective([_v(1, 8, spo2=91), _v(2, 8, spo2=s)])
    assert ("SpO2 recovering" in text) is recovering


@pytest.mark.parametrize("s, desat", [(87, True), (88, False)])
def test_subjective_spo2_desaturation_copd_floor(s: float, desat: bool) -> None:
    text = _subjective([_v(1, 8, spo2=97), _v(2, 8, spo2=s)], "copd_exacerbation")
    assert (f"SpO2 {s:.0f}%" in text) is desat


# --- nursing shift note items ---


def _shift(vitals: list[dict], disease_id: str = "sepsis") -> ShiftData:
    ctx = _patient_ctx(_ADULT, vitals, disease_id)
    window = (datetime(2026, 5, 2, 0, 0), datetime(2026, 5, 2, 16, 0))
    return ShiftData(ctx=ctx, lang="en", readings=vitals, prior=None, window=window)


@pytest.mark.parametrize("t, fever", [(37.9, False), (38.0, True)])
def test_nursing_fever_item(t: float, fever: bool) -> None:
    assert (_item_fever(_shift([_v(1, 8, temperature_celsius=t)])) is not None) is fever


@pytest.mark.parametrize(
    "s, low, disease",
    [(93, True, "sepsis"), (94, False, "sepsis"), (87, True, "copd_exacerbation"), (88, False, "copd_exacerbation")],
)
def test_nursing_desaturation_item(s: float, low: bool, disease: str) -> None:
    assert (_item_desaturation(_shift([_v(1, 8, spo2=s)], disease)) is not None) is low


# --- ROS pertinent negatives: fever present on arrival ---


@pytest.mark.parametrize("t, present", [(37.4, False), (37.5, True), (38.0, True)])
def test_ros_fever_present(t: float, present: bool) -> None:
    assert is_fever_present(SimpleNamespace(vitals=[{"temperature_celsius": t}])) is present


# --- outpatient SOAP: tachycardia, fever, hypoxemia ---


def test_outpatient_tachycardia_adult_and_child() -> None:
    ctx = _patient_ctx(_ADULT)
    reading = {"recorded_datetime": _ADM.isoformat()}
    adult, child = {"date_of_birth": _ADULT}, {"date_of_birth": _CHILD}
    assert not _is_tachycardic(100, adult, reading, ctx)
    assert _is_tachycardic(101, adult, reading, ctx)
    high = _child_band("heart_rate").high
    assert not _is_tachycardic(high, child, reading, ctx)
    assert _is_tachycardic(high + 1, child, reading, ctx)


def _visit_items(temp: float | None, spo2: float | None) -> list[tuple[str, str]]:
    ctx = SimpleNamespace(target_lang="en", patient=None, visit_condition_id="", encounter=None, diagnoses=[])
    return vital_findings(ctx, None, temp, spo2, False)


@pytest.mark.parametrize("t, items", [(37.9, 0), (38.0, 1)])
def test_outpatient_fever(t: float, items: int) -> None:
    assert len(_visit_items(t, None)) == items


def test_outpatient_hypoxemia() -> None:
    # Issue #4559: hypoxemia is the low_spo2 finding (below 94 %).
    assert _visit_items(None, 94) == []
    mild, severe = _visit_items(None, 93), _visit_items(None, 89)
    assert len(mild) == 1 and len(severe) == 1
    # 90 is still the mild wording; 89 is the severe one.
    assert _visit_items(None, 90)[0][0].replace("90", "93") == mild[0][0]
    assert severe[0][0].replace("89", "94") != mild[0][0]
