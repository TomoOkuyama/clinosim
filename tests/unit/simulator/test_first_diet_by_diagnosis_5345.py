"""Issue #5345: the first diet of a stay follows the reason for admission."""

from __future__ import annotations

import pytest

from clinosim.modules.disease.protocol import load_all_disease_protocols
from clinosim.simulator._parameters import load_daily_loop
from clinosim.simulator.daily_loop import starts_nil_by_mouth

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("disease_id", ["gi_bleeding", "ileus", "acute_pancreatitis", "cerebral_infarction"])
def test_a_listed_disease_starts_nil_by_mouth(disease_id: str) -> None:
    assert starts_nil_by_mouth(disease_id, None)


@pytest.mark.parametrize("disease_id", ["heart_failure_exacerbation", "copd_exacerbation", "cellulitis"])
def test_a_medical_admission_eats_from_admission(disease_id: str) -> None:
    assert not starts_nil_by_mouth(disease_id, None)


def test_an_operation_on_the_day_or_the_next_starts_nil_by_mouth() -> None:
    assert starts_nil_by_mouth("hip_fracture", (1, 0.6))
    assert starts_nil_by_mouth("elective_knee_arthroplasty", (0, 0.6))
    assert not starts_nil_by_mouth("hip_fracture", (3, 0.6))


def test_every_listed_disease_exists() -> None:
    assert set(load_daily_loop().diet.nil_by_mouth_on_admission) <= set(load_all_disease_protocols())
