"""The Plan of a visit that restarts a drug held for acute kidney injury names
the baseline the restart was judged against: the patient's usual creatinine,
or the lowest value of the admission when the hold carries that fallback
(Issue #4433)."""

from __future__ import annotations

import pytest

from clinosim.types.patient import BASELINE_CREATININE_STAY_MINIMUM, BASELINE_CREATININE_USUAL
from tests.unit.modules.document.narrative.test_aki_hold_plan_4350 import _held, _log, _plan

pytestmark = pytest.mark.unit


def _usual(source: str = BASELINE_CREATININE_USUAL) -> list[dict]:
    return [{**_held("Metformin", resumed=1.1), "baseline_creatinine": 1.4, "baseline_creatinine_source": source}]


def test_the_restart_names_the_usual_creatinine() -> None:
    plan = _plan("en", _usual(), [_log("Metformin")], ["Metformin"], creatinine=1.1)
    assert (
        "Creatinine today 1.10 mg/dL, below 1.5 times the patient's usual value (1.40 mg/dL): "
        "the acute kidney injury criteria are no longer met." in plan
    )
    assert "lowest value of the admission" not in plan


def test_ja_restart_names_the_usual_creatinine() -> None:
    plan = _plan("ja", _usual(), [_log("Metformin")], ["Metformin"], creatinine=1.1)
    assert (
        "本日のクレアチニン 1.10 mg/dL は平常時の値 1.40 mg/dL の 1.5 倍未満で、急性腎障害の基準を満たさない。" in plan
    )
    assert "入院中の最低値" not in plan


def test_a_pending_restart_names_the_usual_creatinine() -> None:
    plan = _plan("en", _usual(), [_log("Metformin")], ["Metformin"])
    assert (
        "The restart applies once the creatinine drawn today is reported below 2.10 mg/dL "
        "(1.5 times the patient's usual value, 1.40 mg/dL)" in plan
    )
    ja = _plan("ja", _usual(), [_log("Metformin")], ["Metformin"])
    assert "本日採血のクレアチニンが 2.10 mg/dL 未満 (平常時の値 1.40 mg/dL の 1.5 倍未満) であれば" in ja


def test_the_stay_minimum_fallback_is_named_as_such() -> None:
    plan = _plan("en", _usual(BASELINE_CREATININE_STAY_MINIMUM), [_log("Metformin")], ["Metformin"], creatinine=1.1)
    assert "below 1.5 times the lowest value of the admission (1.40 mg/dL)" in plan
