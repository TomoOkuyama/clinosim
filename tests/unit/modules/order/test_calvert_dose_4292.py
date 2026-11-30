"""Issue #4292: a target-AUC dose (carboplatin "AUC5") is converted to mg by the
Calvert formula of the carboplatin label, with the estimated GFR capped as the
FDA communication on carboplatin dosing recommends."""

from __future__ import annotations

import pytest

from clinosim.modules.order.absolute_dose import calvert_dose, target_auc

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "text, auc",
    [("AUC5", 5.0), ("AUC 6", 6.0), ("auc4.5", 4.5), (" AUC5 ", 5.0)],
)
def test_target_auc_reads_the_written_target(text: str, auc: float) -> None:
    assert target_auc(text) == auc


@pytest.mark.parametrize("text", ["", "500mg/m2", "AUC", "AUC5 day 1 + AUC2 day 8", "6mg/kg"])
def test_other_doses_have_no_target_auc(text: str) -> None:
    assert target_auc(text) is None


def test_dose_is_target_auc_times_gfr_plus_25() -> None:
    # Label: Total Dose (mg) = (target AUC) x (GFR + 25).
    assert calvert_dose(5.0, 60.0) == 5.0 * (60.0 + 25.0)
    assert calvert_dose(6.0, 80.4) == float(round(6.0 * (80.4 + 25.0)))


def test_estimated_gfr_is_capped_at_125() -> None:
    # FDA: "Maximum Carboplatin Dose (mg) = target AUC (mg·min/mL) x (150 mL/min)";
    # for AUC 5 the maximum is 750 mg.
    assert calvert_dose(5.0, 125.0) == 750.0
    assert calvert_dose(5.0, 190.0) == 750.0
    assert calvert_dose(6.0, 160.0) == 900.0
