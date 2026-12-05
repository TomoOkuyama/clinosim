"""A diabetic's baseline glucose follows the patient's HbA1c latent (Issue #4547).

Before, every diabetic's baseline glucose came from one fixed glycemic control
(0.5, 170 mg/dL before acute drive, stress and meals) while the HbA1c came from
the per-person latent, so glucose and HbA1c of one patient did not agree. The
glycemic control used for glucose is now the inverse of
``hba1c_from_glycemic_control`` at the latent, and the fasting glucose at a
given HbA1c is the one the ADAG study measured (Wei N, Zheng H, Nathan DM.
Empirically establishing blood glucose targets to achieve HbA1c goals.
Diabetes Care 2014;37:1048-51): 122, 142, 152, 167 and 178 mg/dL for HbA1c
5.5-6.49, 6.5-6.99, 7.0-7.49, 7.5-7.99 and 8.0-8.5 %.
"""

from __future__ import annotations

import pytest

from clinosim.modules.physiology.engine import (
    derive_lab_values,
    glycemic_control_from_hba1c,
    hba1c_from_glycemic_control,
)
from clinosim.types.clinical import PhysiologicalState

pytestmark = pytest.mark.unit


def _fasting_glucose(hba1c: float | None, glycemic_control: float | None = None) -> float:
    state = PhysiologicalState(inflammation_level=0.0, glycemic_control=glycemic_control)
    labs = derive_lab_values(state, sex="M", age=60, has_diabetes=True, hour=6, hba1c_latent=hba1c)
    return labs["Glucose"]


@pytest.mark.parametrize("control", [0.0, 0.25, 0.5, 0.9, 1.0])
def test_the_inverse_round_trips(control: float) -> None:
    assert glycemic_control_from_hba1c(hba1c_from_glycemic_control(control)) == pytest.approx(control)


def test_the_inverse_is_clamped_to_the_control_range() -> None:
    assert glycemic_control_from_hba1c(4.5) == 1.0
    assert glycemic_control_from_hba1c(14.0) == 0.0


def test_a_diabetic_with_a_lower_hba1c_has_a_lower_baseline_glucose() -> None:
    assert _fasting_glucose(6.0) < _fasting_glucose(8.0) < _fasting_glucose(10.0)


@pytest.mark.parametrize(
    ("hba1c", "adag_fasting"),
    [(6.0, 122.0), (6.75, 142.0), (7.25, 152.0), (7.75, 167.0), (8.25, 178.0)],
)
def test_the_fasting_glucose_at_an_hba1c_is_the_adag_value(hba1c: float, adag_fasting: float) -> None:
    """Within the 95 % confidence intervals Wei et al. report (all wider than +/- 5 mg/dL)."""
    assert _fasting_glucose(hba1c) == pytest.approx(adag_fasting, abs=5.0)


def test_the_protocol_glycemic_control_wins_over_the_latent() -> None:
    """DKA / HHS force the chronic control (``chronic_glycemic_control``); the latent does not move it."""
    assert _fasting_glucose(6.0, glycemic_control=0.1) == _fasting_glucose(11.0, glycemic_control=0.1)


def test_without_a_latent_the_default_control_is_used() -> None:
    assert _fasting_glucose(None) == _fasting_glucose(hba1c_from_glycemic_control(0.5))
