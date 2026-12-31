"""Vulture by-design whitelist.

Vulture (https://github.com/jendrikseipp/vulture) reports symbols that
appear unused by static analysis. Many of its findings are legitimate
patterns that must not be deleted: dataclass fields (read through instance
attribute access), Protocol / ABC method signatures dispatched by
duck-typing, symbols consumed only by tests (vulture only scans
``clinosim/``), YAML-driven schema fields populated at load time, and
re-exports through ``__init__.py``.

Each entry below is a reference to a symbol that vulture reports as unused
but the maintainers have decided to keep. Every entry carries a one-line
comment naming the category and the reason. When adding a new entry:

1. Confirm the finding is a genuine false positive (not dead code the
   scanner correctly caught).
2. Add the entry under the correct category section below.
3. If a new category emerges, add a section header explaining what it is.

Referenced from CI as
``vulture clinosim/ .vulture-whitelist.py --min-confidence 60``. Any
finding not covered by this file causes the vulture step of the ``Static checks`` CI job
to fail.

Policy reference:
`docs/design-guides/documentation-and-code-quality-policy.md` §6
(dead-code hygiene).
"""

# The whitelist works by referencing each symbol so vulture treats it as
# "used". Bare identifier references are ambiguous (they can look like
# imports of missing modules), so this file assigns them to a dummy sink
# to make it clear they are intentional references, not real imports.


class _WhitelistSink:
    """Dummy object whose attribute lookups mark symbols as used.

    Vulture treats ``sink.SYMBOL`` as a read of ``SYMBOL``, which is
    exactly what we need to suppress its "unused" finding for that name.
    """

    def __getattr__(self, name: str) -> object:
        return None


_ = _WhitelistSink()


# =============================================================================
# Category A — dataclass / Pydantic fields
# =============================================================================
# Vulture flags every class-body assignment in a dataclass or Pydantic model
# as "unused variable" because it does not model attribute reads through the
# instance. The fields below are all read through their class instances by
# consumers elsewhere in the code, tests, or the FHIR output layer. Deleting
# any of them would change the public data shape.

# ----- clinosim/types/*.py (dataclass-based) -----

# types/clinical.py
_.presenting_symptoms  # types/clinical.py:92
_.admission_diagnosis_code  # types/clinical.py:104
_.admission_diagnosis_system  # types/clinical.py:105
_.working_diagnoses  # types/clinical.py:106
_.diagnosis_correct  # types/clinical.py:111
_.overcalled_diagnoses  # types/clinical.py:113
_.generator_metadata  # types/clinical.py:130
_.author_practitioner_id  # types/clinical.py:148
_.related_procedure_id  # types/clinical.py:149
_.content_type  # types/clinical.py:160
_.generator_config  # types/clinical.py:183
_.document_counts_by_type  # types/clinical.py:187
_.doc_types_enabled  # types/clinical.py:188
_.llm_cost_report  # types/clinical.py:190
_.partial  # types/clinical.py:199

# types/config.py
_.discharge_criteria  # types/config.py:32
_.target_los_multiplier  # types/config.py:33
_.diagnosis_code_system  # types/config.py:36
_.drug_code_system  # types/config.py:37
_.lab_code_system  # types/config.py:38
_.procedure_code_system  # types/config.py:39
_.bedrock_gateway  # types/config.py:56 (StrEnum member)
_.anthropic_direct  # types/config.py:57 (StrEnum member)
_.openai_compatible  # types/config.py:58 (StrEnum member)
_.local  # types/config.py:59 (StrEnum member)
_.timeout_seconds  # types/config.py:62
_.max_tokens_per_run  # types/config.py:67
_.fallback_on_budget_exceeded  # types/config.py:68
_.cache_enabled  # types/config.py:78
_.cache_max_entries  # types/config.py:79
_.cache_persist_to_disk  # types/config.py:80
_.model_config  # types/config.py:113 (Pydantic ConfigDict)
_.clinical_notes  # types/config.py:139
_.disease_modules  # types/config.py:192
_.cif_format  # types/config.py:201

# types/device.py
_.snomed_code  # types/device.py:20
_.placement_indication  # types/device.py:23
_.removal_indication  # types/device.py DeviceRecord, written to the CIF (Issue #3516)

# types/diagnosis.py
_.confirmed  # types/diagnosis.py:24

# types/document.py
_.structured_form_yaml  # types/document.py:76
_.materialized_facts  # types/document.py:171
_.complications_expected  # types/document.py:224
_.scenario_hint  # types/document.py:235
_.llm_replaceable  # types/document.py:236

# types/encounter.py (largest single-file cluster — 47 fields)
_.episode_id  # types/encounter.py:58
_.admitting_physician_id  # types/encounter.py:63
_.discharging_physician_id  # types/encounter.py:64
_.chief_complaint_ja  # types/encounter.py:73 (JP locale field)
_.disease_event_id  # types/encounter.py:74
_.CONSULTATION  # types/encounter.py:114 (StrEnum member)
_.INFECTION_CONTROL  # types/encounter.py:117 (StrEnum member)
_.performed_by  # types/encounter.py:133
_.reference_range  # types/encounter.py:137
_.specimen_note  # types/encounter.py:140
_.refusal_reason  # types/encounter.py:156
_.prescription_id  # types/encounter.py:163
_.reason_condition  # types/encounter.py:192
_.imaging_modality  # types/encounter.py:200
_.imaging_body_site_code  # types/encounter.py:201
_.imaging_views  # types/encounter.py:202
_.imaging_spec_meta  # types/encounter.py:203
_.on_supplemental_oxygen  # types/encounter.py:233
_.oxygen_flow_rate_lpm  # types/encounter.py:234
_.oxygen_delivery_device  # types/encounter.py:235
_.measured_by  # types/encounter.py:237
_.data_source  # types/encounter.py:238
_.news2_score  # types/encounter.py:239
_.feeding  # types/encounter.py:249 (Barthel index component)
_.bathing  # types/encounter.py:250
_.grooming  # types/encounter.py:251
_.dressing  # types/encounter.py:252
_.bowel_control  # types/encounter.py:253
_.bladder_control  # types/encounter.py:254
_.toilet_use  # types/encounter.py:255
_.transfers  # types/encounter.py:256
_.stairs  # types/encounter.py:258
_.braden_total  # types/encounter.py:266 (Braden pressure-ulcer scale)
_.braden_sensory  # types/encounter.py:267
_.braden_moisture  # types/encounter.py:268
_.braden_activity  # types/encounter.py:269
_.braden_mobility  # types/encounter.py:270
_.braden_nutrition  # types/encounter.py:271
_.braden_friction  # types/encounter.py:272
_.morse_total  # types/encounter.py:273 (Morse fall scale)
_.fall_risk_level  # types/encounter.py:274
_.intake_other_ml  # types/encounter.py:284
_.output_drain_ml  # types/encounter.py:286
_.output_other_ml  # types/encounter.py:287
_.vaccine_cvx  # types/encounter.py:302
_.dose_number  # types/encounter.py:306
_.lot_number  # types/encounter.py:307

# types/family_history.py
_.condition_codes  # types/family_history.py:17

# types/hai.py
_.source_device_id  # types/hai.py:23
_.icd10_code  # types/hai.py:24
_.snomed_code  # types/hai.py:25
_.culture_specimen_id  # types/hai.py:28

# types/identity.py (JP マイナンバー / insurance card fields)
_.has_id_card  # types/identity.py:25 (JP マイナンバーカード保有)
_.id_card_linked_to_insurance  # types/identity.py:26 (JP マイナ保険証 登録)
_.member_id  # types/identity.py:36
_.group_symbol  # types/identity.py:37
_.card_acquisition_date  # types/identity.py:50
_.insurance_link_date  # types/identity.py:51
# (types/identity.py:53 `enrollment_on` moved to Category F below — no callers)

# types/imaging.py
_.series_uid  # types/imaging.py:23
_.series_number  # types/imaging.py:24
_.report_id  # types/imaging.py:41
_.findings_text_ja  # types/imaging.py:44 (JP locale field)
_.impression_text_ja  # types/imaging.py:46 (JP locale field)
_.study_instance_uid  # types/imaging.py:60
_.started_datetime  # types/imaging.py:66
_.issued_datetime  # types/imaging.py RadiologyReport (Issue #2999; FHIR reads it via _o)

# types/microbiology.py
_.specimen_snomed  # types/microbiology.py:35
_.quantitation  # types/microbiology.py:41

# types/output.py
_.clinosim_version  # types/output.py:35
_.generation_datetime  # types/output.py:36
_.simulation_period_start  # types/output.py:40
_.simulation_period_end  # types/output.py:41
_.total_patients  # types/output.py
_.total_records  # types/output.py
_.llm_mode  # types/output.py:44
_.cif_schema_version  # types/output.py CIFMetadata field: written to cif/metadata.json through asdict, read by external readers (Issue #4595)
_.nursing_risk_assessments  # types/output.py:67
_.immunizations  # types/output.py:68
_.family_history  # types/output.py:69
_.code_status  # types/output.py:70
_.care_level  # types/output.py:71
_.death_day  # types/output.py:81

# types/patient.py
_.drug_metabolism_rate  # types/patient.py:17 (physiology field)
_.symptom_reporting_bias  # types/patient.py:22
_.dvt_susceptibility  # types/patient.py:24
_.delirium_susceptibility  # types/patient.py:80 (read via getattr in complication risk factors)
_.line1  # types/patient.py:46 (address)
_.line2  # types/patient.py:47
_.phone_primary  # types/patient.py:57
_.email  # types/patient.py:58
_.emergency_contact_name  # types/patient.py:59
_.emergency_contact_phone  # types/patient.py:60
_.emergency_contact_relationship  # types/patient.py:61
_.name_script  # types/patient.py:71
_.controlled  # types/patient.py:81
_.rh_factor  # types/patient.py:132 (blood type Rh)
_.height_cm  # types/patient.py:133
_.weight_kg  # types/patient.py:134
_.employment_status  # types/patient.py:143
_.health_literacy  # types/patient.py:156
_.mother_patient_id  # types/patient.py (read through the CIF dict: cif_writer, FHIR Patient)

# types/population.py
_.discharge_diagnoses  # types/population.py:33
_.was_readmission  # types/population.py:37
_.has_visited_hospital  # types/population.py:70
_.last_disease_id  # types/population.py:74
_.protocol_source  # types/population.py:110

