"""Characterization of the four rules that choose a note's course word (Issue
#4503), pinned on synthetic previous / current pairs through the public entry
points before the rules move to ``_state_change.py``:

- the progress note's finding course (``finding_states``): unknown / new /
  unobserved_before / persisting / borderline / improving / resolved / absent;
- the lab flag trend (``lab_trend``): improving / worsening / stable / initial;
- the key-lab meaningful change (``lab_course_lines``);
- the respiratory direction of the Subjective's breathing line
  (``respiratory_symptom_line`` when a breathing finding is present in both
  periods).

The expected values were read on the base commit; the refactoring must leave
every case unchanged."""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.modules.document.narrative._progress_course import lab_course_lines
from clinosim.modules.document.narrative._progress_state import finding_states
from clinosim.modules.document.narrative._progress_symptoms import respiratory_symptom_line
from clinosim.modules.document.narrative.lab_timeseries import lab_trend
from tests.unit.modules.document.narrative.test_lab_draws_and_course_3457 import ADMIT, _lab
from tests.unit.modules.document.narrative.test_lab_draws_and_course_3457 import _ctx as _lab_ctx
from tests.unit.modules.document.narrative.test_progress_exam_course_3235_3247 import _ctx, _v

pytestmark = pytest.mark.unit

_FEVER = ("temperature_celsius", "high")
_LOW_SPO2 = ("spo2", "low")

# ---------------------------------------------------------------------------
# Finding course (fever: >= 38.0, exit margin 0.3; low SpO2: < 94, exit margin 1)
# ---------------------------------------------------------------------------

_FINDING_CASES = [
    # (id, item, previous readings, current readings, expected state)
    ("no-current-value", _FEVER, [(1, 8, 37.0)], [(2, 8, None)], "unknown"),
    ("new", _FEVER, [(1, 8, 37.0)], [(2, 8, 38.4)], "new"),
    ("new-at-threshold", _FEVER, [(1, 8, 37.0)], [(2, 8, 38.0)], "new"),
    ("unobserved-before", _FEVER, [(1, 8, None)], [(2, 8, 38.4)], "unobserved_before"),
    ("no-previous-period", _FEVER, [], [(2, 8, 38.4)], "unobserved_before"),
    ("persisting", _FEVER, [(1, 8, 38.5)], [(2, 8, 38.2)], "persisting"),
    ("persisting-after-borderline", _FEVER, [(1, 8, 37.8)], [(2, 8, 38.2)], "persisting"),
    # Issue #4559: the fever's exit band is 37.5-38.0 °C (margin 0.5).
    ("new-after-band-edge-minus", _FEVER, [(1, 8, 37.4)], [(2, 8, 38.2)], "new"),
    ("persisting-at-band-edge", _FEVER, [(1, 8, 37.7)], [(2, 8, 38.2)], "persisting"),
    ("improving-one-reading", _FEVER, [(1, 8, 38.6)], [(2, 8, 37.0)], "improving"),
    ("resolved", _FEVER, [(1, 8, 38.6)], [(2, 2, 37.1), (2, 8, 37.0)], "resolved"),
    ("borderline-last", _FEVER, [(1, 8, 38.6)], [(2, 2, 37.1), (2, 8, 37.8)], "borderline"),
    ("borderline-at-band-edge", _FEVER, [(1, 8, 38.6)], [(2, 2, 37.1), (2, 8, 37.7)], "borderline"),
    ("improving-near-earlier", _FEVER, [(1, 8, 38.6)], [(2, 2, 37.8), (2, 8, 37.0)], "improving"),
    ("improving-present-earlier", _FEVER, [(1, 8, 38.6)], [(2, 2, 38.1), (2, 8, 37.0)], "improving"),
    ("absent", _FEVER, [(1, 8, 37.0)], [(2, 8, 37.0)], "absent"),
    ("absent-no-previous", _FEVER, [], [(2, 8, 37.0)], "absent"),
    ("absent-after-borderline", _FEVER, [(1, 8, 37.9)], [(2, 8, 37.0)], "absent"),
    ("spo2-new", _LOW_SPO2, [(1, 8, 97.0)], [(2, 8, 93.0)], "new"),
    ("spo2-at-threshold-not-low", _LOW_SPO2, [(1, 8, 97.0)], [(2, 8, 94.0)], "absent"),
    ("spo2-persisting-after-band", _LOW_SPO2, [(1, 8, 95.0)], [(2, 8, 93.0)], "persisting"),
    ("spo2-new-above-band", _LOW_SPO2, [(1, 8, 95.5)], [(2, 8, 93.0)], "new"),
    ("spo2-borderline", _LOW_SPO2, [(1, 8, 90.0)], [(2, 2, 97.0), (2, 8, 95.0)], "borderline"),
    ("spo2-resolved", _LOW_SPO2, [(1, 8, 90.0)], [(2, 2, 97.0), (2, 8, 96.0)], "resolved"),
]


