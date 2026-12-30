"""Anemia of kidney disease by CKD stage and dialysis status (Issue #4670).

The hemoglobin of a person with CKD G5 on maintenance dialysis is the one of
the treated dialysis population (USRDS 2018 annual data report: mean 10.8
g/dL of hemodialysis patients in May 2017; JSDT 2022 survey: 11.0 +- 1.3 g/dL),
not the near-normal value of a person without the dialysis lift.
"""

from __future__ import annotations

import pytest

from clinosim.modules.physiology.ckd_anemia import load_ckd_anemia_rules
from clinosim.modules.physiology.engine import derive_lab_values, initialize_state
from clinosim.types.patient import ChronicCondition, PatientPhysiologicalProfile

pytestmark = pytest.mark.unit

_SCORE = {"CKD G3a": 0.35, "CKD G3b": 0.50, "CKD G4": 0.70, "CKD G5": 0.90}


def _hb(sex: str, stage: str | None, dialysis: bool = False) -> float:
    conds: list[ChronicCondition] = []
    if stage:
        conds.append(ChronicCondition(code="N18.5", stage=stage, severity_score=_SCORE[stage]))
    if dialysis:
        conds.append(ChronicCondition(code="Z99.2", stage="", severity_score=0.0))
    state = initialize_state(PatientPhysiologicalProfile(), conds, "P-4670")
    return derive_lab_values(state, sex, 65)["Hb"]


def test_dialysis_mean_hb_is_the_treated_population_value() -> None:
    mean = (_hb("M", "CKD G5", True) + _hb("F", "CKD G5", True)) / 2
    assert 10.5 <= mean <= 11.3  # USRDS 10.8, JSDT 11.0


def test_dialysis_patient_is_below_the_epoetin_withhold_limits() -> None:
    # US label: reduce/interrupt when Hb approaches or exceeds 11; JP insert: 12.
    assert _hb("F", "CKD G5", True) < 11.0
    assert _hb("M", "CKD G5", True) < 12.0


def test_g4_and_g5_without_dialysis_keep_the_stage_lift() -> None:
    rules = load_ckd_anemia_rules()
    assert rules.stage_lift["CKD G4"] > 0 and rules.stage_lift["CKD G5"] > 0
    assert _hb("F", "CKD G5", False) > _hb("F", "CKD G5", True)
    assert _hb("M", "CKD G4") < _hb("M", None)


def test_no_ckd_is_unchanged() -> None:
    assert _hb("M", None) == 15.0
    assert _hb("F", None) == 13.0
    assert _hb("M", "CKD G3a") == 15.0


def test_dialysis_lift_is_not_stacked_on_the_stage_lift() -> None:
    rules = load_ckd_anemia_rules()
    state = initialize_state(
        PatientPhysiologicalProfile(),
        [
            ChronicCondition(code="N18.5", stage="CKD G5", severity_score=0.9),
            ChronicCondition(code="Z99.2", stage="", severity_score=0.0),
        ],
        "P",
    )
    assert state.anemia_level == pytest.approx(rules.maintenance_dialysis_lift)


def test_dialysis_hb_is_the_same_for_both_sexes_4674() -> None:
    target = load_ckd_anemia_rules().maintenance_dialysis_hb_g_dl
    assert _hb("M", "CKD G5", True) == pytest.approx(target)
    assert _hb("F", "CKD G5", True) == pytest.approx(target)
    assert 10.8 <= target <= 11.0  # USRDS 10.8, JSDT 11.0


def test_dialysis_acute_anemia_still_lowers_hb_4674() -> None:
    conds = [
        ChronicCondition(code="N18.5", stage="CKD G5", severity_score=0.9),
        ChronicCondition(code="Z99.2", stage="", severity_score=0.0),
    ]
    state = initialize_state(PatientPhysiologicalProfile(), conds, "P")
    chronic = derive_lab_values(state, "F", 65)["Hb"]
    state.anemia_level += 0.2
    assert derive_lab_values(state, "F", 65)["Hb"] < chronic - 1.0


def test_non_dialysis_hb_unchanged_by_sex_target_4674() -> None:
    assert _hb("M", "CKD G5") == pytest.approx(15.0 * (1 - 0.15 * 0.7))
    assert _hb("F", "CKD G5") == pytest.approx(13.0 * (1 - 0.15 * 0.7))
