"""Post-processing of the emitted FHIR resources: it normalises dates, fills coding and status fields, strips forbidden
coding fragments, adds the companion Specimen of lab Observations and stacks the JP Core and JP-CLINS profiles.

The five concerns live in `datetime_normalize`, `populate`, `strip`, `specimen` and `profile`; this package also
re-exports the names of the earlier single module for callers that still import them, but new code should import
from the concern module.

Five concern-scoped modules:
  - ``datetime_normalize`` — datetime / period / instant field normalization.
  - ``populate`` — post-populate ECS / status coding / condition fields.
  - ``strip`` — strip forbidden coding fragments; drop JP text on English-only systems.
  - ``specimen`` — companion Specimen synthesis for lab Observations.
  - ``profile`` — JP Core / JP-CLINS profile stacking + resource-type discriminators.

This ``__init__`` re-exports every name that the pre-split ``_fhir_post_process``
module exposed to its 18 callers. New code should import from the specific
concern module (``from clinosim.modules.output.fhir_r4.post_process.profile
import _apply_jp_clins_profile``) rather than through this facade — the
facade exists for atomic-migration source compatibility only.

Background: see Issues #555, #556 for the discussion behind this module.
"""

from __future__ import annotations

__all__ = [
    # datetime_normalize
    "_DATETIME_FIELDS",
    "_INSTANT_FIELDS",
    "_PERIOD_FIELDS",
    "_PERIOD_KEYS",
    "_normalize_dt",
    "_normalize_dt_and_fill_practitioner_display",
    "_normalize_dt_fields",
    # populate
    "_CLINOSIM_OBSERVATION_ID_SYSTEM",
    "_ECS_IDENTIFIER_SYSTEMS",
    "_HL7_V3_SUBSTITUTION_SYSTEM",
    "_JP_CLINS_MEDICATION_USAGE_UNCODED_CODE",
    "_JP_CLINS_MEDICATION_USAGE_UNCODED_CS",
    "_JP_CLINS_MEDICATION_USAGE_UNCODED_DISPLAY",
    "_JP_MEDICATION_DOSAGE_PERIOD_OF_USE_EXT_URL",
    "_JP_MHLW_MEDICATION_INGREDIENT_STRENGTH_TYPE_CS",
    "_JP_MHLW_MEDICATION_USAGE_EPRESCRIPTION_CS",
    "_JP_MHLW_STRENGTH_TYPE_PHARMACEUTICAL_CODE",
    "_jp_mhlw_strength_type_pharmaceutical_display",
    "_JP_OBSERVATION_RESOURCE_IDENTIFIER_SYSTEM",
    "_MEDIS_DISEASE_KEYNUMBER_SYSTEM",
    "_MEDIS_UNCODED_DISEASE_CODE",
    "_MEDIS_UNCODED_DISEASE_DISPLAY",
    "_UCUM_DAY_CODE",
    "_UCUM_DAY_UNIT_JA",
    "_normalize_jp_observation_category",
    "_populate_condition_ai_mr_ecs_fields",
    "_populate_jp_medication_dosage_ecs_fields",
    "_populate_observation_identifier_and_last_updated",
    "_populate_specimen_last_updated",
    "_populate_practitioner_reference_display",
    "_populate_status_coding_display",
    # profile
    "_HL7_OBSERVATION_CATEGORY_SYSTEM",
    "_HL7_OBSERVATION_CATEGORY_SYSTEMS",
    "_jp_clins_profiles",
    "_jp_core_profiles",
    "_JP_OBSERVATION_CATEGORY_SYSTEM",
    "_us_core_profiles",
    "_apply_jp_clins_profile",
    "_apply_jp_core_profile",
    "_apply_us_core_profile",
    "_encounter_satisfies_ecs",
    "_is_lab_observation",
    "_medication_request_satisfies_ecs",
    # specimen
    "_COMPANION_SPECIMEN_ID_PREFIX",
    "_SPECIMEN_SNOMED_BLOOD",
    "_SPECIMEN_SNOMED_URINE",
    "_build_companion_specimen",
    "_lab_observation_needs_specimen",
    "_select_specimen_type_for_lab",
    # strip
    "_ENGLISH_ONLY_CODING_SYSTEM_PREFIXES",
    "_contains_japanese_char",
    "_strip_forbidden_observation_reference_range_extensions",
    "_strip_japanese_display_on_english_only_systems",
]

