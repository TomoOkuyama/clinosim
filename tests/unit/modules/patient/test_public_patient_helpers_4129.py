"""The home-medication sampler and the stroke-sequela stage tables are public names of ``patient`` (Issue #4129)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_derive_home_medications_is_public() -> None:
    from clinosim.modules.patient import activator

    assert callable(activator.derive_home_medications)
    assert not hasattr(activator, "_derive_home_medications")


def test_stroke_sequela_stages_are_public_and_the_yaml_tables() -> None:
    from clinosim.modules.patient import _severity_activation as sa
    from clinosim.modules.patient import stroke_sequela_stages as pub

    assert pub.I69_3_STAGES is sa.I69_3_STAGES
    assert pub.I69_3_STAGE_WEIGHTS is sa.I69_3_STAGE_WEIGHTS
    assert pub.I69_1_STAGE_WEIGHTS is sa.I69_1_STAGE_WEIGHTS
    assert sorted(pub.__all__) == ["I69_1_STAGE_WEIGHTS", "I69_3_STAGES", "I69_3_STAGE_WEIGHTS"]
