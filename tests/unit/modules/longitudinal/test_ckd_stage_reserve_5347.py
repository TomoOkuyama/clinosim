"""Issue #5347: the baseline eGFR of a staged chronic kidney disease lies in the stage's category."""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest

from clinosim.modules.longitudinal.ckd_stage_reserve import ckd_stage_egfr_target, renal_reserve_for_ckd_stage
from clinosim.modules.longitudinal.stage_refresh import StageFromLabs, ckd_stage_label, load_stage_from_labs_rules
from clinosim.modules.patient.activator import stage_severity_score
from clinosim.modules.physiology.egfr import estimated_gfr
from clinosim.modules.physiology.engine import chronic_creatinine
from clinosim.types.patient import ChronicCondition, PatientPhysiologicalProfile

pytestmark = pytest.mark.unit

_HEIGHT = 165.0


def _ckd(stage: str, code: str = "N18") -> ChronicCondition:
    return ChronicCondition(
        code=code,
        system="icd-10-cm",
        onset_date=date(2015, 1, 1),
        severity="moderate",
        controlled=True,
        severity_score=stage_severity_score("N18", stage) or 0.0,
        stage=stage,
    )


def _baseline_egfr(reserve: float, stage: str, age: int, sex: str, country: str) -> float:
    profile = PatientPhysiologicalProfile(renal_reserve=reserve)
    conditions = [_ckd(stage)]
    aligned = renal_reserve_for_ckd_stage(profile, conditions, age=age, sex=sex, height_cm=_HEIGHT, country=country)
    creatinine = chronic_creatinine(dataclasses.replace(profile, renal_reserve=aligned), conditions, sex, age)
    egfr = estimated_gfr(creatinine, age, sex, _HEIGHT, country)
    assert egfr is not None
    return egfr


@pytest.mark.parametrize("stage", ["CKD G2", "CKD G3a", "CKD G3b", "CKD G4"])
@pytest.mark.parametrize(("age", "sex"), [(40, "M"), (55, "F"), (70, "M"), (70, "F"), (88, "F")])
@pytest.mark.parametrize("reserve", [0.7, 0.85, 0.97])
@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_baseline_egfr_lies_in_the_category_of_the_stage(
    stage: str, age: int, sex: str, reserve: float, country: str
) -> None:
    assert ckd_stage_label(_baseline_egfr(reserve, stage, age, sex, country)) == stage


def test_the_egfr_is_the_target_where_the_reserve_can_reach_it() -> None:
    target = ckd_stage_egfr_target("CKD G3b", 0.9)
    assert target is not None
    assert _baseline_egfr(0.9, "CKD G3b", 70, "M", "US") == pytest.approx(target, abs=0.01)


def test_a_larger_drawn_reserve_lies_higher_in_the_category() -> None:
    low, high = ckd_stage_egfr_target("CKD G3a", 0.75), ckd_stage_egfr_target("CKD G3a", 1.0)
    place = load_stage_from_labs_rules().ckd.stage_egfr
    assert low == pytest.approx(45 + 15 * place.low)
    assert high == pytest.approx(45 + 15 * place.high)
    assert ckd_stage_egfr_target("CKD G1", 1.0) == pytest.approx(90 + place.open_category_width * place.high)


def test_no_staged_kidney_disease_keeps_the_reserve() -> None:
    profile = PatientPhysiologicalProfile(renal_reserve=0.83)
    kwargs = {"age": 70, "sex": "M", "height_cm": _HEIGHT, "country": "US"}
    assert renal_reserve_for_ckd_stage(profile, [], **kwargs) == 0.83
    unstaged = dataclasses.replace(_ckd("CKD G3a"), stage="")
    assert renal_reserve_for_ckd_stage(profile, [unstaged], **kwargs) == 0.83
    other = dataclasses.replace(_ckd("CKD G3a"), code="I10", stage="Stage 1")
    assert renal_reserve_for_ckd_stage(profile, [other], **kwargs) == 0.83
    # A code that names a stage itself (a forced scenario's N18.5) is left alone.
    assert renal_reserve_for_ckd_stage(profile, [_ckd("CKD G3a", code="N18.5")], **kwargs) == 0.83


def test_an_age_no_equation_covers_keeps_the_reserve() -> None:
    profile = PatientPhysiologicalProfile(renal_reserve=0.83)
    reserve = renal_reserve_for_ckd_stage(profile, [_ckd("CKD G3a")], age=0, sex="M", height_cm=None, country="US")
    assert reserve == 0.83


def test_the_place_inside_the_category_is_validated() -> None:
    data = load_stage_from_labs_rules().model_dump()
    data["ckd"]["stage_egfr"]["low"] = 0.9
    with pytest.raises(ValueError, match="stage_egfr"):
        StageFromLabs.model_validate(data)