def _rows(item: tuple[str, str], spec: list[tuple[int, int, float | None]]) -> list[dict]:
    vital = item[0]
    return [_v(day, hour, **({vital: x} if x is not None else {"heart_rate": 80})) for day, hour, x in spec]


@pytest.mark.parametrize(
    ("item", "before", "now", "expected"),
    [c[1:] for c in _FINDING_CASES],
    ids=[c[0] for c in _FINDING_CASES],
)
def test_finding_course_state(item, before, now, expected) -> None:
    prev, cur = _rows(item, before), _rows(item, now)
    ctx = _ctx(prev + cur, day=2, lang="en")
    assert finding_states(ctx, cur, prev)[item] == expected


@pytest.mark.parametrize(
    ("authored", "expected"),
    [(None, "improving"), (datetime(2026, 5, 3, 9, 0), "resolved")],
)
def test_finding_course_sustained_window(authored, expected) -> None:
    # The 37.8 reading is 25 hours before the authored time: outside the 24-hour window.
    prev = _rows(_FEVER, [(0, 8, 38.6)])
    cur = _rows(_FEVER, [(1, 8, 37.8), (2, 2, 37.1), (2, 8, 37.0)])
    ctx = _ctx(prev + cur, day=2, lang="en")
    ctx.authored_datetime = authored
    assert finding_states(ctx, cur, prev)[_FEVER] == expected


# ---------------------------------------------------------------------------
# Lab flag trend
# ---------------------------------------------------------------------------

_TREND_CASES = [
    # (prior flag, prior value, current flag, current value, expected direction)
    ("H", 10.0, "", 5.0, "improving"),
    ("", 5.0, "H", 10.0, "worsening"),
    ("critical", 20.0, "H", 15.0, "improving"),
    ("H", 10.0, "critical", 20.0, "worsening"),
    ("H", 10.0, "H", 10.5, "stable"),
    ("H", 10.0, "H", 11.0, "stable"),
    # Issue #4558: past the stable band (0.1) but below the meaningful relative
    # change (0.2): no direction; a larger move keeps the side's direction.
    ("H", 10.0, "H", 11.5, "stable"),
    ("H", 10.0, "H", 8.5, "stable"),
    ("H", 10.0, "H", 12.5, "worsening"),
    ("H", 10.0, "H", 7.5, "improving"),
    ("L", 2.0, "L", 2.5, "improving"),
    ("L", 2.0, "L", 1.5, "worsening"),
    ("L*", 2.0, "L*", 2.5, "improving"),
    ("H*", 10.0, "H*", 12.0, "worsening"),
    # Issue #4524: a panic flag takes its side from the value against the panic
    # thresholds; CRP has none, so the flag names no side and no direction.
    ("!", 20.0, "!", 15.0, "stable"),
    ("critical", 20.0, "critical", 25.0, "stable"),
    ("", 5.0, "", 7.0, "stable"),
    ("H", 0.0, "H", 5.0, "stable"),
    ("", 2.0, "H", 1.6, "improving"),
    ("", 2.0, "H", 2.5, "worsening"),
    ("", 2.0, "L", 2.5, "improving"),
    ("", 2.0, "L", 1.5, "worsening"),
    ("X", 10.0, "", 5.0, "improving"),
    ("X", 10.0, "H", 5.0, "improving"),
    ("H", 10.0, "L", 5.0, "worsening"),
]


