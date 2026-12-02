# `fhir_r4/conditions/` — Condition / AllergyIntolerance / ClinicalImpression / HAI / CodeStatus builders

## Purpose

Emits every FHIR R4 resource in the "condition + clinical impression"
family: `Condition` (primary + secondary + chronic + HAI),
`AllergyIntolerance`, `ClinicalImpression`, and the CodeStatus
survey `Observation` (custom SNOMED resuscitation-status). Also
owns the **canonical primary-Condition reference resolver**
(`primary_ref.primary_condition_ref`) that every downstream builder
(Encounter.reasonReference / diagnosis[].condition, Procedure /
MedicationRequest reasonReference) MUST use so the encounter's
primary reason points at the SAME `Condition.id` everywhere.

## Scope

- **In scope**: `_build_conditions` (primary + secondary + chronic
  Condition builder; its registry wrapper `_bb_conditions` lives in
  [`../lib/inline_bb.py`](../lib/inline_bb.py)); an acute stroke admission's
  principal and admission Conditions take `onsetDateTime` from
  `Encounter.last_known_well` (`_apply_last_known_well`, Issue #3558) while
  `recordedDate` stays the admission time; `_bb_allergy_intolerances`;
  `_bb_clinical_impressions`; `_bb_hai_conditions` (HAI-derived
  Condition from `extensions["hai"]`); `_bb_code_status` (custom
  survey `Observation`, JP encounters carry
  `meta.profile = JP_Observation_Common`); `primary_condition_ref`
  + `primary_condition_ref_from_codes` + `is_chronic_primary` +
  `_matching_chronic_index` + `_icd_base` (canonical
  primary-Condition resolver); `_ecs_diagnosis_type_extension`,
  `_bodysite_for`, `_jfagy_coding_for_category` (JP-specific
  fragment builders).
- **Out of scope**: `Immunization` (that lives in
  [`../procedures/immunization.py`](../procedures/immunization.py),
  not here — immunization is a Procedure family FHIR resource
  despite its clinical proximity to conditions);
  condition / allergy / impression **generation** (in
  [`clinosim.modules.diagnosis`](../../../diagnosis/README.md),
  [`clinosim.modules.allergy`](../../../allergy/README.md),
  [`clinosim.modules.document`](../../../document/README.md) for
  `ClinicalImpression`,
  [`clinosim.modules.hai`](../../../hai/README.md) for HAI events,
  [`clinosim.modules.code_status`](../../../code_status/README.md));
  code registries themselves ([`clinosim/codes/`](../../../../codes/)).

## Public API

Every builder is registered with the parent facade
(`_BUNDLE_BUILDERS` in
[`../builder.py`](../builder.py)); outside callers rarely import
them directly. Named builder functions:

```python
from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions  # (record, patient_id, country) -> list[dict]
from clinosim.modules.output.fhir_r4.lib.inline_bb import _bb_conditions            # registry wrapper
from clinosim.modules.output.fhir_r4.conditions.allergy_intolerance import _bb_allergy_intolerances
from clinosim.modules.output.fhir_r4.conditions.clinical_impression import _bb_clinical_impressions
from clinosim.modules.output.fhir_r4.conditions.hai import _bb_hai_conditions
from clinosim.modules.output.fhir_r4.conditions.code_status import _bb_code_status

# Canonical primary-Condition resolver (imported by other resource families)
from clinosim.modules.output.fhir_r4.conditions.primary_ref import (
    primary_condition_ref,             # (record, patient_id, encounter_id) -> Condition.id
    primary_condition_ref_from_codes,  # (record, patient_id, encounter_id, primary_code, admission_code)
    is_chronic_primary,                # (record) -> bool  (encounter primary is a chronic problem)
    chronic_condition_id,              # (patient_id, code, rank) -> opaque Condition.id
    encounter_primary_condition_id,    # (patient_id, encounter_id) -> opaque Condition.id
)
```

## Determinism

Not applicable — every builder is a pure function of the input CIF
record. No RNG, no time-of-run dependence; the parent facade sorts
the emitted NDJSON by resource id so line order is deterministic.

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`, `countries.lang_for`.
- `clinosim.country_profile` — `profile.uses("jp_core" | "jp_clins")` gates
  the JP Core `meta.profile` and the JP-CLINS eCS DiagnosisType extension
  (Issue #3145); the URLs come from `lib/profile_meta.py`.
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — fragment helpers
  (`system_coding`, `build_diagnosis_codeable_concept`,
  `infer_severity`, `map_diagnosis_code`, `severity_coding`,
  `to_fhir_date`, `survey_category`, `BundleContext`).
- `clinosim.modules.output.fhir_r4.lib.localization` — JP display
  localisation helpers.
- `clinosim.codes` — `get_system_uri`, `system_key_for`, `lookup`
  for ICD-10 / ICD-10-CM / SNOMED / JP-Core `jp-core-*`
  code display.
- `clinosim.modules.output.fhir_r4.lib.ids` — opaque id derivation
  (`derive_opaque_id`, `structural_key_system`).
- `..demographics.patient.patient_ref`,
  `..encounters.encounter.encounter_ref` — reference helpers.
- `clinosim.modules.document` — `ALLERGY_ID_PREFIX`,
  `CLINICAL_IMPRESSION_ID_PREFIX`;
  `clinosim.modules.code_status.engine.load_reference`;
  `clinosim.modules.diagnosis.nonspecific_codes.is_visit_reason_zcode`;
  `clinosim.codes.snomed.snomed_for("stage", ...)`.
- `clinosim.modules.disease.protocol.load_all_disease_protocols` and
  `clinosim.codes.icd10.is_icd10_shaped` — a `working_diagnoses[].disease_id`
  that holds a disease id (an in-hospital new disease) is coded by that
  protocol's primary ICD code; a value that resolves to no ICD code emits
  no Condition, so a disease key never appears under an ICD system
  (Issue #3028).
- Builders read CIF records as dicts / attribute objects via
  `get_attr_or_key`; they import no `clinosim.types` classes.
- No dependency on the parent `__init__.py` (no cycle back through
  the adapter facade).

## Constants and configuration

- **Canonical primary-Condition resolver** (`primary_ref.py`) —
  single-source-of-truth rule:
  - Given an encounter's `clinical_diagnosis.discharge_diagnosis_code`
    (or admission-code fallback), compare it against the patient's
    `chronic_conditions[].code`: an exact code match wins, otherwise the
    first chronic with the same 3-char ICD base.
  - **Match** → return the patient-scoped chronic Condition id
    (structural key `chronic-{patient_id}-{ICD code}`, `-n{rank}` among entries of the same code). Emitting a
    parallel encounter-primary Condition would duplicate the row and
    drift ICD granularity (e.g. I50 vs I50.9).
  - **No match** → return the encounter-scoped id (structural key
    `{encounter_id}-primary`).
  - De-duplication in `_build_conditions` is by the full emitted
    (country-mapped) code, not the 3-char category (Issue #3333): E11.65,
    E11.311 and E11.42 on one patient are three Conditions; two source
    codes that map to one emitted code (JP) are one Condition. The one
    exception is E11.9 (without complications): it is not emitted beside
    a complication code E11.x (Issue #3873, `condition_mutex`); the
    other chronic Conditions keep their index-based ids and an E11.9
    follow-up's primary resolves to the complication's Condition.
  - Ids are opaque (Issue #854): `cond-` + 12 hex chars of
    sha256(structural key), via `_resolve_condition_id`.
  - Every downstream builder that references the encounter's
    primary reason MUST call `primary_condition_ref` so the
    reference always points at the SAME emitted `Condition.id`.
- **ICD-10 dispatch**: US emits ICD-10-CM billable codes; JP emits
  WHO ICD-10 4-char (JP-Core convention). The mapping lives in
  [`clinosim/locale/jp/code_mapping_diagnosis.yaml`](../../../../locale/jp/code_mapping_diagnosis.yaml).
- **Allergen coding**: SNOMED CT (allergens + reaction manifestations).
  On JP-CLINS output `AllergyIntolerance.code` instead carries the
  allergen's JFAGY code from allergens.yaml `country_codes.JP` (Issue
  #3128: JP_AllergyIntolerance_VS holds the JFAGY CodeSystems only; a
  drug-class allergy takes the JFAGY medication dummy code), with the
  allergen's Japanese name in `code.text`. The No Known Allergies record
  keeps SNOMED CT and claims JP Core only, not the eCS profile. No RxNorm
  coding is emitted.
- **HAI coding**: ICD-10-CM (US billable) + WHO ICD-10 (JP) +
  SNOMED CT International — dual-coded per the AGENTS.md
  `dual-slot` convention.
- **JP eCS diagnosis-type extension**: `_ecs_diagnosis_type_extension`
  emits the JP-CLINS `JP_Condition_eCS` diagnosis-type extension on
  JP Conditions (`principal`, `admitting`, `differential`,
  `clinical`).
- **CodeStatus profile**: JP encounters gain
  `meta.profile = "http://jpfhir.jp/fhir/core/StructureDefinition/JP_Observation_Common"`
  on the custom survey Observation.

## Directory contents

```
clinosim/modules/output/fhir_r4/conditions/
  __init__.py                    namespace stub (builders imported by ../builder.py and ../lib/inline_bb.py)
  conditions.py                  _build_conditions (primary + secondary + chronic) + JP eCS diagnosis-type / bodySite helpers
  allergy_intolerance.py         _bb_allergy_intolerances + JP fagy category coding
  clinical_impression.py         _bb_clinical_impressions
  hai.py                         _bb_hai_conditions (from extensions["hai"])
  code_status.py                 _bb_code_status (custom survey Observation)
  primary_ref.py                 primary_condition_ref + is_chronic_primary + _icd_base + opaque Condition id helpers (canonical resolver)
```

## Testing

```bash
pytest tests/unit -k "condition or allergy_intolerance or clinical_impression or hai_condition or code_status" -q
pytest tests/integration -k "document_chain or hai" -q
```

The audit runs (`clinosim audit run --module hai` /
`--module document`) exercise this family transitively — HAI
Condition emission is guarded by the `hai` AD-60 plug-in, and
ClinicalImpression + primary-Condition-ref invariants are guarded
by the `document` AD-60 plug-in (49-check lift_firing_proof).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
