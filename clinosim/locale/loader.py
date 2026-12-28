"""Locale data loader — single access point for all country/language-specific data.

Holds only culture/country-dependent data. Terminology/display files were migrated
to clinosim/codes/ (international code systems); they no longer live under locale/.

Directory structure (country-based):
  locale/
    jp/
      names.yaml, addresses.yaml, demographics.yaml, formatting.yaml,
      identity.yaml, immunization_schedule.yaml, code_mapping_*.yaml
    us/
      (same shape as jp/)
    shared/
      naming_rules.yaml, chronic_medications.yaml, chronic_followup.yaml,
      narrative_*.yaml

Note: `drug_names_ja.yaml` was deleted under META #1849 Phase 5 Step 4
(2026-10-24). The drug-name EN→JA display mapping now lives in the
authority catalogs under `clinosim/codes/data/` (drugs.yaml +
clinosim-{procedure-phrase,allergen-substance,admin-form-display}.yaml)
plus the imaging-exam table (locale/shared/narrative_imaging.yaml); the free-text EN → JA display helper
`load_narrative_display_dict()` (renamed from `load_drug_names_ja` in
Phase 5 Step 3) UNIONs those catalogs into the dict shape callers
have always used.
"""

from __future__ import annotations

# Shared yaml-reading primitives — factored out so submodules under
# `clinosim/locale/loaders/` can import them without a cycle back
# through this module (hardcoded-review Phase B1).
from clinosim.locale._io import (
    _country_dir,
)

# Narrative-renderer loader cluster — moved into
# `clinosim/locale/loaders/narrative.py` (hardcoded-review Phase B1).
# Re-exported at module scope so every historical
# `from clinosim.locale.loader import load_narrative_X` keeps working.
from clinosim.locale.loaders.clinical import (
    _validate_chronic_medications_route_vocabulary,
    checkup_criterion,
    chemo_orders_of_day,
    chemo_premedication,
    chemo_regimen_days,
    chronic_followup_interval_months,
    chronic_followup_vitals,
    chronic_visits_max_per_year,
    load_actuarial_life_table,
    load_chemo_regimens,
    load_chronic_age_limits,
    load_chronic_followup,
    load_chronic_followup_interval_overrides,
    load_chronic_medications,
    load_comorbidity_progression_multipliers,
    load_condition_mortality_smr,
    load_delivery_order_sets,
    load_health_screening_visit_reason,
    load_iv_infusion_defaults,
    load_perinatal_config,
    load_pregnancy_substitutions,
    load_reference_ranges,
    load_single_gene_diseases,
    load_specialty_routing,
    regimen_emetic_risk,
    visit_vitals,
    well_child_vitals,
)
from clinosim.locale.loaders.country_parameters import load_care_practice, load_population_genetics
from clinosim.locale.loaders.demographics import (
    _load_demographics_cached,
    _validate_addresses,
    _validate_demographics,
    _validate_names,
    changes_combined_code,
    drug_code,
    lab_code,
    lab_codes,
    load_addresses,
    load_code_mapping,
    load_demographics,
    load_formatting,
    load_marital_status,
    load_names,
    load_naming_rules,
    load_us_core_demographics,
    map_diagnosis_code,
    map_family_history_code,
)
from clinosim.locale.loaders.fhir_identity import (
    _validate_ambulatory_visit_length,
    load_ambulatory_visit_length,
    load_checkup_questionnaire,
    load_checkup_report_items,
    load_clinic_calendar,
    load_encounter_disposition_defaults,
    load_encounter_type_profiles,
    load_external_organizations,
    load_facility_identity,
    load_identity_config,
    load_practitioner_qualifications,
    resident_insurer_number,
)
from clinosim.locale.loaders.medical_display import (
    department_display,
    department_specialty_snomed,
    hold_reason_change,
    hold_reason_display,
    load_clinician_roles,
    load_department_display,
    load_diet_type_display,
    load_frequency_tokens,
    load_med_terms,
    load_med_terms_ja,
    load_medication_hold_reasons,
    load_occupation_display,
    rehab_discipline_role,
    rehab_session_snomed,
    role_display,
)
from clinosim.locale.loaders.narrative import (
    _load_country_language_map,
    condition_stage_display,
    imaging_exam_table_display,
    lab_display,
    lab_result_display,
    load_allergen_display_dict,
    load_dose_phrase_dict,
    load_drug_display_dict,
    load_fhir_text_translations,
    load_inpatient_subjective_pool,
    load_lab_display,
    load_llm_prompt_labels,
    load_medication_order_phrase_dict,
    load_narrative_archetypes,
    load_narrative_complications,
    load_narrative_display_dict,
    load_narrative_imaging,
    load_narrative_lab_flags,
    load_narrative_labels,
    load_narrative_op_approach,
    load_narrative_op_implants,
    load_narrative_stage_tokens,
    load_procedure_display_dict,
    load_vocabulary,
    narrative_label,
    order_test_display,
    oxygen_device_label,
    prompt_label,
    resolve_localized_display,
    treatment_intent_display,
    vocab_display,
)