@pytest.mark.parametrize(("pflag", "pval", "cflag", "cval", "expected"), _TREND_CASES)
def test_lab_flag_trend(pflag, pval, cflag, cval, expected) -> None:
    labs = [_lab("CRP", pval, pflag, "2026-04-13T09:00:00"), _lab("CRP", cval, cflag, "2026-04-14T07:00:00")]
    (entry,) = lab_trend(labs, ADMIT, 1)
    assert entry["direction"] == expected


def test_lab_flag_trend_initial_and_unparseable() -> None:
    (first,) = lab_trend([_lab("CRP", 5.0, "H", "2026-04-14T07:00:00")], ADMIT, 1)
    assert first["direction"] == "initial"
    labs = [_lab("CRP", 5.0, "H", "2026-04-13T09:00:00"), _lab("CRP", "pending", "H", "2026-04-14T07:00:00")]
    (entry,) = lab_trend(labs, ADMIT, 1)
    assert entry["direction"] == "stable"


# ---------------------------------------------------------------------------
# Key-lab meaningful change (relative 0.2; Creatinine 0.3 mg/dL, K 0.3 mmol/L, Na 3 mmol/L)
# ---------------------------------------------------------------------------

_COURSE_CASES = [
    # (id, analyte, unit, prior flag, prior, current flag, current, expected lines)
    ("cr-abs", "Creatinine", "mg/dL", "H", 2.0, "H", 2.3, ["Key labs worsening (creatinine 2.00 → 2.30 mg/dL)."]),
    ("cr-below-abs-and-rel", "Creatinine", "mg/dL", "H", 2.0, "H", 2.25, []),
    ("cr-other-unit", "Creatinine", "umol/L", "H", 200.0, "H", 230.0, []),
    (
        "cr-other-unit-rel",
        "Creatinine",
        "umol/L",
        "H",
        200.0,
        "H",
        250.0,
        ["Key labs worsening (creatinine 200 → 250 umol/L)."],
    ),
    ("crp-rel", "CRP", "mg/dL", "H", 10.0, "H", 7.9, ["Key labs improving (CRP 10 → 7.9 mg/dL)."]),
    ("crp-below-rel", "CRP", "mg/dL", "H", 10.0, "H", 8.1, []),
    ("crp-rel-exact", "CRP", "mg/dL", "H", 10.0, "H", 8.0, ["Key labs improving (CRP 10 → 8 mg/dL)."]),
    ("k-abs", "K", "mmol/L", "", 5.0, "H", 5.3, ["Key labs worsening (K 5.0 → 5.3 mmol/L)."]),
    ("k-below-abs", "K", "mmol/L", "", 5.0, "H", 5.2, []),
    ("na-abs", "Na", "mmol/L", "", 135.0, "L", 132.0, ["Key labs worsening (Na 135 → 132 mmol/L)."]),
    ("na-below-abs", "Na", "mmol/L", "", 135.0, "L", 133.0, []),
    ("from-zero", "CRP", "mg/dL", "", 0.0, "H", 1.0, []),
    ("stable-trend", "K", "mmol/L", "H", 5.6, "H", 6.0, []),
]


@pytest.mark.parametrize(
    ("name", "unit", "pflag", "prior", "cflag", "current", "expected"),
    [c[1:] for c in _COURSE_CASES],
    ids=[c[0] for c in _COURSE_CASES],
)
def test_key_lab_meaningful_change(name, unit, pflag, prior, cflag, current, expected) -> None:
    labs = [
        _lab(name, prior, pflag, "2026-04-13T09:00:00", unit),
        _lab(name, current, cflag, "2026-04-14T07:00:00", unit),
    ]
    assert lab_course_lines(_lab_ctx(labs, [name], day=1), None) == expected