# types/procedure.py
_.procedure_id  # types/procedure.py:23
_.procedure_code_jp  # types/procedure.py:28
_.procedure_code_us  # types/procedure.py:29
_.end_datetime  # types/procedure.py:35
_.duration_minutes  # types/procedure.py:36 (also :79 for another class)
_.procedure_system_key  # types/procedure.py:38 — read by fhir_r4/procedures/procedures.py::_build_procedure to pin SNOMED/LOINC URI on neonatal screens (cycle-2 M2)
_.primary_surgeon_id  # types/procedure.py:39
_.assistant_ids  # types/procedure.py:41
_.estimated_blood_loss_ml  # types/procedure.py:48
_.specimens_sent  # types/procedure.py:49
_.implants_used  # types/procedure.py:50
_.intraop_complications  # types/procedure.py:51
_.preop_diagnosis  # types/procedure.py:54
_.postop_diagnosis  # types/procedure.py:55
_.complication_codes  # types/procedure.py:66
_.session_id  # types/procedure.py:74
_.therapy_type  # types/procedure.py:77
_.patient_participation  # types/procedure.py:82
_.functional_progress  # types/procedure.py:84

# types/staff.py
_.qualification_year  # types/staff.py:21
_.phone  # types/staff.py:23
_.email  # types/staff.py:24
_.name_phonetic  # types/staff.py:30
# (types/staff.py:40 `get_by_id` moved to Category C — called from tests/unit/types/test_staff_types.py)

# types/triage.py
_.acuity_score  # types/triage.py:21
_.chief_complaint_summary  # types/triage.py:22

# ----- clinosim/modules/disease/protocol.py (Pydantic BaseModel) -----
# Pydantic fields — populated from YAML at load time, read through
# `disease_protocol.<field>` by consumers in `patient/`, `enricher/`,
# `narrative/`.
_.mild  # disease/protocol.py:400 (severity variant)
_.moderate  # disease/protocol.py:401
_.severe  # disease/protocol.py:402
_.general  # disease/protocol.py:409 (physical-exam category)
_.cardiovascular  # disease/protocol.py:410
_.respiratory  # disease/protocol.py:411
_.abdominal  # disease/protocol.py:412
_.neurological  # disease/protocol.py:413
_.emergency  # disease/protocol.py:429
_.diet_lifestyle  # disease/protocol.py:430
_.hpi_template  # disease/protocol.py:441
_.physical_exam_findings  # disease/protocol.py:442
_.discharge_instructions  # disease/protocol.py:443
_.only_if_severity  # disease/protocol.py:470
_.model_config  # disease/protocol.py:479 (Pydantic ConfigDict)
_.expected_lab_distributions  # disease/protocol.py:496
_.causes_myocardial_injury  # disease/protocol.py:521

# ----- clinosim/modules/clinical_course/complication_entry.py ComplicationEntry (Pydantic, Issue #4138) -----
# Validated complication-block keys; the protocol keeps the YAML dicts and consumers read them by key.
_.probability_per_day  # ComplicationEntry field (validated yaml key, read by key, #4138)
_.onset_day_range  # ComplicationEntry field (validated yaml key, read by key, #4138)
_.risk_factors  # ComplicationEntry field (validated yaml key, read by key, #4138)
_.parent_complication  # ComplicationEntry field (validated yaml key, read by key, #4138)
_.probability_given_parent  # ComplicationEntry field (validated yaml key, read by key, #4138)
_.sustained_state  # ComplicationEntry field (validated yaml key, read by key, #4138)
_.monitoring_labs  # ComplicationEntry field (validated yaml key, read by key, #4138)

# ----- clinosim/modules/disease/protocol_blocks.py (Pydantic, Issues #4491-#4495) -----
# Validated disease-protocol block keys; the protocol keeps the YAML dicts and consumers read them by key.
_.discharge_refinements  # IcdCodesBlock field (validated yaml key, read by key, #4491)
_.sample_variants  # IcdCodesBlock field (validated yaml key, read by key, #4491)
_.in_hospital_mortality  # OutcomeBenchmarks field (validated yaml key, read by key, #4491)
_.thirty_day_readmission  # OutcomeBenchmarks field (validated yaml key, read by key, #4491)
_.mean_hours  # TimeToSurgery field (validated yaml key, read by key, #4491)
_.sd_hours  # TimeToSurgery field (validated yaml key, read by key, #4491)
_.procedure_mapping_key  # ProcedureOverride field (validated yaml key, read by key, #4491)
_.typical_duration_minutes  # ProcedureOverride field (validated yaml key, read by key, #4491)
_.postoperative_pain_level  # ProcedureOverride field (validated yaml key, read by key, #4491)
_.time_to_surgery  # ProcedureOverride field (validated yaml key, read by key, #4491)
_.by_diagnosis  # ProcedureBlock field (validated yaml key, read by key, #4491)
_.mild_multiplier  # SeverityModifier field (validated yaml key, read by key, #4492)
_.moderate_multiplier  # SeverityModifier field (validated yaml key, read by key, #4492)
_.severe_multiplier  # SeverityModifier field (validated yaml key, read by key, #4492)
_.add_labs  # OrderDayStep field (validated yaml key, read by key, #4493)
_.add_imaging  # OrderDayStep field (validated yaml key, read by key, #4493)
_.titration_range  # TreatmentStart / SupportiveItem field (validated yaml key, read by key, #4493, #4494)
_.adjusts_active  # TreatmentStart field (validated yaml key, read by key, #4493)
_.complication_treatment  # TreatmentDayStep field (validated yaml key, read by key, #4493)
_.order_modifications  # CourseArchetype field (validated yaml key, read by key, #4493)
_.treatment_modifications  # CourseArchetype field (validated yaml key, read by key, #4493)
_.locale_detail  # SupportiveItem field (validated yaml key, read by key, #4494)
_.permissive_hypertension  # SupportiveItem field (validated yaml key, read by key, #4494)
_.admission_orders  # OrderProtocolsBlock field (validated yaml key, read by key, #4494)
_.daily_monitoring  # OrderProtocolsBlock field (validated yaml key, read by key, #4494)
_.positive_lr  # LikelihoodRatioLongPair field (validated yaml key positive_LR, read by key, #4494)
_.negative_lr  # LikelihoodRatioLongPair field (validated yaml key negative_LR, read by key, #4494)
_.diagnosis_progression  # DiagnosticBlock field (validated yaml key, read by key, #4494)
_.time_window_hours  # ReperfusionEligibility field (validated yaml key, not read, #4495)
_.contraindications  # ReperfusionEligibility field (validated yaml key, not read, #4495)
_.blood_product  # DrugEntry field (documentation key; the pregnancy class rules decide, #5083)
_.loading_dose  # DrugEntry field (validated yaml key, read by key, #4495)
_.start_dose  # DrugEntry field (validated yaml key, read by key, #4495)
_.start_after_hours  # DrugEntry field (validated yaml key, read by key, #4895)
_.dapt_addon  # DrugEntry field (validated yaml key, read by key, #4495)
_.pre_incision_minutes  # DrugEntry field, read by key by order/engine.py (Issue #5261)
_.pregnancy_safe  # DrugEntry field (documentation key; the pregnancy class rules decide, #5083)
_.eligibility  # DrugEntry field (documentation key; the pregnancy class rules decide, #5083)
_.continue_at_discharge  # DrugBlockSettings field (validated yaml key, read by key, #4495)
_.select  # DrugBlockSettings field (validated yaml key, read by key, #4495)
_.start_timing  # DrugBlockSettings field (validated yaml key, not read, #4495)

# ----- clinosim/modules/disease/traits.py + acuity.py (Pydantic / derived sets, Issue #4499) -----
_.emergency_priority  # DiseaseTraits field, read by name through acuity.DiseasesWithTrait("emergency_priority") (#4499)
_.CRITICAL_MONITORING_DISEASES  # acuity public name kept for readers outside clinosim/ (tests); derived from the trait (#4499)

# ----- clinosim/codes/sources.py UpstreamFile (Pydantic, Issue #4952) -----
# `retrieval_date` is a manifest fact validated at load time and read by readers of the manifest (the date a file was taken).
_.retrieval_date

# ----- clinosim/modules/newborn/engine.py _MetabolicScreen (Pydantic, Issue #4424) -----
_.procedure_outcome  # validated yaml key, read through load_newborn_config() dict access
_.result_pass  # validated yaml key, read through load_newborn_config() dict access
_.result_refer  # validated yaml key, read through load_newborn_config() dict access

# ----- clinosim/modules/triage/engine.py (Pydantic BaseModel, Issue #2564) -----
# Schema fields of the YAML validation model; callers read the raw dict.
_.triage_systems  # triage/engine.py TriageProtocols
_.arrival_modes  # triage/engine.py TriageProtocols
_.severity_to_triage_distribution  # triage/engine.py TriageProtocols
_.arrival_mode_base_distribution  # triage/engine.py TriageProtocols
_.resource_rule  # reference-YAML model field (Issue #2864)
_.admitted_ed_stay_minutes  # reference-YAML model field (Issue #3243)
_.level_by_count  # reference-YAML model field (Issue #2864)
_.exempt  # modules/drug_safety/_models.py _InteractionRule (Pydantic field; read from the YAML dict in engine._exempt, Issue #3003)
_.p2y12_order_dose  # modules/drug_safety/_models.py _TripleTherapyPlan (Pydantic field; read from the YAML dict in engine.acs_plan_p2y12_alternative, Issue #3234)
_.p2y12_order_frequency  # modules/drug_safety/_models.py _TripleTherapyPlan (Pydantic field; read from the YAML dict in engine.acs_plan_p2y12_alternative, Issue #3234)
_.not_for_classes  # modules/drug_safety/_models.py _Indication (Pydantic field; read from the YAML dict in engine.suggest_alternative, Issue #3234)
_.parenteral_routes  # reference-YAML model field (Issue #2864)
_.non_resource_procedures  # reference-YAML model field (Issue #2864)

# ----- clinosim/locale/loaders/fhir_identity.py ClinicCalendar (Pydantic, Issue #3018) -----
# Schema fields of the clinic-calendar YAML model; clinic_calendar.py reads the dumped dict.
_.from_year  # ClinicCalendar federal fixed holiday
_.fixed  # ClinicCalendar federal_holidays
_.nth_weekday  # ClinicCalendar federal_holidays
_.closed_weekdays  # ClinicCalendar
_.closed_periods  # ClinicCalendar
_.holidays  # ClinicCalendar
_.holidays_source  # ClinicCalendar (id of the upstream file that lists the public holidays)
_.federal_holidays  # ClinicCalendar

# ----- clinosim/modules/nursing/engine.py (Pydantic BaseModel, Issue #2565) -----
# Schema fields of the YAML validation model; callers read the raw dict.
_.adl_categories  # nursing/engine.py NursingAssessment
_.risk_assessments  # nursing/engine.py NursingAssessment
_.disease_specific_nursing_focus  # nursing/engine.py NursingAssessment
_.baseline  # nursing/engine.py NursingAssessment
_.focus  # nursing/engine.py _NursingFocus
_.interventions  # nursing/engine.py _NursingFocus

