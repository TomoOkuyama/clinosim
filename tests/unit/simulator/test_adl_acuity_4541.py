"""The ADL acuity term reads the acute drop, the penalties the level (Issue #4541).

The Barthel state penalties are chronic readers: a chronic reduction belongs in
function. The acuity term, which decides how much of the admission-day penalty is
still applied after day 0, is an acute reader: it reads the perfusion beyond the
chronic shortfall and the oxygenation above the stay's chronic floor.
"""

from __future__ import annotations

import pytest

from clinosim.modules.physiology.engine import initialize_state
from clinosim.simulator._adl_thresholds import ADL_PERFUSION_PENALTY_SCALE
from clinosim.simulator.vitals_pipeline import _barthel_expected
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import ChronicCondition, PatientPhysiologicalProfile, PatientProfile

pytestmark = pytest.mark.unit

_PATIENT = PatientProfile(patient_id="P4541", sex="M", age=50)
_RESOLVED = PhysiologicalState(inflammation_level=0.03)


def _at_baseline(conditions: list[ChronicCondition]) -> PhysiologicalState:
    profile = PatientPhysiologicalProfile(cardiac_reserve=0.8, cardiac_reserve_expected=0.8)
    state = initialize_state(profile, conditions)
    state.inflammation_level = 0.03
    return state


_HF = [ChronicCondition(code="I50.9", severity_score=0.8)]


def test_chronic_heart_failure_at_baseline_has_the_acuity_of_a_healthy_patient_after_day_0() -> None:
    chronic, healthy = _at_baseline(_HF), _at_baseline([])
    shortfall = healthy.perfusion_status - chronic.perfusion_status
    assert shortfall > 0.1
    # Only the chronic perfusion penalty (a level reader) separates the two.
    chronic_penalty = int((1.0 - chronic.perfusion_status) * ADL_PERFUSION_PENALTY_SCALE) - int(
        (1.0 - healthy.perfusion_status) * ADL_PERFUSION_PENALTY_SCALE
    )
    assert _barthel_expected(chronic, _PATIENT, 7)[0] == _barthel_expected(healthy, _PATIENT, 7)[0] - chronic_penalty


def test_copd_at_its_oxygenation_floor_has_no_acute_penalty_after_day_0() -> None:
    state = PhysiologicalState(inflammation_level=0.03, oxygenation_impairment=0.3)
    floor = {"oxygenation_impairment": 0.3}
    assert _barthel_expected(state, _PATIENT, 7, floor)[0] == _barthel_expected(_RESOLVED, _PATIENT, 7)[0]
    assert _barthel_expected(state, _PATIENT, 7)[0] < _barthel_expected(_RESOLVED, _PATIENT, 7)[0]


def test_the_chronic_penalty_still_reads_the_level() -> None:
    assert _barthel_expected(_at_baseline(_HF), _PATIENT, 7)[0] < _barthel_expected(_at_baseline([]), _PATIENT, 7)[0]
