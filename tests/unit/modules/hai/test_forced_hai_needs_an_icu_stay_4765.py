"""A forced hospital-acquired infection that no stay can record is an error, not an empty run (Issue #4765)."""

from __future__ import annotations

import pytest

from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.unit


def test_a_stay_without_an_icu_line_raises() -> None:
    scenario = ForcedScenario(
        disease_id="urinary_tract_infection",
        count=1,
        severity="mild",
        force_hai_event={"hai_type": "vap", "onset_offset_days": 3, "organism_snomed": "112283007"},
    )
    with pytest.raises(ValueError, match="force_hai_event: no stay .* 'vap'"):
        run_forced(scenario, SimulatorConfig(country="US", random_seed=42))