__all__ = [
    "_country_dir",
    "_load_country_language_map",
    "_load_demographics_cached",
    "_validate_addresses",
    "_validate_ambulatory_visit_length",
    "_validate_chronic_medications_route_vocabulary",
    "_validate_demographics",
    "_validate_names",
    "load_actuarial_life_table",
    "load_addresses",
    "load_ambulatory_visit_length",
    "load_care_practice",
    "load_chemo_regimens",
    "chemo_orders_of_day",
    "chemo_premedication",
    "regimen_emetic_risk",
    "chemo_regimen_days",
    "load_chronic_age_limits",
    "chronic_followup_interval_months",
    "chronic_visits_max_per_year",
    "load_chronic_followup_interval_overrides",
    "chronic_followup_vitals",
    "visit_vitals",
    "well_child_vitals",
    "load_chronic_followup",
    "load_chronic_medications",
    "drug_code",
    "lab_code",
    "lab_codes",
    "changes_combined_code",
    "map_diagnosis_code",
    "map_family_history_code",
    "load_code_mapping",
    "load_comorbidity_progression_multipliers",
    "load_condition_mortality_smr",
    "load_demographics",
    "department_display",
    "department_specialty_snomed",
    "load_clinician_roles",
    "load_department_display",
    "rehab_discipline_role",
    "rehab_session_snomed",
    "role_display",
    "load_diet_type_display",
    "hold_reason_change",
    "hold_reason_display",
    "load_medication_hold_reasons",
    "load_encounter_disposition_defaults",
    "load_external_organizations",
    "load_checkup_questionnaire",
    "load_checkup_report_items",
    "load_encounter_type_profiles",
    "load_facility_identity",
    "load_formatting",
    "load_frequency_tokens",
    "load_health_screening_visit_reason",
    "load_identity_config",
    "load_clinic_calendar",
    "resident_insurer_number",
    "load_inpatient_subjective_pool",
    "load_iv_infusion_defaults",
    "load_llm_prompt_labels",
    "load_med_terms",
    "load_med_terms_ja",
    "load_marital_status",
    "load_us_core_demographics",
    "load_names",
    "load_naming_rules",
    "load_narrative_archetypes",
    "load_narrative_complications",
    "load_allergen_display_dict",
    "load_drug_display_dict",
    "load_fhir_text_translations",
    "load_narrative_display_dict",
    "load_procedure_display_dict",
    "load_medication_order_phrase_dict",
    "load_dose_phrase_dict",
    "imaging_exam_table_display",
    "order_test_display",
    "load_narrative_imaging",
    "load_vocabulary",
    "narrative_label",
    "oxygen_device_label",
    "prompt_label",
    "vocab_display",
    "load_narrative_lab_flags",
    "condition_stage_display",
    "treatment_intent_display",
    "lab_display",
    "lab_result_display",
    "load_lab_display",
    "load_narrative_labels",
    "load_narrative_op_approach",
    "load_narrative_op_implants",
    "load_narrative_stage_tokens",
    "load_occupation_display",
    "load_delivery_order_sets",
    "load_perinatal_config",
    "load_practitioner_qualifications",
    "load_population_genetics",
    "load_pregnancy_substitutions",
    "checkup_criterion",
    "load_reference_ranges",
    "load_single_gene_diseases",
    "load_specialty_routing",
    "resolve_localized_display",
]


# _load_yaml moved to clinosim/locale/_io.py (hardcoded-review Phase B1)
# and imported at the top of this module.
