"""The therapeutic INR range follows the medications of the encounter, not the
patient block written after it (Issue #4332).

The simulator judges a result with the medications in effect while the encounter
ran (``observation.engine.medications_in_effect``). The record's patient block
holds the list at the time the record is written, which a later stay may have
changed; the FHIR interpretation must not follow it.
"""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.labs.observations import _bb_labs
from clinosim.modules.output.fhir_r4.lib.context import BundleContext

_ENC = "ENC-INR-1"
_WARFARIN = {"drug_name": "Warfarin 3mg PO"}
_AMLODIPINE = {"drug_name": "Amlodipine 5mg PO"}


def _inr_order() -> dict:
    return {
        "order_type": "lab",
        "order_id": f"ORD-{_ENC}-L00",
        "order_code": "PT_INR",
        "display_name": "PT_INR",
        "encounter_id": _ENC,
        "ordered_datetime": "2025-11-25T08:00:00",
        "result": {
            "lab_name": "PT_INR",
            "value": 2.4,
            "unit": "",
            "flag": "",
            "result_datetime": "2025-11-25T09:00:00",
        },
    }


def _ctx(record_extra: dict, current_medications: list[dict], country: str) -> BundleContext:
    patient = {"patient_id": "POP-1", "current_medications": current_medications, "age": 70}
    return BundleContext(
        record={"patient": patient, "orders": [_inr_order()], **record_extra},
        country=country,
        roster_map={},
        hospital_config={},
        patient_data=patient,
        patient_id="POP-1",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id=_ENC,
        patient_sex="M",
    )


def _inr(ctx: BundleContext) -> dict:
    (obs,) = _bb_labs(ctx)
    return obs


def _interpretation(obs: dict) -> str:
    return obs["interpretation"][0]["coding"][0]["code"]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_later_list_without_warfarin_does_not_change_the_range_of_an_earlier_result(country: str) -> None:
    ctx = _ctx({"home_medications_at_admission": [_WARFARIN]}, [_AMLODIPINE], country)
    assert _interpretation(_inr(ctx)) == "N"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_later_list_with_warfarin_does_not_add_the_range_to_an_earlier_result(country: str) -> None:
    ctx = _ctx({"home_medications_at_admission": [_AMLODIPINE]}, [_WARFARIN], country)
    assert _interpretation(_inr(ctx)) == "H"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_an_empty_encounter_list_is_a_list_not_a_missing_one(country: str) -> None:
    ctx = _ctx({"home_medications_at_admission": []}, [_WARFARIN], country)
    assert _interpretation(_inr(ctx)) == "H"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_record_without_the_encounter_list_falls_back_to_the_patient_block(country: str) -> None:
    ctx = _ctx({}, [_WARFARIN], country)
    assert _interpretation(_inr(ctx)) == "N"