# ----- clinosim/modules/observation/_reference_models.py (nursing_scores.yaml, Issue #5169) -----
# Schema fields of the YAML validation model; callers read the raw dict.
_.sensory_by_avpu  # observation/_reference_models.py _Braden
_.history_age_without_stay_answer  # observation/_reference_models.py _Morse

# ----- clinosim/modules/antibiotic/_narrow_dose_defaults.py (narrow_dose.yaml, Issue #5170) -----
_.default_regimen  # antibiotic/_narrow_dose_defaults.py _NarrowDoseFile

# ----- clinosim/modules/allergy/engine.py (Pydantic BaseModel, Issue #2567) -----
# Schema fields of the YAML validation models; callers read the raw dict.
_.boost_category  # allergy/engine.py AllergenConfig
_.boost_weight_bonus  # allergy/engine.py AllergenConfig
_.common_reactions  # allergy/engine.py AllergenConfig
_.country_codes  # allergy/engine.py _Allergen (read from the raw dict in country_allergen_code, Issue #3128)
_.cross_reactivity  # allergy/engine.py AllergenConfig
_.nka  # allergy/engine.py AllergenConfig
_.polyallergy  # allergy/engine.py AllergenConfig
_.probability_given_any_allergy  # allergy/engine.py AllergenConfig
_.trigger_allergen_codes  # allergy/engine.py AllergenConfig

# ----- clinosim/modules/imaging/engine.py (Pydantic BaseModel, Issue #2568) -----
# Schema fields of the YAML validation models; callers read the raw dict.
_.dicom_code  # imaging/engine.py _Modality
_.report_read_minutes  # imaging/engine.py _Modality (Issue #2999; read from the raw dict)
_.jp_k_code  # imaging/engine.py _ProcedureCodes
_.procedure_codes  # imaging/engine.py _BodySite

# ----- clinosim/modules/order/panel_grouping.py (Pydantic BaseModel, Issue #2569) -----
# Schema field of the YAML validation model; callers read the raw dict.
_.min_components  # order/panel_grouping.py _Panel

# ----- clinosim/modules/hai/engine.py (Pydantic BaseModel, Issue #2571) -----
# Schema fields of the YAML validation models; callers read the raw dict.
_.hai_organisms  # hai/engine.py HaiOrganisms
_.hai_rates  # hai/engine.py HaiRates
_.hai_codes  # hai/engine.py HaiCodes

# ----- clinosim/modules/document/reference_data_loaders.py (Pydantic BaseModel, Issue #2572) -----
# Schema fields of the YAML validation models; callers read the raw dict.
_.nursing_diagnoses  # document/reference_data_loaders.py _NursingContentEntry
_.care_plan  # document/reference_data_loaders.py _NursingContentEntry
_.patient_education  # document/reference_data_loaders.py _NursingContentEntry
_.acute_disease  # document/reference_data_loaders.py NursingContent
_.chronic_icd10  # document/reference_data_loaders.py NursingContent

# ----- clinosim/modules/encounter/protocol.py (Pydantic BaseModel) -----
# Narrative template language maps (subjective / objective / assessment /
# plan / chief_complaint / hpi / physical_exam / ed_workup_summary /
# disposition; Issue #2507) — read from the raw YAML dict by
# `modules/document/narrative/*` consumers.
_.subjective  # encounter/protocol.py:27
_.objective  # encounter/protocol.py:28
_.assessment  # encounter/protocol.py:29
_.plan  # encounter/protocol.py:30
_.general  # encounter/protocol.py:34 (physical-exam categories)
_.cardiovascular  # encounter/protocol.py:35
_.respiratory  # encounter/protocol.py:36
_.abdominal  # encounter/protocol.py:37
_.neurological  # encounter/protocol.py:38
_.musculoskeletal  # encounter/protocol.py:39
_.psychiatric  # encounter/protocol.py (EdPhysicalExam; read by name in the ED note exam renderer)
_.skin  # encounter/protocol.py (EdPhysicalExam; read by name in the ED note exam renderer)
_.heent  # encounter/protocol.py (EdPhysicalExam; read by name in the ED note exam renderer)
_.chief_complaint  # encounter/protocol.py:50
_.hpi  # encounter/protocol.py:51
_.physical_exam  # encounter/protocol.py:52
_.ed_workup_summary  # encounter/protocol.py:53
_.disposition  # encounter/protocol.py:54
_.common_triage_levels  # encounter/protocol.py:55
_.outpatient_soap_template  # encounter/protocol.py:66
_.ed_note_template  # encounter/protocol.py:67
_.ed_triage_template  # encounter/protocol.py:68
_.model_config  # encounter/protocol.py:85 (Pydantic ConfigDict)
_.icd10_code  # encounter/protocol.py:88
_.requires_chronic_prefix  # encounter/protocol.py:95 (YAML schema field; read from the spec dict in simulator/phases/_ed_slot.py)
_.without_conditions  # encounter/protocol.py (_ImagingRedFlag; read from the spec dict by has_imaging_red_flag, Issue #3238)
_.required_if  # encounter/protocol.py (_WorkupImaging; read from the spec dict by has_imaging_red_flag, Issue #3238)

# ----- clinosim/modules/facility/hospital_state.py (dataclass) -----
# Hospital-operational-state fields — read by scheduler / enricher /
# `add_to_queue` (indirect via `getattr(self, f"{resource}_queue")`) and
# by `tests/unit/modules/order/test_order_queue_replay.py` via `hs.<field>` direct
# reads. Vulture cannot see the `getattr` indirection; the direct
# reads in tests satisfy some but not all of these — whitelist covers
# the remainder.
_.lab_queue  # facility/hospital_state.py:58 (indirect via getattr in add_to_queue)
_.ct_queue  # facility/hospital_state.py:59 (indirect via getattr in add_to_queue)
_.mri_queue  # facility/hospital_state.py:60
_.xray_queue  # facility/hospital_state.py:61
_.ultrasound_queue  # facility/hospital_state.py:62
_.or_queue  # facility/hospital_state.py:63
_.ed_crowding  # facility/hospital_state.py:40
_.nursing_staff  # facility/hospital_state.py:45 (also read as attribute at :67)
_.pharmacy_staff  # facility/hospital_state.py:46 (also read as attribute at :68, :76)
# Symmetric queue-management method — public API on HospitalState
# (documented in facility/README.md). Currently no live caller after
# `simulator/des_engine.py` was removed as orphan; kept for the
# add_to_queue / release_from_queue pairing so downstream code can
# still model resource release deterministically.
_.release_from_queue  # facility/hospital_state.py:221


# =============================================================================
# Category B — Protocol / ABC method signatures dispatched by duck-typing
# =============================================================================
# The abstract method on the base class and each concrete implementation
# are all reachable through the Protocol / ABC interface — vulture sees
# only the interface, not the dispatch. Deleting any single method would
# break the interface contract.

# LLM service provider interface: base class + 3 concrete implementations.
_.check_health  # llm_service/providers/base.py:42 (ABC method)
_.check_health  # llm_service/providers/bedrock.py:130 (concrete)
_.list_models  # llm_service/providers/bedrock.py:147 (concrete)
_.check_health  # llm_service/providers/mock.py:49 (concrete)
_.list_models  # llm_service/providers/mock.py:52 (concrete)
_.check_health  # llm_service/providers/ollama.py:76 (concrete)
_.list_models  # llm_service/providers/ollama.py:85 (concrete)

# LLM service: mock provider observability attributes for test assertions.
_.last_prompt  # llm_service/providers/mock.py:20 (set at :34)
_.last_system_prompt  # llm_service/providers/mock.py:21 (set at :35)

# LLM service prompt registry: probe method used by callers deciding
# whether to render a prompt at all.
_.has  # llm_service/prompt_registry.py:137

# FHIR labs coding-package: multi-class specimen-material coding surface.
# Each class holds its own `specimen_material_cs_uri` / `_display` because
# JP-CLINS profile requires per-context coding; called through the class
# selected at emit time. Vulture reports each as "unused method" because
# no single call-site touches all of them.
_.specimen_material_cs_uri  # fhir_r4/labs/coding_package.py:295
_.specimen_material_display  # fhir_r4/labs/coding_package.py:301
_.specimen_material_cs_uri  # fhir_r4/labs/coding_package.py:333
_.specimen_material_display  # fhir_r4/labs/coding_package.py:337
_.specimen_material_cs_uri  # fhir_r4/labs/coding_package.py:477
_.specimen_material_display  # fhir_r4/labs/coding_package.py:480
# Country-profile named implementations (Issue #3144): registered with
# @register_implementation and called through clinosim.country_profile
# .implementation(kind, country), which reads them from the registry dict.
_._esi_scale  # modules/triage/engine.py (triage_scale "esi")
_._loinc_lab_coding  # fhir_r4/labs/coding_strategy.py (lab_coding "loinc")
_._profile_drug_system  # codes/drugs.py (drug_system "profile_code_system")
_._catalog_drug_order_code  # modules/order/engine.py (drug_order_code "catalog_code")
# JP country package (clinosim/countries/jp/, Issue #3194).
_.JPIdentityProvider  # countries/jp/identity_provider.py (identity_provider "jp")
_.jtas_scale  # countries/jp/triage.py (triage_scale "jtas")
_.jp_clins_lab_coding  # countries/jp/lab_coding.py (lab_coding "jp_clins")
_.jp_drug_system  # countries/jp/drug_system.py (drug_system "jp_code_format")
_.jp_route_product  # countries/jp/drug_order_code.py (drug_order_code "jp_route_product")
_.jp_copay_rule  # countries/jp/copay.py (copay_rule "jp_age_income")


# =============================================================================
# Category C — Test-only public API
# =============================================================================
# Vulture only scans `clinosim/`; it does not see uses from `tests/`.
# Each entry below is used by one or more test files (verified by grep
# across `tests/`).

