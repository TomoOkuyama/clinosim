"""ICU escalation for distributive shock and high oxygen requirement (#2110)."""

from __future__ import annotations

import pytest

from clinosim.modules.critical_care.escalation import is_airway_escalation_needed, is_icu_escalation_needed
from clinosim.types.clinical import PhysiologicalState

pytestmark = pytest.mark.unit


def test_distributive_shock_goes_to_icu_without_intubation() -> None:
    state = PhysiologicalState(inflammation_level=0.99, perfusion_status=0.7)
    assert is_icu_escalation_needed(state) and not is_airway_escalation_needed(state)
    assert not is_icu_escalation_needed(PhysiologicalState(inflammation_level=0.9, perfusion_status=0.7))
    assert not is_icu_escalation_needed(PhysiologicalState(inflammation_level=0.99, perfusion_status=0.85))


def test_high_flow_oxygen_requirement_goes_to_icu() -> None:
    state = PhysiologicalState(oxygenation_impairment=0.52)
    assert is_icu_escalation_needed(state) and not is_airway_escalation_needed(state)
    assert not is_icu_escalation_needed(PhysiologicalState(oxygenation_impairment=0.45))
