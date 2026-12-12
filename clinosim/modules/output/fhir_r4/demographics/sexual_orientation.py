"""The US Core sexual-orientation Observation of a US patient.

For a US patient whose sexual orientation is on file (the share and the answers
come from ``clinosim/locale/us/sogi_demographics.yaml``, decided from a hash of
the patient id by ``us_core_demographics.py``) this module builds the
social-history Observation coded LOINC 76690-7 that the US Core profile
``us-core-observation-sexual-orientation`` describes. Patients with nothing on
file, children and all Japan output get no such Observation.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes.loinc import loinc_coding
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.loader import load_us_core_demographics
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.demographics.us_core_demographics import concept_of, sexual_orientation_answer
from clinosim.modules.output.fhir_r4.lib.common import _social_category
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import declared_profiles

_SEXUAL_ORIENTATION_LOINC = "76690-7"
_SEXUAL_ORIENTATION_KEY_KIND = "sexual-orientation-observation-key"
SEXUAL_ORIENTATION_ID_PREFIX = "sexori-"
SEXUAL_ORIENTATION_KEY_SYSTEM = structural_key_system(_SEXUAL_ORIENTATION_KEY_KIND)


def _sexual_orientation_id(structural_key: str) -> str:
    return derive_opaque_id(SEXUAL_ORIENTATION_ID_PREFIX, f"{_SEXUAL_ORIENTATION_KEY_KIND}:{structural_key}")


def _bb_sexual_orientation(ctx: BundleContext) -> list[dict]:
    """The US Core sexual-orientation Observation of the patient, as a one-item list or empty.

    Emitted for US output only, and only for a patient whose answer is on file.
    The effective time and performer follow the other patient-level
    social-history Observations (first encounter, its attending).
    """
    if not country_profile(ctx.country).uses("us_core"):
        return []
    patient = ctx.patient_data or {}
    answer = sexual_orientation_answer(patient, ctx.country)
    if not answer:
        return []
    from clinosim.modules.output.fhir_r4.demographics.smoking_alcohol import (
        _sdoh_effective_datetime,
        _sdoh_performer_ref,
    )

    entry = load_us_core_demographics(ctx.country)["sexual_orientation"]["codes"][answer]
    obs: dict[str, Any] = {
        "resourceType": "Observation",
        "id": _sexual_orientation_id(ctx.patient_id),
        "identifier": [wrap_as_identifier(ctx.patient_id, SEXUAL_ORIENTATION_KEY_SYSTEM)],
        "meta": {"profile": declared_profiles("Observation/SexualOrientation", ctx.country, "us_core")},
        "status": "final",
        "category": _social_category(ctx.country),
        "code": {"coding": [loinc_coding(_SEXUAL_ORIENTATION_LOINC, lang_for(ctx.country))]},
        "subject": patient_ref(ctx.patient_id),
        "valueCodeableConcept": concept_of(entry, ctx.country),
    }
    effective = _sdoh_effective_datetime(ctx)
    if effective:
        obs["effectiveDateTime"] = effective
    performer = _sdoh_performer_ref(ctx)
    if performer:
        obs["performer"] = [{"reference": performer}]
    return [obs]