_.create_test_patient  # modules/patient/test_patient.py:17 (tests/unit/test_patient.py)
_.build_narrative_context  # modules/document/narrative/context.py:12 (tests/unit/modules/document/narrative/test_context.py)
_.run_benchmarks  # modules/validator/benchmarks.py:69 (tests/e2e/test_beta.py)
_.reset_for_test  # log.py:177 (test-only hook for log-buffer reset)
_._reset_for_test  # audit/registry.py:40 (test-only hook for registry reset)
_.get_by_id  # types/staff.py:40 (used in tests/unit/types/test_staff_types.py)
_.REPLACED_STOP_REASONS  # modules/order/stop_marker.py (tests/invariants/rules/replaced_stop_named_by_successor.py, Issue #4614)
_.stop_reason_class  # modules/order/stop_marker.py (tests/unit/modules/order/test_replaced_stop_link_4614.py, Issue #4614)
_.hours_for  # modules/encounter/temporal_allowances.py TemporalAllowance (tests/invariants/temporal.py, Issue #3983)
# Country profile API (Issue #3140, step 1 of the country-profile migration):
# tests/unit/core/test_country_profile_3140.py reads it now; production readers
# arrive in the later migration steps.
_.name_order  # country_profile.py _Formats
_.date_format  # country_profile.py _Formats
_.time_format  # country_profile.py _Formats
_.datetime_format  # country_profile.py _Formats
_.timezone  # country_profile.py CountryProfile
_.uses  # country_profile.py CountryProfile.uses
_.feature  # country_profile.py CountryProfile.has_feature


# =============================================================================
# Category D — Test-referenced constants
# =============================================================================
# Module-scope constants imported and asserted by unit tests. Not called
# from production code by name (production accesses via the string value),
# but the tests need the symbolic name for readability.

_.RADIOLOGY_DR_ID_PREFIX  # fhir_r4/labs/diagnostic_report.py:54 (tests/unit/output/test_fhir_radiology_dr.py imports)
_.ABX_NARROW_SUFFIX  # modules/antibiotic/engine.py:52 (tests/unit/modules/antibiotic/test_antibiotic_id_length.py imports)
_.ICD_COUGH  # modules/diagnosis/nonspecific_codes.py:33 (tests/unit/simulator/test_r05_cough_not_wrong_diagnosis.py)
_.ARCHETYPE_EXPRESSION_VARS  # modules/clinical_course/modifier_conditions.py (tests/unit/modules/clinical_course/test_archetype_modifiers.py)
_._evaluate_archetype_condition  # modules/clinical_course/engine.py: one archetype condition through the registry (tests/unit/modules/clinical_course/test_archetype_modifiers.py, Issue #4489)
_.evaluate_condition  # modules/disease/severity.py public API: one severity-modifier condition (tests/unit/modules/disease/test_severity_modifiers.py, Issue #4489)
_.KNOWN_MODIFIER_CONDITIONS  # modules/disease/severity.py: every accepted severity-modifier name, derived from the registry (tests/unit/modules/disease/test_severity_modifiers.py, Issue #4489)

# session-88j: hedging helpers only called from tests today (template
# generator will consume them in a follow-up PR when the hedging
# language layer is wired end-to-end into the composer).
_.hedged_phrase  # modules/document/narrative/_hedging.py:34 (tests/unit/modules/document/narrative/test_hedging.py imports)
_.has_topic  # modules/document/narrative/_hedging.py:87 (same test file)

# session-88j Phase B: JA localizer helpers exported for future use —
# risk-level / Barthel-band tokens appear in narrative context payloads
# but no code path renders them yet. Tests pin the mapping so a future
# consumer inherits an already-validated behavior.
_._localize_risk_level_ja  # modules/document/narrative/replacement_strategy.py:234 (tests/unit/modules/document/test_narrate_context_localization_ja.py imports)
_._localize_barthel_band_ja  # modules/document/narrative/replacement_strategy.py:239 (same test file)


# =============================================================================
# Category E — Attributes set by simulator, read by output / eval layer
# =============================================================================
# The simulator writes these fields onto Patient / Encounter / Order
# objects. Vulture flags them as "unused attribute" because the reads
# happen in a different module — typically the FHIR output builders,
# audit axes, or eval reporters — through attribute access on the
# serialised dataclass, or through `getattr(...)` in a generic serialiser.
# Deleting any of these fields would silently drop data from the output.

# Simulator writes chief_complaint_ja / disease_event_id / physician IDs
# onto encounters at simulation time; the FHIR builder in
# `modules/output/fhir_r4/encounters/` reads them.
_.chief_complaint_ja  # simulator/emergency.py:93
_.admitting_physician_id  # simulator/emergency.py:301
_.discharging_physician_id  # simulator/emergency.py:302
_.chief_complaint_ja  # simulator/inpatient.py:226
_.discharging_physician_id  # simulator/inpatient.py:496
_.admitting_physician_id  # simulator/inpatient.py:497
_.discharging_physician_id  # simulator/inpatient.py:538
_.chief_complaint_ja  # simulator/outpatient.py:94
_.admitting_physician_id  # simulator/outpatient.py:277
_.discharging_physician_id  # simulator/outpatient.py:278

# Simulator tracks first-visit status for enricher / diagnosis logic.
_.has_visited_hospital  # simulator/engine.py:404
_.has_visited_hospital  # simulator/helpers.py:108
_.last_disease_id  # simulator/helpers.py:114

# Diagnosis engine sets confirmation flag consumed downstream by FHIR builder.
_.confirmed  # modules/diagnosis/engine.py:144

# Imaging engine sets series UID for DICOM identifier chain.
_.series_uid  # modules/imaging/engine.py:560

# Observation enrichers write derived fields.
_.materialized_facts  # modules/document/narrative/passes.py:265
_.quantitation  # modules/observation/microbiology.py:196
_.news2_score  # modules/observation/nursing_enricher.py:43


# =============================================================================
# Category F — DELETE candidates, pending removal in a follow-up PR
# =============================================================================
# These are the symbols that appear to be genuinely unused after grep
# verification across `clinosim/` and `tests/` — no consumers, no test
# coverage, no re-exports through `__init__.py`. They are temporarily
# whitelisted here so this PR can establish the vulture guardrail without
# also shipping code deletions.
#
# **Follow-up PR removes both the symbols below AND their entries here.**
# See the "Delete candidates" section of the vulture-scan review report.

# Dead functions (no callers found in either clinosim/ or tests/):
_.load_terminology  # locale/loader.py:188 (only README mention; API-doc drift)
_.load_formatting  # locale/loader.py:206 (only README mention; API-doc drift)

_.get_default_cache  # modules/document/narrative/cache.py:133
_.calculate_imaging_result_time  # modules/order/engine.py:555 (49 LOC; only README mention)
_.format_lab_trends  # modules/output/hospital_course_extractor.py:561 (21 LOC; only README mention)
_.run_consistency_checks  # modules/validator/consistency.py:55 (28 LOC; only README mention)
_._generate_name  # modules/staff/engine.py:324 (5 LOC; shadowed by _generate_name_pair)

# Dead methods on live classes:
_.from_config_file  # modules/llm_service/engine.py:256 (superseded by factory.build_from_config_file)
_._resolve_daily_trajectory  # modules/document/narrative/template_generator.py:2545
_.override  # types/config.py:245 (SimulatorConfig.override, no callers)
_.enrollment_on  # types/identity.py:53 (no callers)

# Dead classes:
_.DailyTrajectoryEntry  # modules/disease/protocol.py:446 (only referenced in a comment)
_.ResidentLike  # modules/identity/base.py:21 (Protocol never annotated on any function param)
_.DESEngine  # simulator/des_engine.py:87 (245 LOC unused DES engine)

# DESEngine's internal attributes / methods — deleted with the class.
_.event_id  # simulator/des_engine.py:31 (DESEngine.event_id)
_.event_id  # simulator/des_engine.py:60
_.pending_labs  # simulator/des_engine.py:82
_.pending_imaging  # simulator/des_engine.py:83
_.scenario_step  # simulator/des_engine.py:84
_.completed_records  # simulator/des_engine.py:105
_.seed_events  # simulator/des_engine.py:112

# Dead locals inside live functions (unused assignments not caught by ruff F841
# because they land on class body or module level rather than function local).
_.hours  # benchmarks/sepsis.py:43 (100 % confidence)
_.n_positive  # benchmarks/harness.py:32
_.cohort_filter  # audit/registry.py:20
_.per_event_check  # audit/registry.py:21
_.population_size  # simulator/memoize.py:118
_.clinosim_git_commit  # simulator/enumerate.py:439
_.total_patients  # simulator/enumerate.py:444
_.cache_hit  # llm_service/engine.py:206
_.alt_arch  # modules/document/narrative/template_generator.py:2534
_.identifier  # fhir_r4/labs/coding_package.py:201
_.result_id  # fhir_r4/labs/coding_package.py:204
_.value_set_url  # fhir_r4/labs/coding_package.py:263

# Dead dataclass field:
_.metric  # modules/validator/benchmarks.py:19
_.deviation_pct  # modules/validator/benchmarks.py:24 (also :35 attribute)
_.check_name  # modules/validator/consistency.py:25 (part of delete with run_consistency_checks)

# mpmath.mp.prec — module-level side-effect assignment. mpmath reads .prec
# internally when log/exp/cos/etc are called; vulture does not know this
# and would delete our determinism precision configuration.
_.prec  # determinism.py:91 (mpmath state, cross-platform determinism)

# lab_timeseries helpers — consumed via lazy `from clinosim.modules...
# import` inside `_render_lab_trend_today` / `_render_lab_carry_forward`
# in `replacement_strategy.py`. Vulture only sees module-top imports.
_.latest_by_lab_name  # document/narrative/lab_timeseries.py:96
_.lab_trend  # document/narrative/lab_timeseries.py:188

# load_allergens — public API consumed by tests + README + internal call
# at engine.py:153; vulture (60% confidence) misses the internal call
# because #942 refactor also added load_allergen_config as a sibling.
# Kept as the documented public entrypoint for allergen-catalog loading.
_.load_allergens  # modules/allergy/engine.py:134


# Issue #957: Encounter.service_line consumed via _o(encounter, "service_line",
# "") in modules/document/engine.py::_effective_outpatient_loinc. Vulture only
# sees the dataclass field declaration + the direct assignment site in
# simulator/outpatient.py and misses the getattr-style consumer.
_.service_line  # types/encounter.py + simulator/outpatient.py (read via _o() in document/engine.py)

# META #957 Incr 1: TemporalStatePeriod public API. Vulture flags these
# because the FHIR emit consumer walks the record dict via get_attr_or_key
# (not attribute access), unit tests reach these via getattr-style access,
# and `overlaps_year` is currently only consumed by tests + is preserved
# as public API for the state-period framework (cancer / warfarin course
# generators in later increments will use it).
_.period_seq  # types/patient.py::TemporalStatePeriod — read via dict access in FHIR emit + tests
_.overlaps_year  # types/patient.py::TemporalStatePeriod — public API + used by tests
_.has_active_state  # types/population.py::PersonRecord — public convenience wrapper + used by tests

# ----- clinosim/modules/drug_safety (Issue #1066) -----
# audit_drug_safety is a public API for verify_medical_stats.py + tests;
# vulture flags it because no production call site imports it (verify_medical_stats
# imports check_pair directly, and the audit plug-in is invoked from the
# forthcoming AD-60 registry work — see docs/superpowers/specs/2026-09-03-drug-safety-module-design.md).
_.audit_drug_safety  # modules/drug_safety/audit.py:30