from clinosim.modules.output.fhir_r4.post_process.datetime_normalize import (  # noqa: E402, F401
    _DATETIME_FIELDS,
    _INSTANT_FIELDS,
    _PERIOD_FIELDS,
    _PERIOD_KEYS,
    _normalize_dt,
    _normalize_dt_and_fill_practitioner_display,
    _normalize_dt_fields,
)
from clinosim.modules.output.fhir_r4.post_process.populate import (  # noqa: E402, F401
    _CLINOSIM_OBSERVATION_ID_SYSTEM,
    _ECS_IDENTIFIER_SYSTEMS,
    _HL7_V3_SUBSTITUTION_SYSTEM,
    _JP_CLINS_MEDICATION_USAGE_UNCODED_CODE,
    _JP_CLINS_MEDICATION_USAGE_UNCODED_CS,
    _JP_CLINS_MEDICATION_USAGE_UNCODED_DISPLAY,
    _JP_MEDICATION_DOSAGE_PERIOD_OF_USE_EXT_URL,
    _JP_MHLW_MEDICATION_INGREDIENT_STRENGTH_TYPE_CS,
    _JP_MHLW_MEDICATION_USAGE_EPRESCRIPTION_CS,
    _JP_MHLW_STRENGTH_TYPE_PHARMACEUTICAL_CODE,
    _JP_OBSERVATION_RESOURCE_IDENTIFIER_SYSTEM,
    _MEDIS_DISEASE_KEYNUMBER_SYSTEM,
    _MEDIS_UNCODED_DISEASE_CODE,
    _MEDIS_UNCODED_DISEASE_DISPLAY,
    _UCUM_DAY_CODE,
    _UCUM_DAY_UNIT_JA,
    _jp_mhlw_strength_type_pharmaceutical_display,
    _normalize_jp_observation_category,
    _populate_condition_ai_mr_ecs_fields,
    _populate_jp_medication_dosage_ecs_fields,
    _populate_observation_identifier_and_last_updated,
    _populate_practitioner_reference_display,
    _populate_specimen_last_updated,
    _populate_status_coding_display,
)
from clinosim.modules.output.fhir_r4.post_process.profile import (  # noqa: E402, F401
    _HL7_OBSERVATION_CATEGORY_SYSTEM,
    _HL7_OBSERVATION_CATEGORY_SYSTEMS,
    _JP_OBSERVATION_CATEGORY_SYSTEM,
    _apply_jp_clins_profile,
    _apply_jp_core_profile,
    _apply_us_core_profile,
    _encounter_satisfies_ecs,
    _is_lab_observation,
    _jp_clins_profiles,
    _jp_core_profiles,
    _medication_request_satisfies_ecs,
    _us_core_profiles,
)
from clinosim.modules.output.fhir_r4.post_process.specimen import (  # noqa: E402, F401
    _COMPANION_SPECIMEN_ID_PREFIX,
    _SPECIMEN_SNOMED_BLOOD,
    _SPECIMEN_SNOMED_URINE,
    _build_companion_specimen,
    _lab_observation_needs_specimen,
    _select_specimen_type_for_lab,
)
from clinosim.modules.output.fhir_r4.post_process.strip import (  # noqa: E402, F401
    _ENGLISH_ONLY_CODING_SYSTEM_PREFIXES,
    _contains_japanese_char,
    _strip_forbidden_observation_reference_range_extensions,
    _strip_japanese_display_on_english_only_systems,
)