def test_key_lab_unlisted_analyte_is_not_named() -> None:
    labs = [_lab("CRP", 10.0, "H", "2026-04-13T09:00:00", "mg/dL"), _lab("CRP", 5.0, "H", "2026-04-14T07:00:00")]
    assert lab_course_lines(_lab_ctx(labs, ["WBC"], day=1), None) == []


# ---------------------------------------------------------------------------
# Respiratory direction (respiratory rate 3/min, SpO2 2 %, oxygen therapy)
# ---------------------------------------------------------------------------

# The line's opening per direction, English and Japanese (the chief complaint is dyspnea in Japanese only).
_IMPROVING = ("Respiratory status improving since yesterday", "呼吸困難感は前日より軽減")
_WORSE = ("Respiratory status worse than yesterday", "呼吸困難感は前日より増強")
_SAME = ("Respiratory status still impaired, unchanged from yesterday", "呼吸困難感は前日と同程度に持続")
_O2 = {"on_supplemental_oxygen": True}

_RESP_CASES = [
    # (id, previous fields, current fields, expected opening, detail)
    (
        "rr-down",
        {"respiratory_rate": 28, "spo2": 92.0, **_O2},
        {"respiratory_rate": 24, "spo2": 92.0, **_O2},
        _IMPROVING,
        "RR 28 → 24|SpO2 92%",
    ),
    (
        "rr-up",
        {"respiratory_rate": 24, "spo2": 92.0, **_O2},
        {"respiratory_rate": 28, "spo2": 92.0, **_O2},
        _WORSE,
        "RR 24 → 28|SpO2 92%",
    ),
    (
        "rr-small",
        {"respiratory_rate": 24, "spo2": 92.0, **_O2},
        {"respiratory_rate": 26, "spo2": 92.0, **_O2},
        _SAME,
        "RR 24 → 26|SpO2 92%",
    ),
    (
        "rr-down-spo2-down",
        {"respiratory_rate": 28, "spo2": 95.0, **_O2},
        {"respiratory_rate": 24, "spo2": 92.0, **_O2},
        _SAME,
        "RR 28 → 24|SpO2 95 → 92%",
    ),
    ("spo2-up-exact", {"spo2": 90.0}, {"spo2": 92.0}, _IMPROVING, "SpO2 90 → 92%"),
    ("spo2-up-small", {"spo2": 90.0}, {"spo2": 91.9}, _SAME, "SpO2 90 → 92%"),
    ("rr-down-exact", {"respiratory_rate": 26}, {"respiratory_rate": 23}, _IMPROVING, "RR 26 → 23"),
    (
        "oxygen-stopped",
        {"respiratory_rate": 24, "spo2": 96.0, **_O2},
        {"respiratory_rate": 24, "spo2": 96.0, "on_supplemental_oxygen": False},
        _IMPROVING,
        "RR 24|SpO2 96%",
    ),
    (
        "oxygen-started",
        {"respiratory_rate": 24, "spo2": 96.0, "on_supplemental_oxygen": False},
        {"respiratory_rate": 24, "spo2": 96.0, **_O2},
        _WORSE,
        "RR 24|SpO2 96%",
    ),
]


@pytest.mark.parametrize("lang", ["en", "ja"])
@pytest.mark.parametrize(
    ("before", "now", "opening", "detail"),
    [c[1:] for c in _RESP_CASES],
    ids=[c[0] for c in _RESP_CASES],
)
def test_respiratory_direction(before, now, opening, detail, lang) -> None:
    prev, cur = [_v(1, 8, **before)], [_v(2, 8, **now)]
    ctx = _ctx(prev + cur, day=2, lang=lang)
    ctx.disease_protocol.disease_id = "bacterial_pneumonia"
    expected = (
        f"{opening[0]} ({detail.replace('|', ', ')})."
        if lang == "en"
        else f"{opening[1]} ({detail.replace('|', '、')})。"
    )
    assert respiratory_symptom_line(ctx, cur, prev) == expected