# AlternativeDrug.source_path — YAML provenance carried on every alternative
# pick. Read by tests + a future audit path that traces which YAML block
# supplied each substitute. Kept as documented public data-carrier field.
_.source_path  # modules/drug_safety/engine.py::AlternativeDrug

# SafetySkipEntry dataclass fields consumed via ``_o(entry, "<field>", …)``
# (get_attr_or_key) in ``modules/document/narrative/context.py::_build_safety_skips``.
# Attribute-access reads were replaced with the ``_o`` helper in Issue #1431
# so the same builder accepts both attribute-shaped inputs (in-process
# ``SafetySkipEntry`` from simulation) and dict-shaped inputs (JSON-hydrated
# CIF read from disk by ``passes.NarrativePass``). Vulture only sees the
# dataclass field declarations + write sites in outpatient.py / discharge_rx.py
# / drug_safety and misses the ``_o``-style consumer.
_.candidate_drug_ja  # modules/drug_safety/verdict.py::SafetySkipEntry — read via _o() in narrative/context.py
_.active_conflict_ja  # modules/drug_safety/verdict.py::SafetySkipEntry — read via _o() in narrative/context.py
_.substituted_with  # modules/drug_safety/verdict.py::SafetySkipEntry — read via _o() in narrative/context.py
_.substituted_with_ja  # modules/drug_safety/verdict.py::SafetySkipEntry — read via _o() in narrative/context.py
_.context_hint  # modules/drug_safety/verdict.py::SafetySkipEntry — read via _o() in narrative/context.py
_.stopped_on_day  # modules/drug_safety/verdict.py::SafetySkipEntry — read via _o() in narrative/context.py

# Issue #1564 Phase 1: snapshot of pids present at the end of
# `generate_initial_population`. Field is consumed by (a) unit tests
# in `tests/unit/modules/population/test_newborn_registration_1564.py`
# and (b) a follow-up PR within Phase 1 that iterates the initial
# cohort separately from mid-sim additions (newborns). Vulture only
# scans `clinosim/`, so the test-only consumer is invisible to it.
_.initial_person_ids  # modules/population/engine.py::PopulationRegistry — read via tests + follow-up newborn event pass

# Phase 1 longitudinal subsystem (Issue #1695) — YearSnapshot dataclass
# fields written by Phase 2 (Markov → chronic_stages) and Phase 3 (event →
# new_complications / med_additions / med_removals). Serialised to CIF
# via asdict() so vulture's call-graph scan does not see them, but
# downstream readers (narrative, audit) consume them through the dict
# form. See docs/superpowers/specs/2026-10-20-longitudinal-state-evolution-design.md §4.1.
_.chronic_stages  # modules/longitudinal/snapshot.py::YearSnapshot — written by Phase 2 Markov
_.new_complications  # modules/longitudinal/snapshot.py::YearSnapshot — written by Phase 3 event
_.med_additions  # modules/longitudinal/snapshot.py::YearSnapshot — written by Phase 3 event
_.med_removals  # modules/longitudinal/snapshot.py::YearSnapshot — written by Phase 3 event

# Issue #1699: PatientProfile.perinatal_history — populated by
# simulator/perinatal.py::_build_newborn_patient with Z38.0 + sampled
# P-chapter codes (preterm / RDS / jaundice). Downstream readers
# (narrative birth-history summary, audit) consume it; FHIR Condition
# emit does NOT walk it (Z38 lives on Encounter.diagnosis; P-chapter
# codes are perinatal lineage, not chronic problem-list items).
_.perinatal_history  # types/patient.py::PatientProfile — populated by perinatal._build_newborn_patient

# Phase 3 longitudinal — EventSpec + RateModifierWhen pydantic fields.
# event_name is yaml provenance (humans read it in logs / audit; the
# engine dispatches via emits_icd + attribute_id). model_post_init is a
# Pydantic lifecycle hook called by pydantic itself at construction time.
_.event_name  # modules/longitudinal/patterns/event.py::EventSpec — yaml provenance / audit label
_.model_post_init  # modules/longitudinal/patterns/event.py::RateModifierWhen — pydantic lifecycle hook

# META #1792 Phase 1a — drug identity catalog public API. The loader
# functions and the DrugIdentity.display_for helper are called from
# tests under tests/unit/codes/test_drugs_catalog_1792.py and will be called
# from downstream migration PRs (chronic_medications yaml, drug_substitution
# yaml, disease yaml discharge_oral). Vulture only scans clinosim/, so
# the test-only consumers are invisible to it; the migration PRs will
# turn these into regular in-production call sites.
_.resolve_drug  # codes/drugs.py — public API consumed by tests + Phase 2+ migration PRs
_.get_drug  # codes/drugs.py — public API consumed by tests + Phase 2+ migration PRs
_.all_drug_ids  # codes/drugs.py — public API consumed by tests + integrity audit
_.display_for  # codes/drugs.py::DrugIdentity — public API consumed by tests + Phase 2+ callers

# Phase 3.β.6 — stage → SNOMED catalog loader. ``all_stage_labels`` is
# the audit-side API used by tests + future integrity checks that
# cross-reference every registered stage against the activator's
# severity ladder. Vulture only scans clinosim/ so the test consumer
# is invisible.
_.all_stage_labels  # codes/stage_to_snomed.py — audit/integrity API

# Phase 3.β.3 — oxygen device-mode → SNOMED catalog loader. Audit-side
# API invisible to vulture (tests are not scanned).
_.all_device_modes  # codes/oxygen_device_to_snomed.py — audit/integrity API

# Phase 3.β.2 — blood-group ABO/Rh → SNOMED catalog loader. Audit-side
# APIs invisible to vulture (tests are not scanned).
_.all_abo_keys  # codes/blood_group_to_snomed.py — audit/integrity API
_.all_rh_keys  # codes/blood_group_to_snomed.py — audit/integrity API

# Phase 3.β.4 — encounter-type → SNOMED catalog loader. Audit-side API
# invisible to vulture (tests are not scanned).
_.all_encounter_types  # codes/encounter_type_to_snomed.py — audit/integrity API

# Phase 3.β.5 / #1815 — CCHD screening-site → SNOMED catalog loader.
# Audit-side API invisible to vulture (tests are not scanned).
_.all_cchd_sites  # codes/cchd_site_to_snomed.py — audit/integrity API

