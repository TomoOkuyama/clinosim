"""Issue #4983: JP MedicationRequest.category uses the JP Core prescription category.

JP_MedicationRequest binds ``MedicationRequest.category`` (preferred) to ``JP_MedicationCategory_VS``, which
includes ``JP_MedicationCategoryMERIT9_CS`` (入院処方 / 外来処方 / 退院処方 ...). Japanese output carries that code
system; US output keeps the HL7 ``medicationrequest-category`` coding.
"""

from __future__ import annotations

import pytest

from clinosim.codes import get_system_uri
from clinosim.modules.output.fhir_r4.medications.medications import _build_category_block

pytestmark = pytest.mark.unit

_JP_SYSTEM = "http://jpfhir.jp/fhir/core/CodeSystem/JP_MedicationCategoryMERIT9_CS"


@pytest.mark.parametrize(
    "hl7_code,jp_code,jp_display",
    [
        ("inpatient", "IHP", "入院処方"),
        ("outpatient", "OHP", "外来処方"),
        ("community", "OHP", "外来処方"),
        ("discharge", "DCG", "退院処方"),
    ],
)
def test_jp_category_is_the_merit9_prescription_category(hl7_code: str, jp_code: str, jp_display: str) -> None:
    block = _build_category_block(hl7_code, hl7_code.title(), "JP")
    assert block == [{"coding": [{"system": _JP_SYSTEM, "code": jp_code, "display": jp_display}]}]
    assert get_system_uri("jp-medication-category-merit9") == _JP_SYSTEM


@pytest.mark.parametrize("hl7_code", ["inpatient", "outpatient", "community", "discharge"])
def test_us_category_is_unchanged(hl7_code: str) -> None:
    block = _build_category_block(hl7_code, hl7_code.title(), "US")
    assert block == [
        {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/medicationrequest-category",
                    "code": hl7_code,
                    "display": hl7_code.title(),
                }
            ]
        }
    ]
