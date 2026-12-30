"""Issue #5346: a thiazide dose is held while the latest sodium before it is low."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.drug_safety.mar_holds import MarHolds, mar_hold_reason
from clinosim.modules.drug_safety.sodium_hold import (
    LowSodiumHoldFile,
    SodiumCourse,
    hold_doses_after_late_sodium,
    holds_for_low_sodium,
    load_low_sodium_rules,
    sodium_course,
)

pytestmark = pytest.mark.unit

_DOSE = datetime(2026, 3, 2, 8, 0)
_THIAZIDE = "Hydrochlorothiazide 25mg PO daily"


def _course(*values: tuple[int, float]) -> SodiumCourse:
    """Sodium results, each ``(hours before the dose, mmol/L)``."""
    return SodiumCourse(tuple(sorted((_DOSE - timedelta(hours=h), v) for h, v in values)))


def test_the_dose_after_a_sodium_of_127_is_held_with_the_value() -> None:
    holds = MarHolds(sodium=_course((4, 127.0)))
    assert mar_hold_reason(_THIAZIDE, _DOSE, holds) == "Na 127 mmol/L"


def test_the_dose_at_a_normal_sodium_is_given() -> None:
    assert mar_hold_reason(_THIAZIDE, _DOSE, MarHolds(sodium=_course((4, 138.0)))) is None


def test_the_level_itself_is_given() -> None:
    level = load_low_sodium_rules().hold_below_mmol_l
    assert mar_hold_reason(_THIAZIDE, _DOSE, MarHolds(sodium=_course((4, level)))) is None
    assert mar_hold_reason(_THIAZIDE, _DOSE, MarHolds(sodium=_course((4, level - 1)))) is not None


def test_the_dose_is_given_again_once_the_sodium_has_risen() -> None:
    holds = MarHolds(sodium=_course((30, 126.0), (4, 133.0)))
    assert mar_hold_reason(_THIAZIDE, _DOSE - timedelta(hours=24), holds) == "Na 126 mmol/L"
    assert mar_hold_reason(_THIAZIDE, _DOSE, holds) is None


def test_a_sodium_resulted_after_the_dose_does_not_hold_it() -> None:
    assert mar_hold_reason(_THIAZIDE, _DOSE, MarHolds(sodium=_course((-2, 124.0)))) is None


def test_no_sodium_on_record_holds_nothing() -> None:
    assert mar_hold_reason(_THIAZIDE, _DOSE, MarHolds(sodium=SodiumCourse())) is None
    assert mar_hold_reason(_THIAZIDE, _DOSE, MarHolds()) is None


@pytest.mark.parametrize("drug", ["Furosemide 40mg PO daily", "Lisinopril 10mg PO daily", "Amlodipine 5mg PO daily"])
def test_another_drug_is_not_held_for_the_sodium(drug: str) -> None:
    assert not holds_for_low_sodium(drug)
    assert mar_hold_reason(drug, _DOSE, MarHolds(sodium=_course((4, 122.0)))) is None


def test_the_course_reads_the_sodium_results_only() -> None:
    at = _DOSE - timedelta(hours=3)
    results = [
        SimpleNamespace(lab_name="Na", value=128.0, result_datetime=at),
        SimpleNamespace(lab_name="K", value=4.1, result_datetime=at),
        SimpleNamespace(lab_name="Na", value="pending", result_datetime=at),
    ]
    assert sodium_course(results).points == ((at, 128.0),)  # type: ignore[arg-type]


def test_a_given_dose_after_a_late_low_sodium_is_held() -> None:
    def dose(drug: str, hours: int, status: str = "given") -> SimpleNamespace:
        when = _DOSE + timedelta(hours=hours)
        return SimpleNamespace(
            drug_name=drug, scheduled_datetime=when, status=status, hold_reason="", actual_datetime=when
        )

    before, after, other, refused = (
        dose(_THIAZIDE, -24),
        dose(_THIAZIDE, 0),
        dose("Furosemide 40mg PO daily", 0),
        dose(_THIAZIDE, 0, "refused"),
    )
    assert hold_doses_after_late_sodium([before, after, other, refused], _course((4, 125.0))) == 1
    assert (after.status, after.hold_reason, after.actual_datetime) == ("held", "Na 125 mmol/L", None)
    assert before.status == other.status == "given"
    assert refused.status == "refused"
    assert hold_doses_after_late_sodium([before, after], _course((4, 136.0))) == 0


def test_an_unknown_class_stops_loading() -> None:
    with pytest.raises(ValueError, match="class"):
        LowSodiumHoldFile.model_validate({"lab": "Na", "hold_below_mmol_l": 130, "classes": ["diuretic.none"]})
