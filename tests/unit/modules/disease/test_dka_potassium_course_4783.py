"""The DKA protocol authors the potassium shift (Issue #4783)."""

from __future__ import annotations

import pytest

from clinosim.modules.disease.protocol import load_disease_protocol

pytestmark = pytest.mark.unit


def test_onset_pushes_potassium_out_of_the_cells() -> None:
    impact = load_disease_protocol("diabetic_ketoacidosis").initial_state_impact
    for severity in ("moderate", "severe"):
        assert impact[severity]["potassium_status"] > 0


def test_every_archetype_takes_the_potassium_down_in_the_first_two_days() -> None:
    archetypes = load_disease_protocol("diabetic_ketoacidosis").course_archetypes
    assert archetypes
    for name, arch in archetypes.items():
        traj = (
            arch.trajectory["potassium_status"]
            if hasattr(arch, "trajectory")
            else arch["trajectory"]["potassium_status"]
        )
        early = sum(v for k, v in traj.items() if k <= 2)
        assert early < -0.25, name