# hardcoded-review Phase A10 — LLMTaskType enum values dispatched
# through yaml. CLINICAL_JUDGMENT and CONSISTENCY_REVIEW are referenced
# in `clinosim/modules/llm_service/reference_data/task_categories.yaml`
# (loader-based dispatch) and in test fixtures (which vulture doesn't
# scan). The provider-selection code paths will call them via
# `LLMTaskType(<yaml string>)` at runtime once the judgment path lands.
_.CLINICAL_JUDGMENT  # llm_service/engine.py::LLMTaskType — yaml-dispatched enum value
_.CONSISTENCY_REVIEW  # llm_service/engine.py::LLMTaskType — yaml-dispatched enum value
_.antibiotic_start_day  # modules/clinical_course/complication_risk_conditions.py (read via getattr in resolve_context_condition)
_.disposition_by_severity  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in simulator/emergency.py)
_.by_chronic_prefix  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in simulator/emergency.py)
_.max_triage_level  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in triage/engine.py)
_.min_triage_level  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in triage/engine.py)
_.admitted_with_inpatient_unit  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in phases/_ed_slot.py)
_.locale_frequency  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in simulator/emergency.py, Issue #3012)
_.locale_dose  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in prescription_dose, Issue #3594)
_.locale_drug_id  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in screening_visit_spec, Issue #4694)
_.min_age_years  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in simulator/emergency.py, Issue #3594)
_.country_overrides  # modules/order/pediatric_dose.py (Pydantic field; read from the YAML dict in pediatric_order_name, Issue #3012)
_.max_age_days  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in phases/_ed_slot.py and procedure/engine.py, Issue #3063)
_.neonatal_drugs  # modules/order/pediatric_dose.py (Pydantic field; read from the YAML dict in _neonatal_band, Issue #3063)
_.withheld_below_age_months  # modules/order/pediatric_dose.py (Pydantic field; read from the YAML dict in pediatric_order_name, Issue #3829)
_.pediatric_substitutes  # modules/order/pediatric_dose.py (Pydantic field; read from the YAML dict in substitute_for_child, Issue #5259)
_.incidence_per_1000_births  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in phases/_ed_slot.py, Issue #3063)
_.procedures_by_age_days  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in simulator/emergency.py, Issue #3063)
_.triage_temperature_c  # modules/encounter/protocol.py (Pydantic field; read from the YAML dict in simulator/emergency.py, Issue #3063)
_.order_code_system  # types/encounter.py Order (CIF field naming the code system of order_code, Issue #2378)
_.asa_class  # types/procedure.py ProcedureRecord (CIF field; read by key into the operative-note event data)
_.display_ja  # labs/_reference_ranges.py specs (read through locale.localized.localized_field, Issue #2397)
_.FINAL_OPERATIONS  # codes/loader.py CodeSystem (the operations subclasses must not override; read by tests/unit/codes/test_code_system_base_2470.py, Issue #2470)
_.culture_orders  # modules/observation/microbiology.py _Specimen (Pydantic field; read from the YAML dict by culture_order_names, Issue #2585)
_.morse_history  # types/encounter.py NursingRiskAssessment (Morse items; set via **items, read by key for FHIR components, Issue #2692)
_.morse_secondary_dx  # types/encounter.py NursingRiskAssessment (Issue #2692)
_.morse_ambulatory_aid  # types/encounter.py NursingRiskAssessment (Issue #2692)
_.morse_iv  # types/encounter.py NursingRiskAssessment (Issue #2692)
_.morse_gait  # types/encounter.py NursingRiskAssessment (Issue #2692)
_.morse_mental  # types/encounter.py NursingRiskAssessment (Issue #2692)
_.laterality  # types/imaging.py ImagingStudyRecord (read by key in fhir_r4/labs/imaging_study.py, Issue #2657)
_.repeat_culture_persistence_probability  # observation/microbiology.py MicrobiologyConfig field (validated yaml key, Issue #2640)
_.fluids  # order/pediatric_dose.py PediatricDosingFile field (validated yaml key, read by key in pediatric_order_name, Issue #2977)
_.min_age_days  # pediatric/calendar.py _Visit field (validated yaml key, read by key in generate_pediatric_events, Issue #2978)
_.maintenance_fluid_bands  # order/pediatric_dose.py PediatricDosingFile field (validated yaml key, read by key in maintenance_fluid_ml_per_h, Issue #3004)
_.up_to_kg  # order/pediatric_dose.py _HollidaySegarBand field (validated yaml key, read by key, Issue #3004)
_.ml_per_kg_per_hour  # order/pediatric_dose.py _HollidaySegarBand field (validated yaml key, read by key, Issue #3004)
_.has_microbiology  # observation/microbiology.py public API (README), used by tests after Issue #2640
_.collected_datetime  # types/microbiology.py MicrobiologyResult (read by key in fhir_r4/labs/microbiology.py)
_.rxnorm_scd_codes  # codes/drugs.py — used by tests/unit/codes/test_drugs_catalog_phase_4_coverage_1792b.py (Issue #2614)
_.age_bands  # code_status/engine.py _CodeStatusConfig / care_level _CareLevelConfig model fields (Issue #2760)
_.placement_criteria  # device/engine.py _Device model field (Issue #2760)
_.home_for_conditions  # device/engine.py _Device model field, read by key in place_home_devices (Issue #3837)
_.therapy_procedure_types  # device/engine.py _Device model field, read by key in place_home_devices (Issue #3837)
_.eligibility_gates  # reference-YAML model field (Issue #2760)
_.observable_snomed  # reference-YAML model field (Issue #2760)
_.primary_insured_min_age  # reference-YAML model field (Issue #2760)
_.secondary_insured_min_age  # reference-YAML model field (Issue #2760)
_.secondary_designated_condition_codes  # reference-YAML model field (Issue #2760)
_.levels  # reference-YAML model field (Issue #2760)
_.tiers  # reference-YAML model field (Issue #2760)
_.devices  # reference-YAML model field (Issue #2760)
_.heritability  # reference-YAML model field (Issue #2763)
_.relationships  # reference-YAML model field (Issue #2763)
_.sibling_count_weights  # reference-YAML model field (Issue #2763)
_.parent_age_offset  # reference-YAML model field (Issue #2763)
_.sibling_age_offset  # reference-YAML model field (Issue #2763)
_.parent_deceased_base_age  # reference-YAML model field (Issue #2763)
_.parent_deceased_span  # reference-YAML model field (Issue #2763)
_.max_parent_deceased  # reference-YAML model field (Issue #2763)
_.alcohol_min_age  # reference-YAML model field (Issue #2763)
_.smoking_min_age  # reference-YAML model field (Issue #2763)
_.age_gates  # reference-YAML model field (Issue #2763)
_.smoking_status  # reference-YAML model field (Issue #2763)
_.alcohol_use  # reference-YAML model field (Issue #2763)
_.pediatric_age_ceiling  # reference-YAML model field (Issue #2762)
_.skip_conditions  # reference-YAML model field (Issue #2762)
_.dvt_prophylaxis  # reference-YAML model field (Issue #2762)
_.infusion_drug_classes  # reference-YAML model field (Issue #2762)
_.icd_prefixes  # reference-YAML model field (Issue #2762)
_.drug_classes  # reference-YAML model field (Issue #2762)
_.description  # reference-YAML model field (Issue #2762)
_.crcl_below_ml_per_minute  # reference-YAML model field (Issue #3449)
_.renal_adjustment  # reference-YAML model field (Issue #3449)
_.min_los_hours  # reference-YAML model field (Issue #3449)
_.guideline  # reference-YAML model field (Issue #3449)
_.equation  # reference-YAML model field (Issue #3449)
_.creatinine_unit  # reference-YAML model field (Issue #3449)
_.creatinine_clearance  # reference-YAML model field (Issue #3449)
_.age_offset  # prophylaxis_rules.yaml creatinine_clearance field, read through the dict (Issue #4136)
_.schedule_days  # reference-YAML model field (Issue #2767)
_.hour_of_day  # reference-YAML model field (Issue #2767)
_.mean_by_day  # reference-YAML model field (Issue #2767)
_.std_by_day  # reference-YAML model field (Issue #2767)
_.level_correlation  # reference-YAML model field (read by key in build_bilirubin_observations, Issue #3668)
_.documentation_threshold_mg_dl  # reference-YAML model field (read by key in the newborn enricher, Issue #3669)
_.min_clamp  # reference-YAML model field (Issue #2767)
_.max_clamp  # reference-YAML model field (Issue #2767)
_.hours_after_admission  # reference-YAML model field (Issue #2767)
_.right_hand_spo2_mean  # reference-YAML model field (Issue #2767)
_.right_hand_spo2_std  # reference-YAML model field (Issue #2767)
_.foot_spo2_mean  # reference-YAML model field (Issue #2767)
_.foot_spo2_std  # reference-YAML model field (Issue #2767)
_.within_hours_of_birth  # reference-YAML model field (Issue #2767)
_.result_weights  # reference-YAML model field (Issue #2767)
_.procedure_code  # reference-YAML model field (Issue #2767)
_.category_code  # reference-YAML model field (Issue #2767)
_.outcome_pass  # reference-YAML model field (Issue #2767)
_.outcome_refer  # reference-YAML model field (Issue #2767)
_.schedule_day  # reference-YAML model field (Issue #2767)
_.service_request  # reference-YAML model field (Issue #2767)
_.specimen  # reference-YAML model field (Issue #2767)
_.diagnostic_report  # reference-YAML model field (Issue #2767)
_.minute_1_score_weights  # reference-YAML model field (Issue #2767)
_.minute_5_score_weights  # reference-YAML model field (Issue #2767)
_.bilirubin  # reference-YAML model field (Issue #2767)
_.cchd_pulse_ox  # reference-YAML model field (Issue #2767)
_.ophthalmic_prophylaxis  # reference-YAML model field (Issue #2767)
_.metabolic_screen  # reference-YAML model field (Issue #2767)
_.hearing_screen  # reference-YAML model field (Issue #2767)
_.apgar  # reference-YAML model field (Issue #2767)
_.shift_vitals  # reference-YAML model field (Issue #2767)
_.vitamin_k  # reference-YAML model field (Issue #2767)
_.drug_name  # reference-YAML model field (Issue #2767)
_.dose  # reference-YAML model field (Issue #2767)
_.route  # reference-YAML model field (Issue #2767)
_.bedside_rules  # reference-YAML model field (Issue #2773)
_.isolated_rules  # reference-YAML model field (Issue #2773)
_.procedures  # reference-YAML model field (Issue #2773)
_.diseases  # reference-YAML model field (Issue #2773)
_.visit_reason  # reference-YAML model field (Issue #2774)
_.visits_per_year  # reference-YAML model field (Issue #2774)
_.diagnosis_progression  # reference-YAML model field (Issue #2778)
_.pos  # reference-YAML model field (Issue #2778)
_.hai_empirical  # reference-YAML model field (Issue #2784)
_.narrow_ladder  # reference-YAML model field (Issue #2784)
_.acid_base_respiratory_share  # reference-YAML model field (Issue #2785)
_.default_glycemic_control  # reference-YAML model field (Issue #2785)
_.dm_best  # reference-YAML model field (Issue #2785)
_.dm_span  # reference-YAML model field (Issue #2785)
_.glucose  # reference-YAML model field (Issue #2785)
_.measurement_noise_sd  # reference-YAML model field (Issue #2785)
_.interval_months  # reference-YAML model field (monitoring table)
_.mappings  # reference-YAML model field (monitoring table)
_.per_visit_probability  # reference-YAML model field (monitoring table)
_.alternatives  # reference-YAML model field (Issue #2802)
_.aspirin_days  # reference-YAML model field (Issue #2802)
_.disease_predicate  # reference-YAML model field (Issue #2802)
_.exception_indications  # reference-YAML model field (Issue #2802)
_.icd_prefix  # reference-YAML model field (Issue #2802)
_.p2y12_dose  # reference-YAML model field (Issue #2802)
_.p2y12_with_oac  # reference-YAML model field (Issue #2802)
_.triple_therapy_after_acs  # reference-YAML model field (Issue #2802)
_.head_circumference_cm_sd  # reference-YAML model field (Issue #2804)
_.height_cm_sd  # reference-YAML model field (Issue #2804)
_.pediatric_sampling  # reference-YAML model field (Issue #2804)
_.per_encounter_noise  # reference-YAML model field (Issue #2804)
_.weight_kg_sd  # reference-YAML model field (Issue #2804)
_.DIAGNOSTIC_REASONING  # LLMTaskType inventory member, mapped by value in llm_service/reference_data/task_categories.yaml (Issue #2556)
_.TREATMENT_DECISION  # LLMTaskType inventory member, mapped by value in llm_service/reference_data/task_categories.yaml (Issue #2556)
_.CHIEF_COMPLAINT  # LLMTaskType inventory member, mapped by value in llm_service/reference_data/task_categories.yaml (Issue #2556)
_.DEATH_SUMMARY  # LLMTaskType inventory member, mapped by value in llm_service/reference_data/task_categories.yaml (Issue #2556)
_.pediatric_growth_variation  # reference-YAML model field (Issue #2876)
_.pediatric_height_cm_sd  # reference-YAML model field (Issue #2876)
_.pediatric_weight_cv  # reference-YAML model field (Issue #2876)
_.shared_size_correlation  # reference-YAML model field (Issue #2876)
_.ambulatory_aid_by_barthel_mobility  # reference-YAML model field (Issue #2844)
_.analytical_cv  # reference-YAML model field (Issue #2844)
_.answers  # reference-YAML model field (Issue #2844)
_.avpu_base  # reference-YAML model field (Issue #2844)
_.baseline_normals  # reference-YAML model field (Issue #2844)
_.biological_cv  # reference-YAML model field (Issue #2844)
_.serial_biological_cv  # reference-YAML model field (Issue #3870)
_.class_switches  # reference-YAML model field (Issue #2844)
_.consciousness  # reference-YAML model field (Issue #2844)
_.gait_impaired  # reference-YAML model field (Issue #2844)
_.gait_weak  # reference-YAML model field (Issue #2844)
_.history_of_falling  # reference-YAML model field (Issue #2844)
_.iv_access  # reference-YAML model field (Issue #2844)
_.mental_status_forgets_limits  # reference-YAML model field (Issue #2844)
_.new_class  # reference-YAML model field (Issue #2844)
_.precision  # reference-YAML model field (Issue #2844)
_.prn_markers  # reference-YAML model field (Issue #2844)
_.secondary_diagnosis  # reference-YAML model field (Issue #2844)
_.spo2_scale1  # reference-YAML model field (Issue #2844)
_.urgent_response_threshold  # reference-YAML model field (Issue #3239)
_.mg_per_kg  # reference-YAML model field (Issue #2857)
_.max_mg  # reference-YAML model field (Issue #2857)
_.min_age_months  # reference-YAML model field (Issue #2857)
_.adult_age_years  # reference-YAML model field (Issue #2857)
_.additional_imaging  # reference-YAML model field (Issue #2845)
_.additional_labs  # reference-YAML model field (Issue #2845)
_.additional_treatment  # reference-YAML model field (Issue #2845)
_.adult_age_floor  # reference-YAML model field (Issue #2845)
_.age_distribution  # reference-YAML model field (Issue #2845)
_.annual_rate_adult  # reference-YAML model field (Issue #2845)
_.annual_rate_child  # reference-YAML model field (Issue #2845)
_.annual_rate_elderly  # reference-YAML model field (Issue #2845)
_.arrival_mode_severity_multipliers  # reference-YAML model field (Issue #2845)
_.child_age_cutoff  # reference-YAML model field (Issue #2845)
_.childhood_food_resolution  # reference-YAML model field (Issue #2845)
_.chronic_ill_bonus  # reference-YAML model field (Issue #2845)
_.chronic_ill_conditions  # reference-YAML model field (Issue #2845)
_.component_loinc  # reference-YAML model field (Issue #2845)
_.default_views_by_body_site  # reference-YAML model field (Issue #2845)
_.discharge_note  # reference-YAML model field (Issue #2845)
_.discharge_prescriptions  # reference-YAML model field (Issue #2845)
_.duration_modifier  # reference-YAML model field (Issue #2845)
_.ed_stay_hours  # reference-YAML model field (Issue #2845)
_.elderly_age_floor  # reference-YAML model field (Issue #2845)
_.followup_instructions  # reference-YAML model field (Issue #2845)
_.growth_probability  # reference-YAML model field (Issue #2845)
_.incidence_modifier  # reference-YAML model field (Issue #2845)
_.interval_hours  # reference-YAML model field (Issue #2845)
_.late_onset_drug_sensitivity  # reference-YAML model field (Issue #2845)
_.locale_exclude  # reference-YAML model field (Issue #2845)
_.locale_name  # reference-YAML model field (Issue #2845)
_.max_age  # reference-YAML model field (Issue #2845)
_.order_probability  # reference-YAML model field (Issue #2845)
_.paired  # reference-YAML model field (Issue #2845)
_.prescriptions  # reference-YAML model field (Issue #2845)
_.prescriptions_renewed  # reference-YAML model field (Issue #2845)
_.report_template_site  # reference-YAML model field (Issue #2845)
_.result_distribution  # reference-YAML model field (Issue #2845)
_.severity_distribution  # reference-YAML model field (Issue #2845)
_.skip_if_no_components_present  # reference-YAML model field (Issue #2845)
_.treatment  # reference-YAML model field (Issue #2845)
_.value_by_severity  # reference-YAML model field (Issue #2845)
_.visit_duration_minutes  # reference-YAML model field (Issue #2845)
_.choose_one  # reference-YAML model field (Issue #2845)
_.at_least_one  # reference-YAML model field (Issue #4889)
_.exclude_classes  # reference-YAML model field (Issue #2924)
_.age_distribution  # reference-YAML model field (Issue #2874)
_.screening_labs  # reference-YAML model field (Issue #2870)
_.unconfirmed  # reference-YAML model field (Issue #2896)
_.severe_dyspnea  # reference-YAML model field (Issue #2896)
_.right  # reference-YAML model field (Issue #2896)
_.cc_keywords  # reference-YAML model field (Issue #2896)
_.negation_tokens  # reference-YAML model field (Issue #2896)
_.pe_replacement_pool  # reference-YAML model field (Issue #2896)
_.pe_replacement_pool_by_avpu  # reference-YAML model field (Issue #2896)
_.pe_replacement_pool_delirium  # reference-YAML model field (Issue #3678)
_.biometrics  # reference-YAML model field (Issue #2896)
_.hai_antibiogram  # reference-YAML model field (Issue #2896)
_.hai_lift  # reference-YAML model field (Issue #2896)
_.by_visit  # reference-YAML model field (Issue #2956)
_.by_visit_type  # reference-YAML model field (Issue #2956)
_.by_pattern  # reference-YAML model field (Issue #2956)
_.visit_purpose_codes  # reference-YAML model field (Issue #2956)
_.differential_findings  # reference-YAML model field (Issue #2956)
_.chronic_propagatable  # reference-YAML model field (Issue #2956)
_.renal_drugs  # reference-YAML model field (Issue #2956)
_.admission_hold_reason  # RenalMedicationRules field (validated yaml key, read by key in renal_admission_hold_reason, Issue #3641)
_.vaccination  # reference-YAML model field read via model_dump (Issue #2974)
_.attending_departments  # health_checkup CheckupStaffingFile field (validated yaml key, read by key, Issue #3153)
_.fiscal_year_start  # health_checkup CheckupScheduleFile field (validated yaml key, read by key, Issue #5171)
_.median_los  # validator _CountryLosBenchmarks field (validated yaml key, read by key, Issue #3184)
_.mean_los  # validator _CountryLosBenchmarks field (validated yaml key, read by key, Issue #3184)
_.drugs_section_pointer_phrases  # order _AdmissionOrderSets field (validated yaml key, read by key, Issue #3596)
_.care_supportive_types  # order _AdmissionOrderSets field (validated yaml key, read by key, Issue #3242)
_.supportive_type_abbreviations  # order _AdmissionOrderSets field (validated yaml key, read by key, Issue #5360)
_.jaundice  # document/reference_data_loaders.py NeonatalExam (Pydantic field; read from the YAML dict in _resolvers.resolve_neonatal_exam, Issue #3260)
_.birth_weight_bands  # document/reference_data_loaders.py NeonatalExam (Pydantic field; read from the YAML dict in assessment_and_plan.newborn_impression, Issue #3565)
_.exclude_conditions  # document DischargeInstructionGate field (validated yaml key, read by key, Issue #3254)
_.chronic_condition_stages  # observation _MorseForgetsLimitations field (validated yaml key, read by key, Issue #3307)
PROCEDURE_PARTIALLY_SUCCESSFUL  # codes/snomed_concepts.py named concept guarded against bare literals by tests/unit/codes/test_code_references_2290.py (no reader after Issue #3257)
_.goal  # document _NursingCareDetail field (validated yaml key, read by key in _narrative_utils.nursing_care_plan_detail, Issue #3267)
_.care  # document _NursingCareDetail field (validated yaml key, read by key, Issue #3267)
_.education  # document _NursingCareDetail field (validated yaml key, read by key, Issue #3267)
_.smoking_education  # document _NursingContentEntry field (validated yaml key, read by key, Issue #3267)
_.comorbidity  # document _NursingContentEntry field (validated yaml key, read by key, Issue #3267)
_.vitamin_k_given  # document DischargeInstructionGate field (validated yaml key, read by key in _resolvers._instruction_applies, Issue #3260)
_.fever_at_discharge  # document DischargeInstructionGate field (validated yaml key, read by key in _resolvers._instruction_applies, Issue #3637)
_.metabolic_at_discharge  # document DischargeInstructionGate field (validated yaml key, read by key in _resolvers._instruction_applies, Issue #3830)
_.icd10_prefixes  # document _NursingCategoryEntry field (validated yaml key, read by key in _narrative_utils._diagnosis_category_entry, Issue #3267)
_.diagnosis_category  # document NursingContent field (validated yaml axis, read by key, Issue #3267)
_.performer_organization  # newborn _Screen field (validated yaml key, read by key, Issue #3357)
_.hour_range  # newborn _Turnaround field (validated yaml key, read by key, Issue #3358)
_.result_turnaround  # newborn _Screen field (validated yaml key, read by key, Issue #3358)
_.covers_other_sites  # _BodySite field (validated yaml key, read by key in order.engine.drop_legacy_duplicate_imaging, Issue #3394)
_.abnormal_by_code  # _ReportVariants field (validated yaml key, read by key in imaging.engine._sample_report_template, Issue #3394)
_.no_interval_event  # _ChronicSoapTemplate field (validated yaml key, read by key in outpatient_soap, Issue #3407)
_.labs_measured_on_day  # narrative lab helper kept for callers and tests; lab_trend now groups draws itself (Issue #3457)
_.drug_course  # DischargeInstructionGate field (validated yaml key, read by key in _resolvers, Issue #3554)
_.facility_dispositions  # DischargeInstructions field (validated yaml key, read by key in _resolvers, Issue #3554)
_.fixed_course_max_days  # DischargeInstructions field (validated yaml key, read by key in _resolvers, Issue #3554)
_.no_regimen  # ComplicationActionRules field (validated yaml key, read by the guard test, Issue #3543)
_.not_executed_antibiotic_actions  # ComplicationActionRules field (validated yaml key, read by the guard test, Issue #3543)
_.not_executed_airway_actions  # ComplicationActionRules field (validated yaml key, read by the guard test, Issue #3639)
_.not_executed_treatment_actions  # ComplicationActionRules field (validated yaml key, read by the guard test, Issue #3864)
_.declines_intubation  # _Tier field (validated yaml key, read by key in assign_tier / airway_declined_probability, Issue #3551)
_.author_role  # DocumentTypeSpec field (validated yaml key, read by name in _select_document_author, Issue #3703)
generate_immunizations  # public API without a country (Issue #3683); the enricher calls generate_immunizations_for_country, tests call this
bind_to_vaccination_visits  # public API without a country (Issue #3684); the enricher calls bind_to_vaccination_visits_for_country, tests call this
_.dispensable_unit_codes  # _DispenseUnits field (validated yaml key, read by key in load_dispensable_unit_codes, Issue #5369)
_.febrile_celsius  # _VaccinationPrecautions field (validated yaml key, read by key in _load_febrile_celsius, Issue #3655)
_.required_inputs  # modules/observation/_reference_models.py _News2 (read via the yaml dict, Issue #3644)
_.tetanus_containing_cvx  # _EdVaccineDoses field (validated yaml key, read by key in drop_wound_covered_doses, Issue #3685)
_.after_wound_dose_days  # _EdVaccineDoses field (validated yaml key, read by key in drop_wound_covered_doses, Issue #3685)
_.check_up  # _VisitTypes / _VisitTypeTable field (validated yaml key, read by key in _outpatient_type_code, Issue #3657)
_.consultation  # _VisitTypes / _VisitTypeTable field (validated yaml key, read by key in _outpatient_type_code, Issue #3657)
_.generic_keywords  # _VisitTypes / _VisitTypeTable field (validated yaml key, read by key in _outpatient_type_code, Issue #3657)
_.generic_reason_prefixes  # _VisitTypes / _VisitTypeTable field (validated yaml key, read by key in _outpatient_type_code, Issue #3657)
_.check_up_prefixes  # _VisitTypes / _VisitTypeTable field (validated yaml key, read by key in _outpatient_type_code, Issue #3657)
_.result_at_fraction_of_remaining  # _AmbulatoryTiming field (validated yaml key, read by key in _blood_draw_times, Issue #3867)
_.admission_result_delay_hours  # _Timing field (validated yaml key, read by key in _blood_draw_times, Issue #3867)
_.type_text  # _VisitTypeTable field (validated yaml key, read by key in _check_up_type_text, Issue #3875)
_.non_diagnosis_tokens  # used by the classification guard test (Issue #3872)
_.pending_tokens  # used by the classification guard test (Issue #3872)
_.carried_complications  # ClinicalDiagnosis field (CIF, read by key in the discharge summary and the Encounter builder, Issue #3905)
_.__getattr__  # clinosim/simulator/__init__.py PEP 562 lazy public names (called by the import system, Issue #3988)
_.__dir__  # clinosim/simulator/__init__.py PEP 562 (called by dir(), Issue #3988)
_.offset_minutes  # DeliveryOrderRow field (perinatal.yaml, read through the dict, Issue #4199)
_.redundant_prefix  # _RedundantAtEmit field (validated yaml key, read by key in condition_mutex, Issue #4194)
_.made_redundant_by_prefix  # _RedundantAtEmit field (validated yaml key, read by key in condition_mutex, Issue #4194)
_.except_prefix  # _RedundantAtEmit field (validated yaml key, read by key in condition_mutex, Issue #4194)
_.drop_when_present  # _ConditionMutexTable field (validated yaml key, read by key in condition_mutex, Issue #4194)
_.redundant_at_emit  # _ConditionMutexTable field (validated yaml key, read by key in condition_mutex, Issue #4194)
_.encounter_for  # EncounterAttribution.encounter_for: the attribution query the FHIR builders adopt next, asserted against the ED re-attribution walker by its guard test (Issue #4192)
_.washout_days  # MedicationEffectWashout field (medication_effect_washout.yaml, read through the dict, Issue #4178)
_.onset_days  # MedicationEffectOnset field (medication_effect_onset.yaml, read through the dict, Issue #4274)
_.reason_text_ja  # HeldMedication field, read through the CIF dict by the narrative (context._renal_holds_not_logged, Issue #4331)
_.outcome_pending  # ProcedureRecord field, read through the CIF dict by the FHIR Procedure builder (Issue #4387)
_.resumed_creatinine  # HeldMedication field, read through the CIF dict by the narrative (outpatient_soap._renal_recovery_basis, Issue #4350)
_.baseline_creatinine_source  # HeldMedication field, read through the CIF dict by the narrative (outpatient_soap._renal_recovery_basis, Issue #4433)
_.wado_base_url  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.lab_analyzers  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.ct_scanners  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.mri_scanners  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.xray_rooms  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.ultrasound_rooms  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.ed_beds  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.evening  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.weekend_modifier  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.lab_queue_delta  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.ct_queue_delta  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.mri_queue_delta  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.xray_queue_delta  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.ultrasound_queue_delta  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.or_queue_delta  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.bed_occupancy_delta  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.ed_crowding_delta  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.routine  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.max_load_factor  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.max_delay_minutes  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.maternity  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.recommended_population  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.departments_without_physicians  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.daily_patterns  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.base_processing_time  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.delay_limits  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.reporting_time  # HospitalConfig field (config/hospital_*.yaml, validated at load, read through the dict, Issue #4496)
_.validate_hospital_ops  # simulator/hospital_ops.py: the hospital-config check kept for callers that hold a dict, exercised by tests (Issue #4496)
_.read_date  # DataSource field (metadata.sources, validated at load and never read by the generator, Issue #4498)
_.is_supported_risk_condition  # clinical_course/engine.py public API: a risk-factor name that evaluates (not unknown, not planned), used by the disease-YAML authoring tests (Issue #4488)
_.planned_risk_factor_report  # clinical_course/engine.py: the always-False risk-factor entries, the stage checkpoint metric, pinned by its test (Issue #4488)
_.names_of_kind  # clinical_course/predicates.py PredicateRegistry: the names of one kind, read by the registry guard tests (Issue #4488)
_.discharge_facility_by_record  # Encounter field: set at discharge, read through the CIF dict by the discharge outcome rules and the nursing narrative (Issue #4585)
_.round_to  # _TreatmentDose field (reference-YAML model, read through the dict, Issue #4655)
_.given_as  # _Treatment field (reference-YAML model, read through the dict, Issue #4655)
_.given_when  # _Treatment field (reference-YAML model, read through the dict, Issue #4655)
_.ARCHETYPE_STAY_KINDS  # modules/clinical_course/modifier_conditions.py (scripts/measure_risk_factor_expectation.py, tests/unit/modules/clinical_course/test_archetype_stay_conditions_4554.py)
_.step_down_criteria  # DrugEntry field (reference-YAML model, read through the dict, Issue #4112)
_.stop_with_step_down  # DrugEntry field (reference-YAML model, read through the dict, Issue #4112)
_.course_after_source_control_days  # DrugEntry / TreatmentStart field (reference-YAML model, read through the dict, Issue #4718)
_.source_control_course  # DrugEntry field (reference-YAML model, read through the dict, Issue #4718)
_.administered_by  # MedicationAdministration / ImmunizationRecord field, read by name through get_attr_or_key in the FHIR practitioner collector
_.triage_nurse_id  # Encounter field, read by name through get_attr_or_key in the FHIR practitioner collector
_.clinic_open_hour  # _VaccinationVisit field (validated yaml key, read by key, Issue #4781)
_.clinic_close_hour  # _VaccinationVisit field (validated yaml key, read by key, Issue #4781)
_.alias_id  # terminology manifest model field (Issue #4813), read through the validated model
_.alias_version  # terminology manifest model field (Issue #4813), read through the validated model
_.edition_text  # terminology manifest model field (Issue #4813), read through the validated model
_.handled_as  # terminology manifest model field (Issue #4813), read through the validated model
_.internal_files  # terminology manifest model field (Issue #4813), read through the validated model
_.license  # terminology manifest model field (Issue #4813), read through the validated model
_.mirrors  # terminology manifest model field (Issue #4813), read through the validated model
_.refresh_script  # terminology manifest model field (Issue #4813), read through the validated model
_.required_files  # terminology manifest model field (Issue #4813), read through the validated model
_.snapshots  # terminology manifest model field (Issue #4813), read through the validated model
_.statements  # terminology manifest model field (Issue #4813), read through the validated model

