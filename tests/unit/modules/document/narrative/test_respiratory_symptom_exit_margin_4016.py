"""Issue #4016: the Subjective respiratory line decides new / resolved with the
same entry limit and exit margin as the Objective's findings (``finding_states``,
``progress_exam.yaml`` ``limits``), so the two sections of one note agree: a
respiratory rate or SpO2 hovering at its limit is never "new" one day and
"resolved" the next."""

from __future__ import annotations

import pytest

from clinosim.locale.i18n import t
from clinosim.modules.document.narrative._progress_state import finding_states
from clinosim.modules.document.narrative._progress_symptoms import respiratory_symptom_line
from tests.unit.modules.document.narrative.test_progress_exam_course_3235_3247 import _ctx, _v

pytestmark = pytest.mark.unit

_ITEMS = (("respiratory_rate", "high"), ("spo2", "low"), ("on_oxygen", "high"))


def _line(prev_fields: dict, now_fields: dict, *, extra_now: bool = False, lang: str = "en") -> tuple[str, dict]:
    prev = [_v(1, 8, **prev_fields)]
    cur = [_v(2, 8, **now_fields)]
    if extra_now:
        cur = [_v(2, 2, **now_fields), *cur]
    ctx = _ctx(prev + cur, day=2, lang=lang)
    ctx.disease_protocol.disease_id = "bacterial_pneumonia"
    return respiratory_symptom_line(ctx, cur, prev), finding_states(ctx, cur, prev)


@pytest.mark.parametrize("vital", ["respiratory_rate", "spo2"])
def test_a_value_hovering_at_the_limit_is_never_new_or_resolved(vital: str) -> None:
    series = [19, 21, 20, 21, 19, 21] if vital == "respiratory_rate" else [94, 93, 94, 95, 93, 94]
    for before, now in zip(series, series[1:], strict=False):
        line, states = _line({vital: before}, {vital: now})
        assert "has worsened" not in line and "now stable" not in line, (vital, before, now, line)
        assert not any(states[item] in {"new", "resolved"} for item in _ITEMS), (before, now, states)


def test_a_respiratory_rate_inside_the_exit_margin_after_tachypnea_states_no_course() -> None:
    # 22 -> 19: below the limit (20) but inside the exit margin (18)
    line, states = _line({"respiratory_rate": 22}, {"respiratory_rate": 19})
    assert states[("respiratory_rate", "high")] == "borderline"
    assert line == t("progress.resp_status_stable", "en", detail=" (RR 22 → 19)")


@pytest.mark.parametrize(
    ("prev", "now"),
    [({"respiratory_rate": 16}, {"respiratory_rate": 26}), ({"spo2": 97.0}, {"spo2": 90.0})],
)
def test_a_real_deterioration_is_still_new(prev: dict, now: dict) -> None:
    line, _ = _line(prev, now)
    assert "has worsened" in line


@pytest.mark.parametrize(
    ("prev", "now"),
    [({"respiratory_rate": 26}, {"respiratory_rate": 16}), ({"spo2": 90.0}, {"spo2": 97.0})],
)
def test_a_real_recovery_is_still_resolved(prev: dict, now: dict) -> None:
    line, states = _line(prev, now, extra_now=True)
    assert "improved since yesterday, now stable" in line
    assert any(states[item] == "resolved" for item in _ITEMS)


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_subjective_and_objective_agree_over_a_grid(lang: str) -> None:
    """The line says new / resolved exactly when ``finding_states`` has an item in that state."""

    def _texts(state: str) -> list[str]:
        return [t(f"progress.resp_{f}_{state}", lang, detail="").rstrip("。.") for f in ("status", "dyspnea")]

    for before in (16, 18, 19, 20, 21, 24):
        for now in (16, 18, 19, 20, 21, 24):
            line, states = _line({"respiratory_rate": before}, {"respiratory_rate": now}, extra_now=True, lang=lang)
            seen = {states[item] for item in _ITEMS}
            assert any(x in line for x in _texts("new")) == ("new" in seen), (before, now, line, states)
            assert any(x in line for x in _texts("resolved")) == (
                seen <= {"resolved", "absent", "unknown"} and "resolved" in seen
            ), (
                before,
                now,
                line,
                states,
            )


# Blood pressure and bradycardia (Issue #4016): bradycardia shares the heart rate's
# margin (its low edge, 60, is left above 65); the systolic pressure got one on the
# same one-line rule after cohort counts showed it flipping.
_NEW_OR_RESOLVED = ("new", "resolved", "新たに", "消失")


def _course(vital: str, before: float, now: float) -> tuple[dict, str]:
    from clinosim.modules.document.narrative._progress_exam import course_line

    prev, cur = [_v(1, 8, **{vital: before})], [_v(2, 2, **{vital: now}), _v(2, 8, **{vital: now})]
    ctx = _ctx(prev + cur, day=2, lang="en")
    return finding_states(ctx, cur, prev), course_line(ctx, cur, prev, "en")


@pytest.mark.parametrize(
    ("vital", "series"),
    [("heart_rate", [58, 62, 59, 63, 60, 64]), ("systolic_bp", [91, 89, 92, 88, 90, 93, 89])],
)
def test_low_blood_pressure_and_bradycardia_hovering_at_the_limit_are_never_new_or_resolved(
    vital: str, series: list[int]
) -> None:
    for before, now in zip(series, series[1:], strict=False):
        _states, line = _course(vital, before, now)
        assert not any(word in line for word in _NEW_OR_RESOLVED), (vital, before, now, line)


@pytest.mark.parametrize(("vital", "before", "now"), [("heart_rate", 72, 52), ("systolic_bp", 110, 80)])
def test_a_real_low_is_still_new(vital: str, before: float, now: float) -> None:
    states, _line = _course(vital, before, now)
    assert states[(vital, "low")] == "new"


@pytest.mark.parametrize(("vital", "before", "now"), [("heart_rate", 52, 72), ("systolic_bp", 80, 110)])
def test_a_real_recovery_from_a_low_is_still_resolved(vital: str, before: float, now: float) -> None:
    states, _line = _course(vital, before, now)
    assert states[(vital, "low")] == "resolved"


def test_the_blood_pressure_exit_margin_is_yaml_data() -> None:
    from clinosim.modules.document.narrative._progress_exam import load_progress_exam_rules
    from clinosim.modules.observation.findings import clinical_finding

    assert (clinical_finding(load_progress_exam_rules().limits["systolic_bp"].finding("low")).exit_margin or 0) > 0
