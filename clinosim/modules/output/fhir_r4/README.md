# `fhir_r4/` — FHIR R4 output subsystem

## Purpose

Emits FHIR R4 Bulk-Data NDJSON from generated CIF (AD-31 —
one NDJSON per resource type + `manifest.json`, no per-encounter
Bundle wrapping). Owns the AD-56 `register_bundle_builder` /
`_BUNDLE_BUILDERS` plug-in surface, per-domain resource builders
(eight clinical-domain subpackages), shared FHIR fragment helpers
(`lib/`), and the post-processing pipeline (`post_process/`) that
finalises timestamps, JP-CLINS profiles, specimens, and bundle
stripping.

`convert_cif_to_fhir` is the top-level entry point every downstream
adapter calls (the built-in `FhirR4Adapter` in
[`../adapters_builtin.py`](../adapters_builtin.py) wraps it).

## Scope

- **In scope**: `_BUNDLE_BUILDERS` registry + `register_bundle_builder`
  + `available_builders`; `convert_cif_to_fhir` orchestrator
  (reads CIF via `CIFReader`, walks patients, calls every builder,
  applies post-processing, writes NDJSON per resource type + manifest);
  `_build_bundle` fan-out; `_fhir_id_is_spec_valid` guard;
  `_sort_ndjson_by_id_inplace` post-write sort; the eight clinical
  domain subpackages (`assessments/`, `conditions/`, `demographics/`, `documents/`,
  `encounters/`, `labs/`, `medications/`, `procedures/`); the
  shared library (`lib/`); the post-processing pipeline
  (`post_process/`).
