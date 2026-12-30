"""Issue #5344: a child's weight-based dose is written as a dose that can be measured."""

from __future__ import annotations

import pytest

from clinosim.modules.order.dose_rounding import DoseRoundingFile, _steps
from clinosim.modules.order.pediatric_dose import _rounded, pediatric_dose_text, pediatric_order_name
from clinosim.modules.output.fhir_r4.lib.dosage import prescribed_absolute_dose


@pytest.mark.parametrize(
    ("mg", "text"),
    [(0.173, "0.17"), (2.64, "2.6"), (17.3, "17"), (52.4, "50"), (97.6, "100"), (173, "170"), (711, "700")],
)
def test_dose_is_rounded_to_the_step_of_its_band(mg: float, text: str) -> None:
    assert _rounded(mg) == text


def test_every_band_keeps_the_dose_within_five_percent() -> None:
    lower = 0.0
    for band in _steps():
        if lower >= 1:  # below 1 mg the step is the smallest amount drawn up
            assert band["step_mg"] / 2 <= 0.05 * lower
        lower = band.get("below_mg") or lower


def test_rounding_never_exceeds_the_cap() -> None:
    assert _rounded(874, 875) == "850"
    assert _rounded(496, 480) == "480"
    assert _rounded(990, 1000) == "1000"


def test_combination_keeps_its_ratio_with_both_parts_rounded() -> None:
    name = pediatric_order_name("Amoxicillin/clavulanate 875/125mg", 96, 28.4, "US")
    assert name is not None
    first, second = name.split()[-1].removesuffix("mg").split("/")
    assert float(first) % 10 == 0
    assert abs(float(second) / float(first) - 125 / 875) < 0.02


def test_take_home_dose_text_is_rounded() -> None:
    assert pediatric_dose_text("acetaminophen", "500mg PO q6h", 60, 17.3, "US") == "260mg PO q6h"


def test_steps_must_ascend_and_end_open() -> None:
    steps = [{"below_mg": 10, "step_mg": 1}, {"below_mg": 5, "step_mg": 1}, {"step_mg": 5}]
    with pytest.raises(ValueError, match="rounding_steps"):
        DoseRoundingFile.model_validate({"rounding_steps": steps})


def test_a_childs_prescription_written_per_kg_is_rounded_too() -> None:
    # 45 mg/kg x 15.3 kg = 688.5 mg, stated at FHIR output (Issue #2991)
    body = (100.0, 15.3)
    assert prescribed_absolute_dose(45, "mg/kg", "Amoxicillin 45mg/kg PO BID", body, child=True) == (700.0, "mg")
    # an adult's weight-based dose keeps the exact amount (alteplase 0.9 mg/kg)
    assert prescribed_absolute_dose(0.9, "mg/kg", "Alteplase 0.9 mg/kg IV", (175.0, 60.0)) == (54.0, "mg")
    # never above the written maximum
    capped = prescribed_absolute_dose(45, "mg/kg", "Amoxicillin 45mg/kg PO BID (max 875mg)", (150.0, 19.6), child=True)
    assert capped == (875.0, "mg")
