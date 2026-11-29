"""Unit tests for AVPU consciousness-level inference in the observation module."""

import numpy as np
import pytest

from clinosim.modules.observation.avpu import avpu_from_state
from clinosim.types.clinical import PhysiologicalState

pytestmark = pytest.mark.unit


def test_avpu_from_state_reaches_unresponsive_at_severe_shock():
    """AVPU 'U' (unresponsive) must be reachable when perfusion is severely
    compromised (refractory shock). Before this fix, avpu_from_state's threshold
    ladder topped out at 'V'/'P', so GCS/Braden severe-end scores never
    appeared in generated data (2026-06-20 realism audit finding)."""
    state = PhysiologicalState(perfusion_status=0.1)
    seen = {avpu_from_state(state, "sepsis", 3, np.random.default_rng(seed)) for seed in range(200)}
    assert "U" in seen


def test_avpu_from_state_does_not_regress_existing_bands():
    """Existing V/P/A bands must still fire for their prior perfusion ranges."""
    moderate_shock = PhysiologicalState(perfusion_status=0.35)
    # Acute window only (the admission day): beyond it a perfusion band alone
    # no longer reduces the level (Issue #3519).
    seen = {avpu_from_state(moderate_shock, "sepsis", 0, np.random.default_rng(seed)) for seed in range(200)}
    assert seen <= {"V", "P"}

    healthy = PhysiologicalState(perfusion_status=1.0)
    assert avpu_from_state(healthy, "acute_mi", 3, np.random.default_rng(1)) == "A"
