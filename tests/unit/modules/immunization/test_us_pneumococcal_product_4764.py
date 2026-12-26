"""Issue #4764: the US infant pneumococcal series gives the conjugate product in use on the dose date."""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.modules.immunization.engine import load_schedule, product_cvx

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("on", "cvx"),
    [(date(2015, 3, 1), "133"), (date(2023, 6, 26), "133"), (date(2023, 6, 27), "216"), (date(2026, 1, 5), "216")],
)
def test_product_by_dose_date(on: date, cvx: str) -> None:
    assert product_cvx(load_schedule("US")["pediatric_pcv13"], on) == cvx
