# Shared Helpers Catalog — the one place to look up "which helper do I use for X?"

**Audience:** everyone writing or reviewing clinosim code.
**Positioning:** [`implementation-rules.md`](implementation-rules.md) states the rules ("reuse the canonical helper, never re-implement it"); this catalog lists the helpers those rules refer to. The binding spec named in each section defines the behaviour; this page only tells you where the entry point is.

How to use it:

1. Before writing a small utility (a hash draw, a country check, a dict-or-attribute read, a FHIR coding, a date format), search this page for the concern.
2. If a helper exists, import it from the path shown. Copying its body into your module is a review blocker.
3. If no helper exists and a second module needs the same logic, put it in the owner module (or `clinosim/modules/_shared.py` for cross-module utilities), import it from both places, and add a row here in the same PR.

Paths are relative to the repository root. Symbols marked *(module-internal)* start with `_` but are imported across files inside their package; keep them inside that package.

---

## 1. Determinism and random draws

Governing spec: [`determinism-and-rng-spec.md`](determinism-and-rng-spec.md).

| Helper | Use it for |
|---|---|
| `clinosim/determinism.py` `default_rng(seed)` | The only way to create a random generator (bit-reproducible across platforms). `numpy.random.default_rng` and `random` are forbidden. |
| `clinosim/determinism.py` `normal` / `beta` / `exponential` | Bit-reproducible continuous variates from a generator. |
| `clinosim/determinism.py` `sha_quantile(salt, byte_offset, byte_count)` | A stream-free uniform [0, 1) value from a salt — use it when adding a draw must not shift any other draw (RNG-neutral change). |
| `clinosim/determinism.py` `sha_bernoulli(salt, p)` / `sha_normal(salt, mean, sd)` / `sha_weighted_choice(salt, choices, weights)` | Stream-free yes/no, normal and weighted-choice draws built on `sha_quantile`. |
| `clinosim/determinism.py` `sha_index(salt, n, byte_count)` | A stream-free index in `[0, n)` — pick one entry of a fixed list (a phrase variant, a catalog row). |
| `clinosim/seeding.py` `derive_sub_seed(master_seed, module_offset, key)` + `ENRICHER_SEED_OFFSETS` | Per-module, per-key sub-seeds for enrichers. Register a new offset; never hash a seed inline. |
| `clinosim/seeding.py` `derive_phase_rng(master_seed, phase_salt, key)` + the phase salts (e.g. `PHASE_DEATH_DEFERRAL`) | Independent generator per simulation phase and key. Add a new phase salt rather than a bare constant at the call site. |
| `clinosim/seeding.py` `text_seed`, `panel_specimen_seed`, `individual_lab_seed`, `chronic_medication_seed`, `discharge_prescription_seed`, `ambulatory_visit_length_seed`, `issue939_procedure_seed`, `chronic_augment_sex_seed`, `chronic_isolated_seed`, `longitudinal_event_seed`, `perinatal_delivery_seed`, `chemotherapy_regimen_seed`, `daily_output_seed`, `radiation_therapy_seed`, `avpu_day_seed`, `complication_avpu_seed`, `newborn_seed`, `pregnancy_outcome_seed`, `newborn_conditions_seed`, `enumeration_case_seed`, `identity_person_seed`, `terminal_course_seed`, `emergency_contact_seed`, `emergency_contact_phone_seed`, `guardian_contact_seed`, `guardian_contact_phone_seed`, `marital_status_seed`, `vasopressor_start_seed`, `complication_treatment_seed`, `co_disease_orders_seed`, `resuscitation_seed`, `epds_screening_seed`, `adl_discharge_seed`, `sleep_study_seed` | Named per-entity seeds. Add a new named function here rather than deriving a seed at the call site. |
| `clinosim/seeding.py` `rendezvous_pick(key, ids, hashes)` / `id_hashes(ids)` | Stable, uniform pick of one member of a pool (staff, rooms) that does not move when the pool grows. |
| `clinosim/seeding.py` `morse_fall_history_unit(patient_id, encounter_id)` | The stable per-stay unit used by the Morse fall-history item. |
| `clinosim/modules/_shared.py` `normalize_probabilities(p, fallback="raise")` | Every YAML-sourced probability vector before `rng.choice(p=...)`. |
| `clinosim/modules/_shared.py` `random_day_of_month(rng, year, month)` | A uniform calendar day inside a month (leap-year aware). |
| `clinosim/modules/_shared.py` `select_with_exclusive_classes(drug_specs, exclusive_classes, rng)` | Drug selection where at most one drug of each exclusive class may be chosen. |
| `clinosim/modules/order/placed_order_mar.py` `stable_nurse(roster, key, ward=, department=)` | The giving nurse on an administration row, picked by stable hash (no draw). |
| `clinosim/fired_counters.py` `count(path, n, when=)` / `count_each(prefix, names)` | Record that a named code path ran (Issue #3976). Draws nothing and is not written into CIF or FHIR; `scripts/refactor-diff.sh` prints the counts. Add one call at each path a refactoring moves. |
| `clinosim/log.py` `info(module, event, **fields)` / `debug(module, event, **fields)` / `phase(module, event)` | Write one structured JSONL event to `simulator.log` (Issue #3993). A foundation module: output adapters, narrative passes and modules call it without importing the simulator. |

## 2. Reference data, configuration and age bands

Governing spec: [`configuration-and-reference-data-spec.md`](configuration-and-reference-data-spec.md).

| Helper | Use it for |
|---|---|
| `clinosim/datafiles.py` `load_data_yaml(path)` | The one YAML reader: returns the content without the `metadata` header. |
| `clinosim/datafiles.py` `load_validated_yaml(path, model)` | Read a YAML and validate it against a Pydantic model — the default for module reference data. |
| `clinosim/datafiles.py` `data_metadata(path)` | The `metadata` header (source, version, licence) of a data YAML. |
| `clinosim/modules/document/reference_data_loaders.py` `load_document_data_yaml(filename)` | Cached, model-validated read of the two small document registries, `chronic_soap_templates.yaml` and `hedging_phrases.yaml` (any other file name raises `KeyError`; the other document YAMLs have their own loaders in the same module). |
| `clinosim/reference_data.py` `load_reference_yaml(path)` | Cached reader that returns a copy, for callers that reshape the data. |
| `clinosim/modules/disease/reference_ids.py` `known_disease_ids()` / `disease_yaml_path(disease_id)` | The disease ids that have a reference YAML (file names only, nothing loaded, file-name order) and the path of one; the way an import-time validator, the enumerate command or any other module checks or lists disease ids. Never glob `disease/reference_data`. |
| `clinosim/modules/encounter/reference_ids.py` `known_condition_ids()` / `encounter_yaml_path(condition_id)` | The same for ED / outpatient condition ids. |
| `clinosim/modules/observation/lab_panels.py` `lab_panels_yaml_path()` / `LabPanels` / `load_lab_panels()` | The one lab-panel definition file and its schema, read by result generation (observation), order grouping and the FHIR diagnostic report. |
| `clinosim/modules/imaging/engine.py` `imaging_impression_keywords()` | The normal / abnormal radiology impression phrases (`imaging-impression-keywords.yaml`), validated; the FHIR diagnostic report reads them here. |
| `clinosim/modules/pediatric/calendar.py` `pediatric_schedule_labels()` | Every `disease_id` named in `pediatric_schedule.yaml`; the event-reference validator reads the pediatric visit labels here. |
| `clinosim/age_bands.py` `parse_age_band` / `parse_closed_age_band` / `age_band_covers` | Parse and test age-band keys such as `"18-49"` and `"85+"`. |
| `clinosim/age_bands.py` `find_age_band(keys, age)` / `lookup_age_band(table, age, default)` | Resolve an age to its band key or value. Hard-coded `if age < 18` cut-offs are forbidden. |
| `clinosim/age_bands.py` `find_age_band_or_last(keys, age)` | The band covering `age`, else the last band (tables whose last band is the catch-all). |
| `clinosim/codes/valuesets.py` `has_condition(person, group)` / `concept_group(name)` / `group_names()` / `patient_condition_names()` | Named condition groups (value sets) instead of hand-written ICD prefix lists. |
| `clinosim/codes/valuesets.py` `has_icd_prefix(items, prefixes)` / `code_by_chronic_prefix(mapping, person)` / `iter_chronic_codes(items)` | Matching chronic-condition items of any shape by ICD prefix. |
| `clinosim/codes/valuesets.py` `normalize_icd(code)` / `icd_base(code)` | Canonical ICD formatting and the category part before the dot. |
| `clinosim/modules/clinical_course/complication_entry.py` `validate_complication_entries(disease_id, entries)` / `ComplicationEntry` | The shape check of a disease protocol's complication blocks (unknown keys, wrong types and `null` values fail, naming the file and key path); the entries are only read, so key order and absent keys are kept. |

## 3. Country and language decisions

Governing spec: [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md) §5.

| Helper | Use it for |
|---|---|
| `clinosim/countries/__init__.py` `is_jp(country)` / `is_us(country)` | Country-specific rules (insurance, profiles, code systems). Never compare country strings by hand. Not for choosing a display language. |
| `clinosim/countries/__init__.py` `lang_for(country)` / `normalize_lang(lang)` | The output language of a country, and the one normalisation of a language argument. |
| `clinosim/countries/__init__.py` `country_code(country)` | `"JP"` / `"US"` from any spelling (`"jp"`, the legacy locale key `"japan"`, ...) for helpers that take the upper-case code. `is_jp` accepts the same spellings. |
| `clinosim/countries/__init__.py` `country_slot(country, scheme=...)` | The section key of a per-country YAML block. |
| `clinosim/countries/__init__.py` `lang_name(lang, in_lang=)` / `output_language_instruction(lang)` / `has_authored_narrative(lang)` | Language names, the LLM "write in this language" instruction, and whether a language has authored narrative content. |
| `clinosim/country_profile.py` `country_profile(country).uses(fhir_profile)` | Whether the country's FHIR output applies a FHIR profile (`jp_core`, `jp_clins`, `jp_echeckup`, `us_core`); builders take the country, never decide profile structure from the output language (Issue #3216). |

## 4. Codes and display text

Governing spec: [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md).

| Helper | Use it for |
|---|---|
| `clinosim/codes` `display(system, code, lang)` | Display text of a code; returns `None` when unregistered, so write `display(...) or <explicit fallback>`. `lookup(...)` is legacy and forbidden in new code. |
| `clinosim/codes` `code_exists(system, code)` / `code_system(key)` / `system_keys()` / `data_table(name)` | Registry checks and raw code-table access. |
| `clinosim/codes` `system_key_for(kind, country)` / `get_system_uri(key)` / `system_key_for_uri(uri)` | Which code system a country uses for a data kind, and its canonical URI. Hard-coded URIs are forbidden. |
| `clinosim/codes` `is_english_only_system(key_or_uri)` | Whether a system publishes English-only displays (LOINC, SNOMED): such codings keep the English display and carry the local label in `.text`. |
| `clinosim/codes` `jlac10_display` / `jp_clins_lab_system` | JLAC10 display and the JP-CLINS lab code system. |
| `clinosim/codes/drugs.py` `identify_drug(text)` / `find_drug(ref)` / `get_drug(id)` / `resolve_drug(id)` / `drug_key(ref)` | Identify a catalog drug from an id, name, alias or order string. |
| `clinosim/codes/drugs.py` `same_drug(a, b)` / `has_drug(meds, drug)` / `medication_matches(med, drugs, classes)` / `drug_classes(ref)` | Compare drugs and test medication lists by drug or class — never by string equality. |
| `clinosim/codes/drugs.py` `drug_display(ref, lang)` / `protocol_drug_name(spec)` | Drug names for output and for protocol entries. |
| `clinosim/codes/drugs.py` `drug_system_key(code, country)` / `drug_system_uri(code, country)` | The drug code system (RxNorm for the US, YJ for Japan) of an emitted code. |
| `clinosim/codes/drugs.py` `jp_drug_code(ref, route)` / `jp_drug_code_for_name(name, route)` / `rxnorm_scd_code(drug, route, dose, unit)` / `rxnorm_scd_codes(id)` | Product-level codes (YJ, RxNorm SCD). |
| `clinosim/codes/drugs.py` `route_class(route)` | The route class (oral, injection, inhalation, …) of a route string. |
| `clinosim/codes/bcp47.py` `bcp47_display(tag, profile=)` | Display of a BCP 47 language tag. |
| `clinosim/codes/hl7_encounter.py` `AdmitSource` / `DischargeDisposition` / `ActPriority` | HL7 encounter enumerations; use the enum members instead of string literals. |
| `clinosim/modules/disease/protocol.py` `working_diagnosis_code(disease_id)` | ICD-10 code of a `working_diagnoses[].disease_id` (an ICD code, or a disease id resolved to its protocol's primary code; `""` otherwise). |

## 5. Localization of labels and free text

Governing spec: [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md) §3–§5.

| Helper | Use it for |
|---|---|
| `clinosim/locale/localized.py` `localized(entry, lang, fallback=)` / `localized_field(record, base, lang)` / `label(catalog, section, key, lang)` | A language map entry in `lang`, then English, then an explicit fallback. |
| `clinosim/locale/localized.py` `language_slot(entry, lang)` | Exactly one language of a map, with no fallback (for checks and dual-slot output). |
| `clinosim/locale/table.py` `localized_table(name)` / `LocalizedTable` | Named display and translation tables keyed by internal slug. |
| `clinosim/modules/clinical_course/complication_labels.py` `complication_label(name, lang)` | The display label of a complication token (requested language, then English, then the humanised token); the one lookup for documents and for the simulator's order text. |
| `clinosim/locale/i18n.py` `t(key, lang, **params)` | A phrase by key in the target language, with parameters interpolated. |
| `clinosim/locale/text.py` `resolve_text(value, language, country)` | A YAML text field (plain string or language map) in the right language. |
| `clinosim/locale/ordinal.py` `ordinal_suffix(n, lang)` | The English ordinal suffix of a number (st/nd/rd/th, 11-13 th); empty for other languages. |
| `clinosim/locale/loaders/narrative.py` `vocab_display(...)` / `load_narrative_display_dict(...)` | Narrative vocabulary displays. |
| `clinosim/locale/loaders/medical_display.py` `hold_reason_display(reason, lang)` | A medication hold reason (disease-protocol `reason`, MAR `hold_reason`) in a language; a measured value ("SBP < 90") as stored. |
| `clinosim/locale/loaders/medical_display.py` `load_med_terms_ja()` | Japanese medical term dictionary. |
| `clinosim/locale/free_text.py` `localize_drug_name` / `localize_drug_name_for_country` / `localize_procedure_name` / `localize_allergen_name` / `localize_free_text` | Translating names and order strings that are not coded. |
| `clinosim/modules/output/fhir_r4/lib/localization.py` `localize_fixed_label(en_label, country)` | Fixed FHIR labels in the country's language. |

## 6. Reading and writing CIF objects

Governing spec: [`implementation-rules.md`](implementation-rules.md) §4.

| Helper | Use it for |
|---|---|
| `clinosim/modules/_shared.py` `get_attr_or_key(obj, name, default)` | Reading a field from a dict or a dataclass. Do not add new `isinstance(x, dict)` branches or local `_get` helpers. |
| `clinosim/modules/_shared.py` `set_attr_or_key(obj, name, value)` / `get_or_create_container(obj, name, factory)` | Writing a field, or getting-or-creating a nested list/dict, on either shape. |
| `clinosim/timeutil.py` `parse_iso_datetime(value, lenient=False)` | Reading a CIF timestamp that may be a `datetime`, a `date` or an ISO 8601 string (trailing `Z`, offsets, date-only); returns `None` when absent or unparseable and never changes the time zone. `lenient=True` also strips whitespace and falls back to the leading date. Do not write a local `_parse_dt`. |
| `clinosim/modules/_shared.py` `strip_protocol_prefix(name)` | Removing the protocol/category prefix from a drug order string. |
| `clinosim/modules/_shared.py` `sanitize_id_token(token, max_len)` | Turning free text into an id-safe token. |
| `clinosim/modules/_shared.py` `practitioner_name(staff_id, roster_map)` | A staff member's roster name. |
| `clinosim/modules/_shared.py` `admitted_via_ed(encounter)` | Whether a stay was admitted through the ED (`admit_source` `emd`, enum or serialized string). Do not compare `admit_source` strings inline. |

## 7. Clinical domain helpers

Governing specs: [`medication-lifecycle-spec.md`](medication-lifecycle-spec.md), [`lab-orders-and-results-spec.md`](lab-orders-and-results-spec.md), [`encounter-lifecycle-and-export-spec.md`](encounter-lifecycle-and-export-spec.md).

| Helper | Use it for |
|---|---|
| `clinosim/modules/disease/severity.py` `sample_severity` / `sample_severity_category` / `category_from_score` | Severity sampling and the score ↔ category boundaries (`SEVERITY_SCORE_RANGES`). |
| `clinosim/modules/physiology/engine.py` `scenario_flags_from_protocol` + `medication_flags_from_context` | The flags passed as `**flags` into lab derivation. |
| `clinosim/modules/observation/engine.py` `canonical_lab_name(name)` / `get_lab_unit(name)` | The canonical lab name and its standard unit. |
| `clinosim/modules/observation/engine.py` `format_lab_value(name, value, unit)` | A lab value as text at the analyte's reported precision (no trailing `.0`). |
| `clinosim/modules/document/narrative/lab_timeseries.py` `select_notable_labs(...)`, `clinosim/modules/document/narrative/_notable_labs.py` `notable_lab_entries(...)` | The abnormal labs a note cites (known at its authored time, one per analyte, ranked, interpreted) and their wording. |
| `clinosim/modules/document/narrative/_medication_plan.py` `note_medications(ctx)` / `drug_stop_status(ctx)` / `ranked_medication_names(ctx, day)` / `cap_names(names, lang)` | The drugs a daily note's plan names (started, continued, given once, held, resumed, stopped), ranked by clinical priority, and the capped list; `drug_stop_status` is the one reading of the record's stop orders at the note's time, shared by the lists and the stop lines. |
| `clinosim/modules/observation/engine.py` `medications_in_effect(home_medications, medication_orders, admission_date, current_day)` | The medications acting on lab values on a given day of a stay. |
| `clinosim/modules/patient/medication_timeline.py` `medications_on(patient, when)` / `medications_at_encounter(patient, start)` | The home medications in effect on a day (health checkup), and the list an ED / outpatient record keeps as its `home_medications_at_admission` (the HPI and home-medication sections read it, not `patient.current_medications`, which is the end-of-simulation list). |
| `clinosim/modules/physiology/statin_response.py` `statin_intensity(med)` / `statin_ldl_reduction(patient_id, medications)` / `ldl_reduction(patient_id, medications)` / `statin_treated_ldl(untreated_ldl, reduction)` | A statin's intensity from the drug and dose, the per-patient fraction of the untreated LDL the patient's statins remove, that fraction with the non-statin add-ons (ezetimibe) applied after it, and the LDL after that reduction. Every LDL a lipid-lowering drug lowers (lab derivation, health checkup) goes through these. |
| `clinosim/modules/physiology/engine.py` `lipid_panel(sex, has_diabetes, has_dyslipidemia, ldl_reduction)` / `patient_lipid_panel(patient)` | The true TC / HDL / TG / LDL of a lipid state, and of a patient from its conditions and home medications. Encounter labs and the health checkup both read it, so a patient has one untreated LDL. |
| `clinosim/modules/order/panel_grouping.py` `classify_lab_specs(...)` | Grouping lab orders into panels and individual tests. |
| `clinosim/modules/order/engine.py` `place_imaging_orders(...)` | Imaging orders. |
| `clinosim/modules/order/absolute_dose.py` `is_continuous_infusion(frequency, name="")` | Whether an order is a continuous infusion (its dose is a rate), from its frequency and name. |
| `clinosim/modules/order/absolute_dose.py` `is_one_time_infusion(name)` | Whether an order written without a frequency is one timed infusion ("Alteplase 100mg IV over 2h"): `enrich_medication_order` makes it a single dose instead of a daily order (Issue #3043). |
| `clinosim/modules/order/stop_marker.py` `is_stop_marker(order_or_name)` / `is_stop_marker_lenient(order_or_name)` / `stopped_drug(order_or_name)` / `make_stop_marker(drug_name)` / `is_stop_order_id(order_or_id)` / `is_stop_order_id_lenient(order_or_id)` / `is_complication_hold(order)` / `make_stop_order_id(encounter_id, day, label, drug, *, complication_hold=False)` | The medication stop: the only code that knows the `DISCONTINUE:` text and the `-STOP-` / `-COMPHOLD-` order-id markers (Issue #3989). The strict forms read a typed order, a name or a dict as the inline `(o.display_name or "").startswith(...)` did; the lenient forms read a duck-typed record order (`str(getattr(o, "display_name", "") or "")`). |
| `clinosim/modules/drug_safety/engine.py` `allergy_entries(allergies)` | The active allergen codes of a patient's allergy records (drops inactive, refuted and "no known allergy" entries) — the input of `check_candidate_against_allergies`. |
| `clinosim/modules/drug_safety/engine.py` `check_candidate_against_allergies(candidate, allergen_codes)` | The non-allowed verdicts of a candidate drug against the patient's allergen codes. Every prescribing path calls this (or `allergy_skip_verdict`) instead of re-implementing an allergy check. |
| `clinosim/modules/drug_safety/engine.py` `allergy_skip_verdict(candidate, allergies)` | The worst allergy verdict that drops a candidate drug for a patient's allergy records, or None when it may be given. |
| `clinosim/modules/drug_safety/engine.py` `conflict_display(verdict)` | The (English, Japanese) text of what a verdict conflicts with, for a `SafetySkipEntry`: the recorded allergy, the condition of a drug-condition rule, or the active drug. |
| `clinosim/simulator/medication_pipeline.py` `allergy_blocked(patient, drug_name, ...)` | A prescription with no alternative to offer (a renewal, a fixed bundle item): True, with the skip logged, when the patient's allergies rule the drug out. |
| `clinosim/simulator/medication_pipeline.py` `log_allergy_skip(patient, drug_name, verdict, ...)` | Recording a prescription item dropped for an allergy on `patient.safety_skip_log`, with the substitute drug when there is one. |
| `clinosim/modules/order/pediatric_dose.py` `pediatric_order_name(name, age_months, weight_kg)` | Re-dosing an adult fixed-strength order for a child from the weight; None when the child is below the drug's minimum age. |
| `clinosim/modules/order/pediatric_dose.py` `child_dosing(patient, encounter_id, admission_time, country)` / `dose_orders_for_child(orders, child)` | The age and the weight charted at admission a minor's inpatient, ED, discharge and antibiotic doses are based on (None for an adult), and the in-place re-dosing of a minor's medication orders from it. |
| `clinosim/modules/order/route.py` `determine_route(drug_name, clinical_intent, drug_id="")` | The administration route of an order: a route word in the order, else the drug's catalog default route, else PO. The order engine, the MAR and the JP drug-order code share it. |
| `clinosim/modules/order/maintenance_iv_fluid.py` `is_maintenance_iv_fluid_name(name)` / `stop_maintenance_iv_fluid(orders, day, oral_diet_since_day, day_start)` | Whether an order is a maintenance IV fluid (not a bolus or a titrated regimen), and the stop of the admission maintenance IV-fluid order once the diet is oral or after the maximum days. |
| `clinosim/modules/order/permissive_hypertension.py` `permissive_windows(orders)` / `permissive_hold_reason(drug, at, systolic_bp, windows)` | The permissive-hypertension windows of the placed orders and the hold reason of an antihypertensive dose that falls in one while the systolic pressure is below the limit. |
| `clinosim/simulator/encounter_setup.py` `extend_visit_to_procedures(encounter, procedures)` | Extending a visit so it lasts at least until its last procedure ends. |
| `clinosim/simulator/encounter_setup.py` `fit_procedures_in_stay(procedures, start, end)` | Holding each procedure inside the stay window (`end` None: still in progress). |
| `clinosim/simulator/encounter_setup.py` `fit_rehab_sessions_in_stay(sessions, start, end)` | The rehabilitation sessions that lie inside the stay window; one that does not fit is dropped, not moved (`end` None: still in progress). |
| `clinosim/modules/observation/pediatric_ranges.py` `age_in_completed_months(birth, when)` | A child's age in completed months (None when a date is unknown). |
| `clinosim/modules/observation/pediatric_ranges.py` `pediatric_vital_range(vital, age_months)` / `pediatric_vital_range_text` / `age_independent_vital_range_text` | The pediatric vital-sign range for the age and its `referenceRange.text`; None means the adult range applies. |
| `clinosim/modules/observation/pediatric_ranges.py` `pediatric_lab_range(lab_name, age_years, sex)` / `pediatric_lab_center` / `pediatric_lab_band` / `pediatric_lab_range_text` | The pediatric lab reference interval (and its midpoint, band and text) for a child; None means the adult interval applies. |
| `clinosim/modules/staff/engine.py` `scoped_nurses(roster, ward=, department=)` | The nurses of a ward, else of the department, else every nurse. |
| `clinosim/modules/population/condition_mutex.py` `redundant_uncomplicated_diabetes_indices(chronic)` / `without_redundant_uncomplicated_diabetes(chronic)` / `principal_code_for_problem_list(code, chronic)` | The one rule for E11.9 beside a diabetic complication code at every emit site (Conditions, `Encounter.diagnosis`, visit principal, problem lists); the CIF keeps E11.9. |
| `clinosim/modules/population/person_identity.py` `load_name_data(country)` / `sample_given_name(name_data, sex, rng)` / `generate_phone(addr_data, phone_type, rng)` | The locale name pool, one given-name draw and one phone number of the country's pattern: the one sampler behind the population generator, the newborn's given name and the emergency contact (Issue #4005). |
| `clinosim/modules/staff/engine.py` `assign_ed_physician(roster, stay_id)` | The emergency physician of the ED phase of a stay admitted through the ED (stable, RNG-free); never copy the stay's attending onto the ED phase. |
| `clinosim/modules/diagnosis/nonspecific_codes.py` `is_visit_reason_zcode(code)` | Whether a Z code is a visit reason rather than a diagnosis. |
| `clinosim/modules/document/engine.py` `_compute_los_days` *(module-internal, also used by the narrative pass)* | Length of stay, including the in-progress proxy. |
| `clinosim/modules/observation/hemolysis_redraw.py` `is_hemolyzed(flag)` / `HEMOLYZED_FLAGS` | The one definition of a hemolysed specimen flag; never compare `H*` / `L*` inline. |
| `clinosim/modules/longitudinal/stage_refresh.py` `creatinine_egfr(patient, creatinine, at, unit=None)` | The eGFR of a creatinine result by the country's equation; shared by the stage refresh enricher and the H&P past history. |
| `clinosim/modules/order/dose_range.py` `resolve_dose_ranges(text)` | A protocol dose range as one dose. |
| `clinosim/modules/order/insulin_initiation.py` `basal_insulin_start_dose(weight_kg)` | The weight-based basal insulin start dose. |
| `clinosim/modules/clinical_course/terminal_course.py` `drop_results_after_death(orders, lab_results, death_time)` | Removing lab orders and results dated after death. |
| `clinosim/modules/order/engine.py` `repeats_order(candidate, order)` | Whether a new medication order repeats a running order exactly (same drug, dose, dose unit, route and frequency); a writer does not place such an order (Issue #4083). |
| `clinosim/modules/order/engine.py` `lab_result_time(order, delay_min, cap_min, *, after_run_min=0.0, ed_collected=False)` / `lab_turnaround_cap_min(urgency, hospital_ops)` / `morning_run_start(order)`; `clinosim/modules/facility/hospital_state.py` `delay_cap_min(resource, urgency, hospital_ops)` | The result time of a lab order, the one rule of the stand-alone and the hospital-state model: the turnaround held at the configured `delay_limits` cap, then the morning run of a routine night order (Issue #4082), not for a specimen collected in the ED phase of a stay admitted through the ED (Issue #4099). |
| `clinosim/modules/triage/engine.py` `ed_phase_window(admission)` / `ed_arrival(admission)` | The ED phase of a stay admitted through the ED, `(admission - admitted_ed_stay(), admission)`, and its start; the comparison convention stays the caller's (Issue #4137). |
| `clinosim/modules/triage/engine.py` `ed_bridge_encounter_id(inpatient_encounter_id)` | The id of the synthesized ED encounter of a via-ED admission, `{inpatient id}-ED`; the one place the suffix is spelled (Issue #4196). |
| `clinosim/simulator/daily_loop.py` `running_medication_names(run)` | The names of a stay's medication orders whose drug still runs (no later stop marker), in order placed: the running medications the drug-safety gate of a start during a hospital day (an antithrombotic plan step, a complication's antibiotic or treatment) checks the new orders against (Issue #4133). |
| `clinosim/simulator/daily_loop.py` `chart_new_orders(stay, run, orders, day, seed, renal=None)` | Charting the doses of the day of orders started during a hospital day (a vasopressor response, a complication's antibiotic or treatment) with the stay's arguments and a generator of its own from the named seed, so no draw of the stay's stream is added; `renal` is passed to the MAR only when given (Issue #4133). |
| `clinosim/modules/drug_safety/mar_holds.py` `mar_hold_reason(drug, scheduled, holds, flags=None)` / `mar_hold_flags(drug, holds)` / `MarHolds` | Whether a scheduled inpatient dose is held (vasoactive infusion, potassium, AKI, lactate; the last applying check gives the reason) — the MAR asks this, never the four checks inline (Issue #4135). |
| `clinosim/modules/drug_safety/vasoactive_hold.py` `vasoactive_infusions(orders)` / `vasoactive_hold_reason(drug, at, infusions)` / `is_vasoactive_infusion(order)` | The vasopressor / inotrope dose hold: the `(start, end)` of a stay's continuous infusions, the reason a dose scheduled during one is held, and whether one order is such an infusion; `MarHolds` is handed the first two, the simulator's vasoactive weaning reads the third (Issue #4209). |
| `clinosim/modules/renal/clearance.py` `cockcroft_gault(age_years, weight_kg, creatinine_mg_dl, sex, *, age_base, denominator, female_factor, guard)` | The one Cockcroft-Gault creatinine clearance (mL/min); the caller passes its coefficients and edge policy (`guard=True`: None for a weight or creatinine that is not positive or an age at or above `age_base`). Never write the equation again (Issue #4136). |
| `clinosim/modules/renal/dose_tiers.py` `creatinine_series(record, unit)` / `dose_periods(series, *, start, end, crcl_of, crcl_below)` | The record's resulted creatinine values and the dose tiers of the VTE prophylaxis over a stay (reduced once, kept reduced); the caller passes the clearance function and the threshold. Never re-derive the tiers (Issue #4200). |
| `clinosim/modules/drug_safety/hyperkalemia.py` `respond_to_hyperkalemia(results, day_results, *, hold, last_day, day, ...)` / `clinosim/modules/renal/renal_replacement.py` `renal_replacement_step(aki, day_results, state, *, day, first_indication_day, last_session_day, ...)` | The after-results responses of an inpatient day, called in this order with the AKI and lactate courses (`aki_course`, `lactate_course`) between and after them: each takes the stay's values before today and returns the new ones (`HyperkalemiaResponse`, `RenalReplacementStep`) for the caller to apply; no draws (Issue #4140). |
| `clinosim/modules/clinical_course/discharge_criteria.py` `DISCHARGE_CRITERIA` / `DischargeCriterion(name, blocks_release, keeps_at_ceiling)` / `DischargeInputs` | The named reasons that block an inpatient's early release or keep the patient at the stay ceiling; the day loop evaluates `any(blocks_release)` and `any(keeps_at_ceiling)` over the list, and a new reason is a new entry whose functions live in the owner module (Issue #4142). |
| `clinosim/modules/clinical_course/complication_handlers/__init__.py` `COMPLICATION_ACTION_HANDLERS` / `run_complication_handlers(event, ctx)`; `clinosim/modules/clinical_course/complication_handlers/context.py` `ComplicationActionHandler(kind, order, applies, run)` / `ComplicationActionEvent` / `ComplicationActionContext` / `complication_action_seed(kind, encounter_id, day, complication)` | The action kinds a triggered complication runs after its antibiotic and treatment steps (non-invasive ventilation, airway, ICU transfer, AKI drug cancellation), in `order`, over the context the simulator implements; a new kind is one handler file and one entry, and its randomness uses `complication_action_seed`, never the stay's RNG (Issue #4183). |
| `clinosim/modules/clinical_course/complication_handlers/antibiotic.py` `ANTIBIOTIC`; `clinosim/modules/clinical_course/complication_handlers/context.py` `TREATMENT_ORDER` | The empirical antibiotic of an infectious complication, handler 10 of the registry: the first-line antibiotic of the protocol `complication_actions.yaml` names, gated by the stay's drug-safety gate (`ComplicationActionContext.gate_medication_orders`), the protocol's `alternative_penicillin_allergy` agent when the gate rules the first line out, charted with `complication_antibiotic_seed`. The day loop runs the handlers below `TREATMENT_ORDER` (`run_complication_handlers(..., before=TREATMENT_ORDER)`), then the treatment / stop step, then the others (Issue #4182). |
| `clinosim/modules/clinical_course/complication_handlers/stop_orders.py` `complication_stop_orders(ctx, day, complication, action, onset)` / `log_anticoagulation_withhold(ctx, regimen_action, onset, reason_key, complication, blocker, stopped_on_day)` / `localize_complication_name(complication, lang)` | The stop markers of a complication's stop action (the running drugs of its classes and the planned VTE prophylaxis, built through `order.stop_marker`, returned to the caller) and the safety-skip record of a withheld therapeutic anticoagulant, over `ComplicationActionContext` (`still_running`, `dvt_prophylaxis_planned`, `protocol_drugs`, `log_safety_skip`); no draws (Issue #4184). |
| `clinosim/modules/clinical_course/complication_handlers/treatment.py` `TREATMENT` | Handler 20 of the complication action registry: the stop markers of a complication's stop actions, its treatment orders (therapeutic anticoagulation with a lead-in to an oral agent, the IV PPI with an oral step-down, the oral C. difficile regimen), gated at placement by `ComplicationActionContext.gate_medication_orders_against` and charted with `complication_treatment_seed`, and the intracranial-hemorrhage withhold; no draws from the stay's stream (Issue #4185). |
| `clinosim/modules/drug_safety/active_medications.py` `active_medications(patient, running=(), *, exclude=None)` | The names the drug-safety gate checks a candidate against: the patient's home medications (empty names dropped, `exclude` rejects), then the running names. A gate path calls this instead of building "home medications plus running orders" inline (Issue #4191). |
| `clinosim/modules/order/medication_course.py` `medication_courses(orders)` / `running_order(orders, drug)` / `has_placed_order(orders, drug)` | The medication courses of one encounter's orders (`clinosim/types/medication_course.py` `MedicationCourse`: `drug_id`, `orders` / `order_ids`, `start`, `stop`), built in list order from the placed medication orders and the stop markers (read through `order.stop_marker`; the drug identity is `same_drug`); the latest order still giving a drug, which a later stop marker ends; and whether any placed order of a drug exists, markers not considered. Counts `stop_marker.running_order.marker_seen`; no draws (Issue #4187). |
| `clinosim/modules/critical_care/oxygen_therapy.py` `o2_target(disease_id)` / `o2_for(spo2, disease_id, rng)` / `spo2_on_oxygen(room_air_spo2, flow, state, disease_id)` | The oxygen therapy of one room-air SpO2 reading: the target below which oxygen starts, the flow and device of a reading below it (one draw from the caller's generator) and the SpO2 recorded on a flow; the vital-sign loop and the terminal course pass the result to `OxygenCourse.resolve` (Issue #4188). |
| `clinosim/modules/encounter/timing.py` `EncounterWindow(start, end=None)` / `place_in_window(when, window, policy="clamp")` | Placing a time (an anchor plus a drawn offset) in its encounter window after the draw, so an order is never dated before the encounter starts: `clamp` holds it at the start (or at a closed end) and counts the move as `encounter.window.clamped` (`end` None: open). |
| `clinosim/modules/drug_safety/engine.py` `rule_keeps()` / `drugs_yielding_to(candidate, active_meds)` / `yield_stop_intent(rule_id)` / `yield_stop_entry(verdict, *, encounter_id, stopped, kept, at, hospital_day)` | The side a pair rule keeps on every path (`keeps`), the running drugs that leave when a drug of that side starts during the stay, and the stop marker's intent phrase and `switch` safety-skip entry of that stop; the day-loop gate calls these instead of special-casing a drug pair; no draws (Issue #4249). |
| `clinosim/modules/order/entry_dose.py` `resolve_entry_dose(spec, home_meds, weight_kg)` | The dose, route and frequency of a protocol drug entry: the home regimen of the same drug resumed (`home_dose: resume`), else the entry's `start_dose` (the weight-based basal-insulin rule reads `weight_kg()` only then), else its own fields; shared by the discharge prescription and the ketoacidosis subcutaneous transition (Issue #4186). |
| `clinosim/modules/metabolic/ketoacidosis_transition.py` `ketoacidosis_subcutaneous_orders(protocol_drugs, *, country_key, encounter_id, patient_id, attending_id, day, day_start, home_meds, weight_kg)` | The subcutaneous basal-insulin order of a resolved diabetic ketoacidosis at the start of the day (None when the protocol lists no basal entry); the caller places it and ends the infusions (Issue #4186). |
| `clinosim/modules/order/stop_marker.py` `stop_marker_order(drug_name, *, stops_order_id, stop_reason, ...)` / `STOP_REASONS` | Writing a stop marker: the one builder of a `DISCONTINUE: <drug>` order, with its id (a complication-hold id for a complication reason) and the typed stop event `Order.stops_order_id` (the running order it stops) and `Order.stop_reason` (a key of `STOP_REASONS`); both are required and an unknown reason raises (Issue #4180). |
| `clinosim/modules/clinical_course/complication_handlers/__init__.py` `complication_discharge_effects(orders, patient, country, *, discharge_time, weight_kg, active_drugs)`; `clinosim/types/complication_discharge.py` `ComplicationDischargeEffects` | What the stay's complications decide for the discharge prescription, as one value (Issue #4201): the entries it adds, the drug classes it rules out and spares, and the home anticoagulants a bleed held; each complication action handler with a `discharge_effects` contributes, in registry order. `build_discharge_rx(complication_effects=)` reads it; never recompute its parts in the simulator. |
| `clinosim/modules/observation/engine.py` `medication_effect_share(drug_id, home_medications, medication_orders, admission_date, current_day)` / `medication_effect_washout_days()` / `medication_effect_onset_days()` | The share of a drug's effect on lab values on a day of a stay: rising linearly over the drug's onset after a course begins, falling linearly over its washout after a stop marker ended its course, from the level reached; a home medication starts at full effect (Issues #4178, #4274). |
| `clinosim/modules/drug_safety/admission_holds.py` `renal_medication_rules()` / `renal_admission_hold_reason()` / `metformin_admission_hold_threshold()`; `clinosim/modules/drug_safety/vital_holds.py` `apply_vital_holds(mars, vitals, baseline, orders=())` / `mar_vital_hold_reason(drug_name, vitals)` / `latest_vitals_at(vitals, at, baseline)` | The admission renal holds of the home medications (drug key → `hold` / `reduce`, the logged reason, the metformin renal threshold; the discharge renal hold list reads the same drug list) and the vital-sign dose holds of the MAR (SBP / HR hold parameters judged on the latest vital signs before each dose, and the permissive-hypertension hold), moved from the simulator (Issue #4207). |
| `clinosim/modules/renal/renal_antibiotic_dose.py` `apply_renal_dose_at_placement(order, patient, admission_time, first_dose_at, context)` / `has_renal_dose_rule(order, country)`; `clinosim/modules/order/mar.py` `earliest_dose_time(order, admission_time, dose_floor=None)` | Deciding the renal dose of an intravenous antibiotic when the order is placed, for its first dose (the earliest time a dose of the order is given), so the order states the dose that is given (Issue #4179); from the creatinine resulted by then, else the home creatinine (row below). |
| `clinosim/modules/observation/engine.py` `medications_being_given(medications)` | The entries of an in-effect list whose drug is still being given on the day (a drug in its washout after a stop dropped): the medications that set a lab's therapeutic range (Issue #4280). |
| `clinosim/modules/order/renal_placement.py` `decide_renal_dose_at_placement(order, patient, admission_time, context, *, dose_floor=None)`; `clinosim/modules/physiology/engine.py` `baseline_creatinine(patient)` | Placing an antibiotic with its renal dose decided (Issue #4179): the one call of every placement site (the daily loop's admission orders and starts, a complication's antibiotic, the unknown-condition stay), from the creatinine resulted by the first dose, else the patient's home creatinine (`baseline_creatinine`, the chronic baseline state's creatinine, passed as `RenalDoseContext.home_creatinine`); records the written first dose of a label-fixed first dose (`Order.renal_first_dose`). The MAR generator decides no dose. |

## 8. FHIR building (Layer 4)

Governing guide: [`fhir-data-generation-logic.md`](fhir-data-generation-logic.md) (subordinate to the code-mapping spec on display rules).

| Helper | Use it for |
|---|---|
| `clinosim/modules/output/fhir_r4/lib/context.py` `BundleContext` | Shared inputs (record, country, roster, hospital config) for every builder. |
| `clinosim/modules/output/fhir_r4/lib/common.py` `system_coding(system_key, code, lang)` / `dual_slot_concept(system_key, code, lang, text=)` | Every Coding and CodeableConcept: the dual-slot rule for English-only systems is built in. |
| `clinosim/modules/output/fhir_r4/lib/common.py` `display_entry(text)` | `{"display": text}` or `{}` — a Coding never carries an empty display. |
| `clinosim/modules/output/fhir_r4/lib/common.py` `build_diagnosis_codeable_concept`, `severity_coding`, `survey_category`, `make_participant`, `build_reference_range`, `build_address`, `build_telecom`, `build_presented_form`, `map_encounter_status`, `entry` | The standard pieces of Condition, Observation, Encounter, Patient and DiagnosticReport resources. |
| `clinosim/modules/output/fhir_r4/lib/dosage.py` `build_dosage_instruction`, `build_route_concept`, `canonicalize_route`, `resolve_timing_repeat`, `is_as_needed_frequency`, `frequency_in_text`, `is_rate_unit`, `augment_iv_dosage_with_rate`, `map_mar_status` | Dosage, route, timing and administration status. |
| `clinosim/codes/route.py` `iter_route_values(data)` / `validate_yaml_route_value(...)` | Walk and validate every route value of a protocol YAML. |
| `clinosim/modules/output/fhir_r4/lib/fhir_time.py` `to_fhir_datetime` / `to_fhir_instant` / `to_fhir_date` / `to_fhir_deceased_datetime` / `tz_suffix_for_country` / `derive_meta_last_updated` | Every FHIR date, dateTime and instant, with the country's time zone. |
| `clinosim/modules/output/fhir_r4/lib/ids.py` `derive_opaque_id` / `structural_key_system` / `wrap_as_identifier` | Resource ids and the identifiers that round-trip structural keys. |
| `clinosim/modules/output/fhir_r4/lib/ecs_extensions.py` `attach_ecs_institutional_extensions` / `build_ecs_institution_extension` / `build_ecs_department_extension` | JP eCS institution and department extensions. |
| `clinosim/modules/output/fhir_r4/demographics/patient.py` `patient_ref` / `clinosim/modules/output/fhir_r4/encounters/encounter.py` `encounter_ref` / `clinosim/modules/output/fhir_r4/conditions/primary_ref.py` `primary_condition_ref` | References to the patient, encounter and primary condition. Never build `"Patient/" + id` by hand. |
| `clinosim/modules/output/fhir_r4/labs/coding_package.py` `load_lab_coding_package(...)` | Lab coding (LOINC / JLAC10) per country. |
| `clinosim/modules/output/fhir_r4/lib/ed_reattribution.py` `EncounterAttribution` / `encounter_attribution(ctx)` | The encounter a resource of a via-ED admission ends on (inpatient or ED bridge), decided once per record on `BundleContext.encounter_attribution` (`EncounterAttribution.of_record(record)`, asked with `EncounterAttribution.encounter_for(resource_type, clinical_time, doc_type)`); never re-derive the IMP id, the bridge id or the ED window per resource (Issue #4192). |
| `clinosim/modules/output/fhir_r4/lib/ed_reattribution.py` `attributed_encounter_id(attribution, encounter_id, resource_type, clinical_time, doc_type)` | The encounter a FHIR builder references for a resource it would attach to `encounter_id`: the ED bridge for an ED-routed resource of a via-ED admission (by its own clinical time, or an ED document type), else `encounter_id`; never re-implement the ED window test in a builder (Issue #4193). |
| `clinosim/modules/output/fhir_r4/lib/ed_reattribution.py` `attributed_order(attribution, encounter_id, resource_type, clinical_time, requester_id)` | The encounter and the requester of a FHIR order (MedicationRequest, ServiceRequest): the encounter of `attributed_encounter_id`, and the stay's ED physician as requester of an order it puts on the ED bridge; an order builder calls it before `_finalize_resource` and writes the requester in every element that repeats it (Issue #4234). |

## 9. Narrative wording (Stage 2 templates)

Governing spec: [`narrative-and-document-generation-spec.md`](narrative-and-document-generation-spec.md).

| Helper | Use it for |
|---|---|
| `clinosim/modules/document/narrative/_vitals_line.py` `format_vitals_line` | The one vital-signs line used by every document. |
| `clinosim/modules/document/narrative/_vitals_line.py` `vitals_in_window` / `latest_vitals_set` | The readings of a time window (a nursing shift) and the latest value of each vital over them. |
| `clinosim/modules/document/narrative/_as_of.py` `in_force_at(records, as_of, key=)` | The dated record (ADL, nursing risk assessment) in force at a document's authored time; never the last of the stay by position. |
| `clinosim/modules/document/narrative/_as_of.py` `recorded_by` / `results_known_at` / `results_after` / `procedures_started_by` / `procedures_after` | Filtering dated records, lab results and procedures to a document's authored time; a note never compares times inline. |
| `clinosim/modules/document/narrative/_prescription_line.py` `prescription_bits(med, lang, drug_name=, show_route=)` | The dose, route, frequency and days of a prescription line (ED take-home prescription, discharge summary, outpatient SOAP); never read raw `frequency` / `days_supply`. |
| `clinosim/modules/document/narrative/_visit_reason.py` `join_sentences(sentences, lang)` | Sentences as one paragraph without doubling a terminator they already end with (the terminator-safe join). |
| `clinosim/modules/document/narrative/renderers/section_builders/chief_complaint.py` `encounter_chief_complaint(ctx)` / `chief_complaint_texts(ctx)` | The encounter's one chief complaint, and the displayed and recorded complaint texts to test a presented symptom against. |
| `clinosim/modules/document/narrative/_outpatient_results.py` `known_labs(ctx)` / `note_time(ctx)` / `latest_lab_stage(code, stored, labs)` | The lab results known at an outpatient note's time and the chronic stage they state. |
| `clinosim/modules/document/narrative/_progress_exam.py` `agreeing_clauses(text, states, lang)` | Dropping an exam clause that a reading of the note's period contradicts (the daily progress note). |
| `clinosim/modules/document/narrative/renderers/_exam_agreement.py` `agreeing_clauses(text, states, lang)` | The same for a disease exam against the arrival reading (the ED note and the H&P). |
| `clinosim/modules/document/referral_recipient.py` `is_transfer_disposition` / `pick_external_hospital` | The recipient of a referral letter: only on a transfer-of-care disposition, a deterministic pick of the country's external hospitals. |
| `clinosim/modules/document/narrative/_narrative_interpretation_thresholds.py` `bmi_band` / `bp_band` | BMI and blood-pressure wording bands. |
| `clinosim/modules/document/narrative/_safety_skips.py` `safety_skip_line` | The sentence for a held or skipped dose (safety event). |
| `clinosim/modules/document/narrative/_template_helpers.py` `allergen_display` | Allergen names in documents. |
| `clinosim/modules/document/narrative/_hedging.py` `hedged_phrase` | Hedged clinical phrasing chosen deterministically. |
| `clinosim/modules/document/narrative/_chronic_soap.py` `resolve_chronic_soap` | Chronic-condition SOAP text for outpatient notes. |
| `clinosim/modules/document/narrative/_replacement_localization.py` `localize_token` | Localizing a token inside a replacement-strategy section. |
| `clinosim/modules/document/narrative/renderers/_shared_helpers.py` `ordered_chronic_conditions(ctx)` | The patient's chronic problem list for a note: every condition, the encounter's own problem first. |
| `clinosim/modules/order/mar_schedule.py` `admin_hours_from_frequency(freq_per_day)` / `first_dose_time(order, day, admission_time, *, given_from, order_day, admin_hours, patient_id)` / `first_dose_delay_min(patient_id, order_id, kind)` / `first_dose_spacing_sec(interval_hours)` / `start_day(order, admission_time)` / `given_dose_text(order, patient, weight_kg=None)` / `prn_category(drug_name)` / `is_triggered_prn(order)` | The MAR schedule: the admin-hour slots of a prescribed frequency, the first dose given off the schedule (a hash of the order, no random draw) and the spacing that follows it, the dose an administration records, the first hospital day of a scheduled order and the PRN trigger class (Issue #4208). Moved verbatim from the medication pipeline. |
| `clinosim/modules/order/mar.py` `generate_mar(patient, orders, day, admission_time, *, roster, rng, ...)` | The daily MAR of the placed medication orders: every inpatient loop and every order started during a day charts its doses through it (scheduled slots, the first dose off the schedule, the dose holds of `drug_safety.mar_holds`, the renal first-dose adjustment). Its only draw from `rng` is the staff assignment (Issue #4206). Moved verbatim from the medication pipeline. |
| `clinosim/modules/order/mar_schedule.py` `no_amount_dose_text(order)` | The dose an administration records when its order states no amount or rate: the order's authored dose instruction (`dose_text_en`), else empty; never the drug name (Issue #4291). Every MAR writer that has no structured dose uses it. |

Japanese counterpart: [`shared-helpers-catalog.ja.md`](shared-helpers-catalog.ja.md).