# US Core demographics model (clinosim/locale/loaders/demographics.py): the
# output builders read these fields from the validated YAML as dict keys.
declined_share  # unused variable
non_straight_split  # unused variable
transgender_share  # unused variable
overall_non_straight_share  # unused variable
nonbinary_share_of_transgender  # unused variable
interpreter_codes  # unused variable
home_language_weights  # unused variable
race_slug  # unused variable
enrolled_share  # unused variable
individual_sex  # unused variable
gender_identity  # unused variable
tribal_affiliation  # unused variable
_.institution_code  # facility_identity model field (validated yaml key, read by key, Issue #4832)
_.npi  # facility_identity model field (validated yaml key, read by key, Issue #4832)
# ----- clinosim/modules/output/fhir_r4/assessments/data.py (Pydantic, Issue #4831) -----
# `basis` fields are checked against metadata.sources by load_assessments through getattr.
_.rate_basis
_.age_factor_basis
_.status_basis
later_editions  # unused variable (read by tests/unit/codes/test_terminology_refresh_4817.py)
_.plan_medications  # _ChronicSoapTemplate field: validated at load, read from the entry dict by outpatient_soap._plan_continued_line (Issue #4875)
_.is_ketoacidosis_transition_due  # bool wrapper of ketoacidosis_transition_time, read by tests (#4913)
loinc_external_copyright  # read by tests/unit/codes/test_loinc_licence_4932.py (the notices are carried in NOTICE, Issue #4932)

