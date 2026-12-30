"""A person with chronic heart failure keeps the BNP of the NYHA class (Issue #5327).

Wieczorek et al., Am Heart J 2002;144:834-839: median BNP 83.1, 235, 459 and
1,119 pg/mL in NYHA classes I to IV. The acute rise of an exacerbation is added
on top; a person without heart failure is unchanged.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.observation.true_labs import patient_true_labs
from clinosim.modules.physiology._lab_derivation_thresholds import BNP_BASELINE_PG_ML
from clinosim.modules.physiology.chronic_bnp import chronic_bnp_level, load_chronic_heart_failure_bnp_rules
from clinosim.modules.physiology.engine import derive_lab_values, initialize_state
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import ChronicCondition, PatientPhysiologicalProfile

pytestmark = pytest.mark.unit

_SCORE = {"NYHA I": 0.10, "NYHA II": 0.25, "NYHA III": 0.45, "NYHA IV": 0.70}
_MEDIAN = {"NYHA I": 83.1, "NYHA II": 235, "NYHA III": 459, "NYHA IV": 1119}


def _hf(stage: str) -> ChronicCondition:
    return ChronicCondition(code="I50", stage=stage, severity_score=_SCORE[stage])


def test_the_table_holds_the_class_medians_of_the_source() -> None:
    assert load_chronic_heart_failure_bnp_rules().stage_bnp_pg_ml == _MEDIAN


@pytest.mark.parametrize("stage", list(_MEDIAN))
def test_a_compensated_patient_has_the_bnp_of_the_class(stage: str) -> None:
    state = PhysiologicalState()  # no volume overload, no acute loss of cardiac function
    bnp = derive_lab_values(state, "M", 70, chronic_bnp=chronic_bnp_level([_hf(stage)]))["BNP"]
    assert bnp == pytest.approx(_MEDIAN[stage])


def test_the_classes_are_ordered_and_above_the_rule_out_value_from_class_ii() -> None:
    values = [chronic_bnp_level([_hf(s)]) for s in _MEDIAN]
    assert values == sorted(values)
    assert all(v > 100 for v in values[1:])


def test_an_exacerbation_adds_its_rise_to_the_chronic_level() -> None:
    state = initialize_state(PatientPhysiologicalProfile(), [_hf("NYHA III")], "P-5327")
    state.cardiac_function, state.volume_status = 0.3, 0.5
    plain = derive_lab_values(state, "M", 70)["BNP"]
    with_level = derive_lab_values(state, "M", 70, chronic_bnp=_MEDIAN["NYHA III"])["BNP"]
    assert with_level == pytest.approx(_MEDIAN["NYHA III"] + plain - BNP_BASELINE_PG_ML)


def test_without_heart_failure_nothing_changes() -> None:
    other = [ChronicCondition(code="I10", stage="Stage 1"), ChronicCondition(code="N18.3", stage="CKD G3a")]
    assert chronic_bnp_level(other) is None
    assert chronic_bnp_level(None) is None
    state = PhysiologicalState()
    assert derive_lab_values(state, "F", 50)["BNP"] == derive_lab_values(state, "F", 50, chronic_bnp=None)["BNP"]
    assert derive_lab_values(state, "F", 50)["BNP"] == pytest.approx(BNP_BASELINE_PG_ML)


def test_an_unstaged_problem_has_no_level_and_the_highest_stage_wins() -> None:
    assert chronic_bnp_level([ChronicCondition(code="I50.9", stage="")]) is None
    assert chronic_bnp_level([_hf("NYHA I"), _hf("NYHA III")]) == _MEDIAN["NYHA III"]


def test_every_encounter_kind_reads_the_level_from_the_patient() -> None:
    from datetime import datetime

    patient = SimpleNamespace(
        sex="M", age=70, chronic_conditions=[_hf("NYHA IV")], longitudinal_history=None, height_cm=170, address=None
    )
    labs = patient_true_labs(PhysiologicalState(), patient, datetime(2026, 1, 5, 9), {})
    assert labs["BNP"] == pytest.approx(_MEDIAN["NYHA IV"])
