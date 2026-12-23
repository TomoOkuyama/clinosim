"""Issue #3027: a MedicationAdministration reason carries the ICD display and a
localized text, like the Condition it references."""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.medications.medications import _build_ma_reason_block
from tests.owner_names import mhlw_name

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("country", "text"),
    [
        ("US", "COPD exacerbation"),
        ("JP", "COPD急性増悪"),
    ],
)
def test_administration_reason_j44_1_has_the_icd_display(country: str, text: str) -> None:
    # US: the CDC description (bundled); JP: the ministry's name, read from its installed table
    display = (
        "Chronic obstructive pulmonary disease with (acute) exacerbation" if country == "US" else mhlw_name("J44.1")
    )
    pair = _build_ma_reason_block("J44.1", None, "P1", "E1", country, "M")
    assert pair is not None
    [reason] = pair[1]
    [coding] = reason["coding"]
    assert coding["code"] == ("J441" if country == "JP" else "J44.1")  # JP: MHLW form (Issue #4994)
    assert coding["display"] == display
    assert reason["text"] == text