- **Out of scope**: CIF generation itself; adapter registry
  ([`../adapter.py`](../adapter.py)); CIF writer / reader
  ([`../cif_writer.py`](../cif_writer.py) +
  [`../cif_reader.py`](../cif_reader.py)); JSON serialisation
  (delegated to Python's `json` module).

## Public API

```python
from clinosim.modules.output.fhir_r4 import (
    convert_cif_to_fhir,             # (cif_dir, output_dir, country, narrative_version="current") -> None
    register_bundle_builder,         # (fn) — AD-56 plug-in registration
    available_builders,              # () -> list[str] of registered builder names
)
from clinosim.modules.output.fhir_r4.lib.context import (
    BundleContext,                   # dataclass passed to every _bb_* builder
)
from clinosim.modules.output.fhir_r4.lib.common import (
    entry,                           # (resource) -> Bundle entry dict
    survey_category,                 # (lang) -> [{coding: [...]}] survey category CodeableConcept
)
from clinosim.modules.output.fhir_r4.lib.ecs_extensions import (
    build_ecs_institution_extension, # JP JP_Organization_eCS institution
    build_ecs_department_extension,
    attach_ecs_institutional_extensions,
)
```

`__all__` of `fhir_r4/__init__.py` is the three public names above
plus private names re-exported from `builder.py` for tests
(`_AFTER_DEATH_ALLOWED_RESOURCE_TYPES`,
`_AFTER_DEATH_START_GATED_RESOURCE_TYPES`, `_BUNDLE_BUILDERS`,
`_POST_SNAPSHOT_ALLOWED_RESOURCE_TYPES`, `_build_bundle`,
`_drop_entries_after_death`, `_drop_entries_after_snapshot`,
`_fhir_id_is_spec_valid` — the NDJSON-writer id guard). The after-death gate is
a guard: an Encounter that still ends after the death keeps a full dateTime
`period.end` (the time of death, else the end of the death day) and its
`classHistory` / `location` periods are clipped the same way (Issue #3633). The `lib/`
helper modules each declare their own `__all__`; see
[`lib/README.md`](lib/README.md).

Every `_bb_*` bundle-builder function implements the same signature:
`_bb_<resource>(ctx: BundleContext) -> list[dict]`. The default
registry holds 59 builders: 40 in the eight domain subpackages (including
the Goal and CarePlan builders of Issue #4830 and the two health status
assessment builders of Issue #4831, US output only), 11 in
`lib/inline_bb.py` (Patient, Coverage, Encounter, Condition,
Occupation, vitals, MedicationRequest / discharge MedicationRequest,
MedicationAdministration, Procedure, Practitioner) and 8 newborn
builders in [`clinosim/modules/newborn/fhir_emit.py`](../../newborn/fhir_emit.py).
Domain-README files enumerate the per-family builders.

## Determinism

- FHIR emit is a pure serialisation over already-generated CIF; no
  RNG use, no seed offset in `ENRICHER_SEED_OFFSETS`.
- **Byte-identity contract** (AD-31 + AD-16): a given
  `(cif_dir, country, narrative_version)` tuple produces
  byte-identical NDJSON across runs.
- `_sort_ndjson_by_id_inplace` sorts each written NDJSON by resource
  id post-write so line order is deterministic regardless of
  traversal order.
- `_fhir_id_is_spec_valid` checks the FHIR spec 64-char id +
  `[A-Za-z0-9\-\.]` character class in the NDJSON writer of
  `convert_cif_to_fhir`; it is fail-soft (invalid ids are counted
  per resource type and logged as a warning, the write proceeds).

## Dependencies

- `clinosim.countries` — `lang_for` (and `clinosim.modules._shared` helpers
  in individual builders).
- `clinosim.country_profile` — each finishing pass and profile structure runs
  where `profile.uses("jp_core" | "jp_clins" | "jp_echeckup" | "us_core")`
  says the country applies the FHIR profile it serves (Issue #3203).
- `clinosim.modules.output.cif_reader` — `CIFReader` for structural
  + narrative-version-merged CIF load.
- `clinosim.codes` — code-system URI + display lookup.
- `clinosim.locale.loader` — locale-scoped code-mapping YAMLs.
- `clinosim.modules.newborn.fhir_emit` — the seven `_bb_newborn_*`
  builders in the registry.
- `clinosim.log` — export progress events.
- Every domain subpackage imports `lib.context.BundleContext` +
  shared fragment helpers. `lib/common.py` itself has no domain
  imports, but `lib/inline_bb.py` imports builder helpers from the
  domain subpackages, so `lib/` as a whole is not a leaf.
- `heapq`, `json`, `os`, `re`, `tempfile`, `uuid` — standard library
  (serialisation + the external-merge NDJSON sort).

## Constants and configuration

- **Bundle-builder registry** — `_BUNDLE_BUILDERS: list[Callable]`
  in `builder.py` (re-exported by `__init__.py`). List order is
  emission order. Every `_bb_*` builder used by `_build_bundle` is
  imported at module top and listed; an import-time assert enforces
  the `_bb_` prefix. `register_bundle_builder` appends a new builder
  without editing the file (AD-56), rejects names without the `_bb_`
  prefix (`ValueError`) and de-duplicates by function name.
- **FHIR resource-id shape**: each builder owns its id scheme (e.g.
  `allergy-{patient_id}-{nn}`, `loc-ward-{ward}`, `sr-…`, `doc-…`;
  `lib/ids.py` derives opaque ids); the ID prefix constants are owned
  by their respective modules
  (`DOC_REFERENCE_ID_PREFIX` etc. in
  [`clinosim.modules.document`](../../document/README.md);
  `SR_ID_PREFIX` / `PLACER_ORDER_NUMBER_SYSTEM` etc. in the
  `labs/service_request.py` file).
- **`BundleContext`** (`lib/context.py`): the read-only context
  passed to every `_bb_*` builder. Fields: `record`, `country`,
  `roster_map`, `hospital_config`, `patient_data`, `patient_id`,
  `is_readmission`, `prior_encounter_id`, `primary_dx_code`,
  `admit_dx_code`, `admit_dx_system`, `primary_enc_id`,
  `patient_sex`, `encounter_resource_index`, `snapshot_date`,
  `emitted_mr_ids`.
- **JP-CLINS extensions** (`lib/ecs_extensions.py`):
  `build_ecs_institution_extension`,
  `build_ecs_department_extension`,
  `attach_ecs_institutional_extensions` — the eCS (electronic
  Clinical Statement) institution / department extensions the
  JP-CLINS Composition profile requires.
- **Post-processing pipeline** ([`post_process/`](post_process/README.md)) —
  bundle-level pipeline (Issue #556): timestamp
  normalisation, JP-CLINS profile URIs, specimen synthesis, strip
  passes.

## Generated narrative

`post_process/narrative.py` gives every resource that has no `text` a
one-line generated narrative when it is written (`builder.py::write`, the
single serialisation point, so no builder is edited): `text.status` is
`generated` and `text.div` is one escaped `<p>` inside an XHTML-namespace
`<div>`: the resource type, its name or main code display, `subject`
reference, one date and the status, for example
`Observation; Heart rate; subject Patient/p1; 2026-03-01T10:00:00Z; status final`.
An existing `text` (CarePlan, Goal, documents) is never replaced; the output
is deterministic. It answers the FHIR best-practice rule dom-6.

Decision (five axes): data quality and module responsibility favour one
generic generator at the writer over per-builder edits; clinical and
temporal coherence hold because the text only restates fields the resource
already carries (nothing is invented); statistically the cohort is unchanged.
Countries are listed in `reference_data/generated_narrative.yaml`: **US only**.
The text is English and built from FHIR element names, so JP, which needs
Japanese EHR wording, is left unchanged. Measured on a 108-resource JP sample
(JP-CLINS 1.13.0 and JP-eCheckup 1.7.0 loaded, `-locale en-US`): adding the
English narrative removes all 108 dom-6 warnings and leaves the 23 errors
identical, so a Japanese-language generator would be a pure warning cleanup;
until one exists JP stays off. On the US cohort
(`-p 300 -s 300 --start 2026-01-01 --end 2026-06-30`) the NDJSON grows by
12.6 % (48.7 MB to 54.9 MB).

## Directory contents

```
clinosim/modules/output/fhir_r4/
  __init__.py                        thin re-export facade (public + back-compat private names)
  builder.py                         convert_cif_to_fhir + _BUNDLE_BUILDERS registry + _build_bundle + snapshot / death reconciliation + NDJSON sort
  lib/                               shared FHIR fragment helpers (common / context / dosage / ecs_extensions / fhir_time / localization / reference_data / inline_bb / generator_metadata / ids / ed_reattribution)
  assessments/                       US Core health status assessments: SDOH / PHQ-9 / exercise / disability screening (QuestionnaireResponse + Observation) and pregnancy status / intent (US only; see its README)
  demographics/                      Patient / RelatedPerson / Practitioner / FamilyMemberHistory / smoking + alcohol Observation
  encounters/                        Encounter / CareTeam / CareLevel / Location + Organization (facility) / Endpoint
  medications/                       MedicationRequest + MedicationAdministration
  labs/                              Observation (lab + vitals) / DiagnosticReport / ServiceRequest / microbiology / ImagingStudy / blood_type / anthropometrics / stage_scale_observations / _reference_ranges / coding_package + coding_strategy
  procedures/                        Procedure / Immunization / Device + DeviceUseStatement / nursing (survey Observation) / oxygen_therapy
  conditions/                        Condition / AllergyIntolerance / ClinicalImpression / HAI Condition / CodeStatus (custom Observation) / advance directives (US) / primary_ref
  documents/                         Composition / DocumentReference / DocumentReference (checkup / eCheckup) / imaging_report / referral_orgs / jp_clins/ (per-document JP-CLINS section builders)
  medications/dispense.py            US Core MedicationDispense pass (pharmacy fills of the take-home prescriptions + patient-reported adherence; US only; see medications/README)
  provenance/                        US Core Provenance pass (author / role / time / organization of the clinical records; US only; see its README)
  post_process/                      bundle-level pipeline (datetime normalise / profile / specimen / strip / populate)
  reference_data/                    FHIR-layer yaml: us_medication_dispense (medications/dispense.py) + clinosim_drug_dosing_conventions + mhlw_ecs_non_oral_route_markers + jp_medication_dosage_ecs (post_process/populate.py), evaluation_orders (labs/service_request.py) + provenance_authorship (provenance/) + implant_devices (procedures/) + advance_directives and care_goals (conditions/, care_goals also encounters/) + health_assessments (assessments/) + encounter_visit_type (encounters/) + generated_narrative (the countries that get a generated `text` summary) + emitted_text_notation (lib/text_notation.py), procedure_category (procedures/), sig_dose_amounts and dispense_quantity_units (lib/sig_dose.py, lib/supply.py); each file's header says what it is
```

## FHIR resource → domain mapping (canonical table)

| FHIR resource | Domain module |
|---|---|
| Patient | `demographics/patient.py` (registry entry `_bb_patient` in `lib/inline_bb.py`) |
| Coverage | `lib/inline_bb.py` (`_bb_coverage`) |
| Observation (occupation) | `lib/inline_bb.py` (`_bb_occupation`) |
| Practitioner + PractitionerRole | `demographics/practitioner.py` |
| RelatedPerson (emergency contact) | `demographics/related_person.py` |
| FamilyMemberHistory | `demographics/family_history.py` |
| Observation (smoking / alcohol / social) | `demographics/smoking_alcohol.py` |
| Encounter | `encounters/encounter.py` |
| CareTeam | `encounters/care_team.py` |
| CareLevel (custom `jp-care-level` Observation) | `encounters/care_level.py` |
| Location + Organization | `encounters/facility.py` |
| Endpoint | `encounters/endpoint.py` |
| MedicationRequest + MedicationAdministration | `medications/medications.py` (registry entries in `lib/inline_bb.py`) |
| MedicationStatement (a held home medication) | `medications/held_statement.py` |
| Observation (lab + vitals) | `labs/observations.py` (`_bb_vitals` registry entry in `lib/inline_bb.py`) |
| Observation (height / weight / BMI / head circumference) | `labs/anthropometrics.py` |
| Observation (chronic-disease stage scale) | `labs/stage_scale_observations.py` |
| Newborn Apgar / bilirubin / CCHD Observation; metabolic-screen ServiceRequest / Specimen / Observation / DiagnosticReport | [`clinosim/modules/newborn/fhir_emit.py`](../../newborn/fhir_emit.py) |
| DiagnosticReport | `labs/diagnostic_report.py` |
| ServiceRequest | `labs/service_request.py` |
| Observation (microbiology) | `labs/microbiology.py` |
| ImagingStudy | `labs/imaging_study.py` |
| Observation (ABO + RhD) | `labs/blood_type.py` |
| — (JP-CLINS lab code loader) | `labs/coding_package.py` |
| — (JP-CLINS lab code dispatch) | `labs/coding_strategy.py` |
| Procedure | `procedures/procedures.py` (registry entry `_bb_procedures` in `lib/inline_bb.py`) |
| Procedure (oxygen-therapy session) | `procedures/oxygen_therapy.py` |
| Immunization | `procedures/immunization.py` |
| MedicationDispense (US only) | `medications/dispense.py` (`build_medication_dispense_resources`, called by `_build_bundle` after the death and snapshot gates, before Provenance; not a `_bb_*` builder) |
| QuestionnaireResponse + screening Observation (US only) | `assessments/screening.py` (`_bb_screening_assessments`) |
| Observation (pregnancy status / intent, US only) | `assessments/pregnancy.py` (`_bb_pregnancy_assessments`) |
| Provenance (US only) | `provenance/builder.py` (`build_provenance_resources`, called by `_build_bundle` after the death and snapshot gates; not a `_bb_*` builder) |
| Device + DeviceUseStatement | `procedures/device.py` |
| Observation (nursing flowsheet) | `procedures/nursing.py` |
| Condition (primary + secondary + chronic) | `conditions/conditions.py` |
| AllergyIntolerance | `conditions/allergy_intolerance.py` |
| ClinicalImpression | `conditions/clinical_impression.py` |
| Condition (HAI) | `conditions/hai.py` |
| CodeStatus (custom Observation) | `conditions/code_status.py` |
| Advance directive DocumentReference, ADI / treatment-preference / care-experience Observations, portable-medical-order ServiceRequest (US) | `conditions/advance_directive_resources.py` |
| Composition | `documents/composition.py` |
| DocumentReference | `documents/documents.py` |
| DocumentReference (checkup / eCheckup) | `documents/document_reference_checkup.py` |
| Composition (imaging report) | `documents/imaging_report.py` |

### A visit names the problem-list code, not a less specific one (Issue #4879)

A visit that names its disease by the generic family code (bare category such as `N18`, or an unspecified `.9` form such as `F32.9`) while the problem list holds a more specific code of the same family (`N18.6` / JP `N18.5` for a dialysis patient, `F32.2`) is about that problem. `primary_ref.specific_problem_code` is the single rule: `Encounter.reasonCode` carries the problem-list code, and `needs_admission_diagnosis_condition` (read by both the Condition and the Encounter builders) emits no extra admitting Condition. A visit code that is itself specific (`J44.1` beside `J44`) is not merged into the general entry (Issue #4891): it keeps its own Condition, which the discharge diagnosis and every other reference of the stay point at; `visit_diagnosis_refinement.yaml` says whether it is an episode (resolved at discharge) or a refinement of the ongoing disease (stays active). An admitting diagnosis refined by the final diagnosis of the same stay (sepsis `A41.9` admitted, `A41.59` discharged) stays: they are the admission and discharge roles of one stay.

The encounter-diagnosis Condition of a stay admitted through the ED begins at the ED arrival (`onsetDateTime`), not at the admission, so that the orders written in the ED are never dated before the Condition they name as their reason; `recordedDate` stays the admission time (Issue #4909).


## Enricher wiring

Not applicable — this is a serialisation layer, not an enricher. It
is not registered with `register_builtin_enrichers` and has no seed
offset in `ENRICHER_SEED_OFFSETS`.

## Used-codes catalog

`convert_cif_to_fhir` feeds every resource it writes to a `UsedCodesCatalog` ([`lib/used_codes.py`](lib/used_codes.py)) and, once the export is done, writes `catalog/codes-used.ndjson` next to the output directory (never inside it) and records the path in `cif/metadata.json` as `used_codes_catalog`. The accumulator only reads the emitted resource, holds one entry per distinct `(kind, system, code[, route])` plus a set of interned patient ids, and changes nothing that is emitted (the NDJSON of `fhir_r4/` is byte-identical with and without it). One line per code: `kind`, `resource`, `element`, `system`, `code`, `display`, `count`, `patients`, plus the attributes the resource states for the kind (medication route and dose unit, observation value type / unit / reference range / specimen / components, imaging modality and body site, order categories, the Observation codes a coded value answers). Two kinds are catch-alls: `coded-element` (every Coding at an element no specific kind covers, extensions included, at its FHIR path, except the status-like elements bound to fixed FHIR value sets, `FIXED_VALUE_SET_ELEMENTS`) and `unit` (every UCUM code of a Quantity, per element), so a coded element a release adds appears without a change to the catalog. The kinds and their source elements are tabulated in [`docs/reference/output-formats.md`](../../../../docs/reference/output-formats.md) ("Used-codes catalog"); tests in `tests/unit/output/test_used_codes_catalog_3762.py` and `tests/integration/test_used_codes_catalog_3762.py` (catalog vs. a full scan of the data, both ways, US and JP), `tests/unit/output/test_used_codes_catch_all_5128.py` and `tests/integration/test_used_codes_complete_5128.py` (every coding and UCUM unit of a US and a JP dataset is in the catalog).

`release_catalog.py` builds the release counterpart: `clinosim catalog-codes --country US|JP` (`simulator/cli_catalog_codes.py`) lists every code the version can emit in the same line format without `count` and `patients`. It resolves the reference data through the functions the builders resolve with (`_resolve_medication_concept`, `build_route_concept`, `_build_lab_observation`, `resolve_culture_code`, `dual_slot_concept`, the code-system registries; the order, encounter, relationship, observation-value, body-site and route kinds are in `release_catalog_coded.py`, which calls the order, report, encounter and assessment builders and tables), turns each code into a minimal resource, passes it through `_finalize_resource` and feeds the same `UsedCodesCatalog`; the result is an upper bound (a drug name is listed with every order route; each order is also fed as a `MedicationAdministration` and, for US, a `MedicationDispense`, and each diagnosis code as the `reasonCode` of an `Encounter`, a `Procedure` and a `MedicationAdministration`). The catch-all `coded-element` kind cannot be enumerated for a release (every element an extension or a free-standing coding appears at), so the release lists only those its resources carry and the subset test leaves it out; every other kind, `unit` included, keeps the subset invariant. The `unit` lines are listed by `release_catalog_units.py` from the fixed reference data (the analyte units, the vital-sign definitions, the dose texts of the protocols, the infusion defaults, the care goals) at every element the builders write a Quantity at. The release workflow attaches the US and JP files and appends the difference from the previous release (`diff_catalogs`) to the release notes. Test: `tests/integration/test_release_catalog_subset_3763.py` (a dataset's used codes are a subset, US and JP).

## US Core profile declarations

A US resource declares the US Core 9.0.0 profile it meets in `meta.profile`; none declares one it does not meet. The registry is [`fhir-profiles-us-core.yaml`](../../../codes/data/fhir-profiles-us-core.yaml): `profiles` (one profile per resource type), `dispatch` (category / code rules for Observation, DiagnosticReport and DocumentReference), `variants` (a profile a builder declares itself, such as the vital signs) and `exclusions` (a US Core resource type with no declaration, and why). `_apply_us_core_profile` applies the first two in the finishing pass and keeps a profile a builder declared. A profile was declared only after the HL7 validator 7.0.9 (`-ig hl7.fhir.us.core#9.0.0`, 30 resources per group) reported no error with it. Guards: `tests/unit/output/test_us_core_profile_declarations_4827.py` (every US Core resource type is declared or excluded with a reason) and `tests/integration/test_us_core_profile_declarations_4827.py` (a US cohort).

| Resource | Profile | Declared |
|---|---|---|
| Observation, category laboratory (lab results, microbiology) | `us-core-observation-lab` | yes |
| Observation, tobacco smoking status (LOINC 72166-2) | `us-core-smokingstatus` | yes |
| Observation, occupation (11341-5) | `us-core-observation-occupation` | yes |
| Observation, alcohol use history, apnea-hypopnea index, 24-hour fluid totals, resuscitation status | `us-core-simple-observation` | yes |
| Observation, survey (GCS, NEWS2, Braden, PHQ-9 ...) | `us-core-observation-screening-assessment` | yes |
| DiagnosticReport, category LAB (a microbiology report states LAB and MB) | `us-core-diagnosticreport-lab` | yes |
| DiagnosticReport, radiology and questionnaire-score reports | `us-core-diagnosticreport-note` | yes |
| DocumentReference, clinical notes | `us-core-documentreference` | yes |
| CareTeam, FamilyMemberHistory, PractitionerRole, ServiceRequest, Specimen | `us-core-<lowercase type>` | yes |
| Device, not implantable (infusion pump, catheter, ventilator) | `us-core-device` | no: the profile is the implantable device with its UDI, and only those declare it |
| Medication | `us-core-medication` | no: no Medication resource is emitted (the drug is `MedicationRequest.medicationCodeableConcept`) |
| Composition, ClinicalImpression, DeviceUseStatement, Endpoint, ImagingStudy, MedicationAdministration | none | US Core publishes no profile |

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Built-in FHIR adapter | [`../adapters_builtin.py`](../adapters_builtin.py) (`FhirR4Adapter.convert`) | Wraps `convert_cif_to_fhir` for the AD-58 registry. |
| Downstream tools | (external) | NDJSON + manifest.json per Bulk Data Access spec — HAPI FHIR, InferNo, etc. |

## Testing

```bash
pytest tests/unit -k "fhir or output" -q
pytest tests/integration -k "fhir or export or servicerequest_chain or document_chain or hai_susceptibility" -q
```

Each domain subpackage has its own README + tests; audit runs
(`clinosim audit run`) exercise the AD-60 module audit plug-ins
(hai / antibiotic / order / imaging / document / triage), several of
which cross-verify FHIR emission contracts.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