# EncounterType members that no code path creates but that are still keys of
# data tables (SNOMED encounter-type codes, LLM prompt labels) and of string
# comparisons on the encounter type; kept as part of the enum vocabulary.
_.ICU  # types/encounter.py (EncounterType)
_.DAY_SURGERY  # types/encounter.py (EncounterType)
_.REHAB_INPATIENT  # types/encounter.py (EncounterType)
_.DELIVERY  # types/encounter.py (EncounterType)
_.NICU  # types/encounter.py (EncounterType)
_.from_gestational_week  # pregnancy rule field, read through the validated dict (#5083)
_.amounts  # sig_dose_amounts.yaml schema field: validated at load, read by key by output/fhir_r4/lib/sig_dose.py
_.external_cause  # EncounterConditionProtocol field: validated at load, read by key by simulator.injury_coding.external_cause_code (Issue #5086)
build_cohort_summary  # public output API: the summary of CIF record dicts (modules/output/README.md)
_.fhir_rows  # Ledger reader used by the state tests
_.persistent_id  # pickle.Pickler hook, called by pickle (simulator/state/store.py)
_.persistent_load  # pickle.Unpickler hook, called by pickle (simulator/state/store.py)
_.schema  # Checkpoint field: written to checkpoint.json by dataclasses.asdict, checked by key in read_checkpoint (simulator/state/checkpoint.py)
_.locale_unavailable  # take-home prescription field: validated at load, read by key by simulator/emergency.py (Issue #4692)
_.follow_up_return_days  # EncounterConditionProtocol field: validated at load, read by key by simulator/phases/_wound_followup.py (Issue #4697)
_.collecting  # next change dates: opened by the oracle test and by the affected-patient recompute that follows (Issue #5183)
_.next_change_date  # the same collector's query, for the same callers (Issue #5183)
_.record_next_changes  # the ledger's per-record dates: read by the record-level recompute of a resume (Issue #5275)
_.bare_next_changes  # the dates that belong to no one record, read by the same recompute (Issue #5275)
_.due_datetime  # QueuedEvent field (simulator/phases/_forward_loop.py): the heap entry carries the same value; read by the saved-state tests
_.decides  # DecisionPoint field read by the specification guard (tests/unit/modules/clinical_course/test_decision_points_5361.py)
_.written_at  # DecisionPoint field read by the specification guard
_.normalization  # DecisionPoint field read by the specification guard
_.malnutrition_bmi_below  # condition_thresholds.yaml key: read by name from a person-attribute declaration (clinical_course/person_attributes.py, Issue #5362)
_.obesity_bmi_from  # the same, for the condition "obesity"
_.varies_by  # PersonAttribute.distribution field: states what the country table varies by; validated at load (Issue #5362)
_.change_over_time  # PersonAttribute field: states how the attribute changes after creation; validated at load (Issue #5362)
