# `fhir_r4/lib/` — shared FHIR R4 builder library

## Purpose

Shared low-level fragment helpers imported by every clinical-domain
builder subpackage under [`fhir_r4/`](../README.md). `common.py`,
`context.py`, `dosage.py`, `ecs_extensions.py`, `fhir_time.py`,
`localization.py`, `reference_data.py` and `ids.py` are the leaf
layer — each helper produces a FHIR *fragment* (a Coding, a
CodeableConcept, a Bundle entry, a UCUM quantity, a Dosage, a
datetime string, a JP eCS extension) or the shared `BundleContext`
rather than a top-level resource, so resource-builder modules import
from them without cycling back through the adapter facade.
`inline_bb.py` and `ed_reattribution.py` are the exceptions: they
import builder helpers from the domain subpackages (see below).

The former `_fhir_common` compat shim has been removed; import
directly from the `lib` module that owns a helper (Issue #545
rename).

## Scope

- **In scope**:
  - `context.py` — `BundleContext` dataclass (the read-only context
    every `_bb_*` builder receives).
  - `common.py` — fragment helpers: `entry`, `survey_category(lang)`,
    `build_address`, `build_telecom`, `build_presented_form`,
    `build_reference_range`, `build_diagnosis_codeable_concept`,
    `iter_diagnosis_mapping_targets`, `infer_severity`,
    `severity_coding`, `make_participant`, `map_encounter_status`,
    plus non-exported helpers (`system_coding`, `dual_slot_concept`,
    `display_entry`, `_escape_html`, `_social_category`).
  - `ecs_extensions.py` — the JP-CLINS eCS institution / department
    extensions (`build_ecs_institution_extension`,
    `build_ecs_department_extension`,
    `attach_ecs_institutional_extensions`); the institution number is
    the hospital's 10-digit 医療機関コード (`hospital_institution_code`,
    from `locale/jp/facility_identity.yaml`, Issue #3129);
    `_JP_ECS_DEPARTMENT_PLACEHOLDER` = the JA display of the
    `primary_care` department + extension URLs
    (`_JP_ECS_INSTITUTION_NUMBER_EXT_URL`,
    `_JP_ECS_DEPARTMENT_EXT_URL`, `_JP_ECS_INSTITUTION_ID_SYSTEM`).
  - `jp_profiles.py` — JP Core / JP-CLINS profile and
    identifier-system URIs used in more than one place (`JP_*_PROFILE`,
    `JP_*_SYSTEM`); every builder imports these instead of writing the
    literal (Issue #2842, guarded by
    `tests/unit/output/test_jp_uri_constants_2842.py`).
  - `profile_meta.py` — `profile_meta(resource_type, country, *fhir_profiles)`
    / `declared_profiles(...)`: the `meta.profile` URLs of a resource type
    for the FHIR profiles the country profile applies
    (`profile.uses(name)`), read from
    `clinosim/codes/data/fhir-profiles-<name>.yaml` (Issue #3145). A
    `<ResourceType>/<variant>` key (`Observation/LabResult`,
    `DiagnosticReport/Radiology`, ...) reads the table's `variants`
    section, for a profile variant the builder declares itself (Issue #3201).
  - `dosage.py` — MedicationRequest / MedicationAdministration
    Dosage helpers (`build_dosage_instruction`, `build_route_concept`,
    `canonicalize_route`, `augment_iv_dosage_with_rate`,
    `resolve_iv_infusion_default`, `map_mar_status`, and the
    re-exported `strip_protocol_prefix`). `patientInstruction` is composed
    by the output language's entry in `_PATIENT_INSTRUCTION_COMPOSERS`
    (Japanese: route templates from `locale/jp/patient_instructions_ja.yaml`);
    other languages use the frequency timing phrase (Issue #3216).
  - `fhir_time.py` — FHIR date / dateTime / instant formatting
    (`to_fhir_date`, `to_fhir_datetime`, `to_fhir_instant`,
    `tz_suffix_for_country`, `derive_meta_last_updated`) with
    `_JST_TZ_SUFFIX = "+09:00"` / `_UTC_TZ_SUFFIX = "Z"`. Emitted
    timestamps are truncated to whole seconds (`truncate_fraction`, never
    rounded; Issue #3698).
  - `text_notation.py` — chart notation of dose text and measured hold
    reasons, from `reference_data/emitted_text_notation.yaml`.
  - `localization.py` — EN / JA text localisation dispatch
    (`localize_drug_name`, `localize_fixed_label`, `code_lookup`,
    and re-exports of the free-text translator, which now lives in
    `clinosim.locale.free_text` together with the
    `_RATE_ADJUSTMENT_SUFFIX_RE` regex).
  - `reference_data.py` — profile URIs, canonical URLs, code-system
    URLs including `_JP_CONDITION_SEVERITY_CS`.
  - `inline_bb.py` — inline building-block builders that
    stay here instead of in a clinical-domain subpackage;
    exports 11 `_bb_*` functions
    (`_bb_patient`, `_bb_coverage`, `_bb_encounters`,
    `_bb_conditions`, `_bb_occupation`, `_bb_vitals`,
    `_bb_medication_requests`, `_bb_discharge_medication_requests`,
    `_bb_medication_admins`, `_bb_procedures`, `_bb_practitioners`)
    that the parent `builder.py` registers alongside the split
    builders. It imports `_build_*` helpers from the clinical-domain
    subpackages. New builders MUST go into the clinical-domain
    subpackages; do not extend `inline_bb.py`.
  - `generator_metadata.py` — sidecar `_generator_metadata.json`
    emission at cohort export time. Constants:
    `_SIDECAR_FILENAME = "_generator_metadata.json"`,
    `_RECENT_MERGES_LIMIT = 30`, `_PR_NUMBER_RE = r"\(#(\d+)\)\s*$"`.
  - `used_codes.py` — `UsedCodesCatalog`: accumulates the codes of the
    emitted resources while the export writes and writes
    `catalog/codes-used.ndjson` next to `fhir_r4/` (Issue #3762).
  - `ed_reattribution.py` — the ED routing of a via-ED admission's
    resources from the IMP encounter to its synthetic ED bridge encounter
    (the document walker `reattribute_encounter_to_ed_bridge`
    was removed by Issue #4193, the document builders route the ED note and
    ED triage note themselves; the time walker `reattribute_ed_phase_by_time` was removed by Issue #4234, every builder of a routed resource sets its encounter. Issue #3672: orders, results, doses and
    procedures dated in the ED window `[admission - admitted_ed_stay(), admission)` go to the bridge; Issue #3866: a MedicationAdministration carries it in its `context`, an ImagingStudy is dated by `started`, and the imaging-report Composition by the start of the ImagingStudy it describes; Issue #3888: a MedicationRequest or ServiceRequest on the bridge is requested by the stay's `ed_physician_id`, with the recorder / performer that repeats the requester, and keeps its requester when the stay has no ED physician),
    `ed_window_of_record(record)` and `is_time_in_ed_window(window, value)` (the one ED-window predicate, also used to group lab panel reports by Encounter, Issue #3958),
    and `vital_sign_encounter_id(vs, ctx)`, which
    places the ED arrival vital-sign set (`data_source == "ed_triage"`)
    and its NEWS2 / GCS on that bridge (Issue #3243), and a set taken outside the primary encounter's period on the record's other outpatient encounter whose period holds it (the companion vaccination visit, Issue #3656); `vital_sign_encounter_end(vs, ctx)` gives the end of that Encounter (the ED window end for the bridge), which the vital-sign time offsets do not pass (Issue #3959).
    `EncounterAttribution` (Issue #4192): the record's primary encounter id, the IMP id and ED bridge id of a via-ED admission, the ED window and the stay's ED physician (`ed_physician_id`, Issue #4234), built once per record by `EncounterAttribution.of_record(record)` and stored on `BundleContext.encounter_attribution` by `_build_bundle` (`encounter_attribution(ctx)` reads it, building it from `ctx.record` when a caller did not fill it); `encounter_for(resource_type, clinical_time, doc_type)` gives the encounter id of a resource the builders would attach to the primary encounter.
    `attributed_encounter_id(attribution, encounter_id, resource_type, clinical_time, doc_type)` (Issue #4193): the encounter a builder references for a resource it would attach to `encounter_id` (the bridge for an ED-routed resource of a via-ED admission, else `encounter_id`; counts `fhir.ed_attribution.by_builder` for each resource it puts on the bridge); every builder of a routed resource calls it (results, reports, imaging, doses, procedures, ED documents, and Issue #4234 vital signs, nursing scores and rehabilitation sessions). `attributed_order(attribution, encounter_id, resource_type, clinical_time, requester_id)` (Issue #4234): `(encounter id, requester id)` of a MedicationRequest or ServiceRequest, the requester being the stay's ED physician for an order the attribution puts on the bridge; the order builders call it before `_finalize_resource`, so the requester carries its Practitioner display. `imaging_study_start(study)` is the start of a CIF imaging study, the clinical time of its imaging-report Composition.
  - `ids.py` — opaque Resource.id derivation (Issue #349):
    `CLINOSIM_IDENTIFIER_SYSTEM_PREFIX = "urn:clinosim:identifier:"`,
    `structural_key_system(kind)` (returns
    `urn:clinosim:identifier:<kind>`), `derive_opaque_id`,
    `wrap_as_identifier`.
- **Out of scope**: any FHIR-resource-specific builder — those live
  in the sibling clinical-domain subpackages.

## Public API

`lib/__init__.py` is a namespace stub (`__all__ = []`); each module
declares its own `__all__`. The most-used entry points:

```python
from clinosim.modules.output.fhir_r4.lib.context import BundleContext   # dataclass
from clinosim.modules.output.fhir_r4.lib.common import (
    entry,                                # (resource) -> Bundle entry dict
    survey_category,                      # (lang) -> survey category CodeableConcept list
)
from clinosim.modules.output.fhir_r4.lib.ecs_extensions import (
    build_ecs_institution_extension,      # (country) -> JP eCS institution extension
    build_ecs_department_extension,       # (department_text="") -> extension
    attach_ecs_institutional_extensions,
)
from clinosim.modules.output.fhir_r4.lib.dosage import (
    build_dosage_instruction,             # (order, country, body=None) -> Dosage | None
    build_route_concept,                  # (raw_route, country) -> CodeableConcept | None
    map_mar_status,                       # (status) -> MedicationAdministration.status
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import (
    to_fhir_date, to_fhir_datetime, to_fhir_instant,
    tz_suffix_for_country, derive_meta_last_updated,
)
from clinosim.modules.output.fhir_r4.lib.localization import (
    localize_drug_name,                   # re-exported from clinosim.locale.free_text
    localize_fixed_label,                 # (en_label, country) -> str
)
from clinosim.modules.output.fhir_r4.lib.inline_bb import (
    # 11 legacy _bb_* builders (registered by the parent facade)
    _bb_patient, _bb_coverage, _bb_encounters, _bb_conditions,
    _bb_occupation, _bb_vitals, _bb_medication_requests,
    _bb_discharge_medication_requests, _bb_medication_admins,
    _bb_procedures, _bb_practitioners,
)
from clinosim.modules.output.fhir_r4.lib.generator_metadata import write_generator_metadata
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import attributed_encounter_id, attributed_order
from clinosim.modules.output.fhir_r4.lib.ids import (
    CLINOSIM_IDENTIFIER_SYSTEM_PREFIX,    # "urn:clinosim:identifier:"
    structural_key_system,                # (kind) -> URI
    derive_opaque_id,                     # (prefix, structural_key, hash_len=12) -> str
    wrap_as_identifier,                   # (structural_key, system) -> Identifier dict
)
```

## Determinism

Not applicable — pure helpers over passed-in inputs. `generator_metadata`
reads the current git HEAD at export time to record the sidecar
provenance; the sidecar is intentionally not part of the byte-diff
scope (see `write_generator_metadata` docstring).

## Dependencies

- `clinosim.modules._shared` — `strip_protocol_prefix`; `clinosim.countries` — `lang_for`.
- `clinosim.codes` — `get_system_uri`, `lookup`, `display`,
  `is_english_only_system`; `codes.icd10`, `codes.prefectures`,
  `codes.ucum`, `codes.snomed`, `codes.procedures`, `codes.drugs`.
- `clinosim.locale` — `loader` (display maps, code mappings,
  reference ranges, frequency tokens, IV-infusion defaults),
  `loaders.medical_display`, `localized`, `table`, `free_text`.
- `clinosim.datafiles` — `load_data_yaml` (`dosage.py`).
- `clinosim.types.encounter` — `ED_DEPARTMENT_ID`, `ED_WARD_ID` (the ED bridge Encounter of `inline_bb.py`; Issue #3998).
- `clinosim.modules.observation.engine` — `therapeutic_range`
  (`common.build_reference_range`, lazy import).
- `clinosim.log` and `clinosim.__version__`
  (`generator_metadata.py`).
- `re`, `datetime`, `dataclasses`, `hashlib`, `json`, `subprocess` —
  standard library.
- `inline_bb.py` / `ed_reattribution.py` import the clinical-domain
  subpackages (`ed_reattribution.py` also
  `clinosim.modules.document.narrative.registry`); nothing in `lib/`
  imports the `builder.py` facade.

## Constants and configuration

- **`_FHIR_ID_PATTERN`** — the FHIR R4 spec-mandated id pattern
  (`[A-Za-z0-9\-\.]{1,64}`). Not in `lib/`: it is defined only in
  `../builder.py` (used by `_fhir_id_is_spec_valid`, a fail-soft
  check in the NDJSON writer).
- **`_JST_TZ_SUFFIX = "+09:00"`** / **`_UTC_TZ_SUFFIX = "Z"`**
  (`fhir_time.py`) — timezone-suffix constants for the `to_fhir_*`
  formatters + downstream post-processing. A country's own suffix is its
  country profile `timezone` (`clinosim/locale/<cc>/country.yaml`), which
  `tz_suffix_for_country` returns; `Z` only when no country is in scope.
- **`CLINOSIM_IDENTIFIER_SYSTEM_PREFIX = "urn:clinosim:identifier:"`**
  — namespace prefix for every clinosim-internal identifier system
  (`HAI_EVENT_ID_SYSTEM`, staff identifier system, etc.).
- **eCS placeholders** (`ecs_extensions.py`) — used when the cohort
  does not have a real institution number / department code (JP eCS
  profile requires the fields; the placeholders satisfy the
  cardinality without claiming a real facility).
- **`_RECENT_MERGES_LIMIT = 30`** (`generator_metadata.py`) — cap on
  the number of recent-merge PR numbers recorded in the sidecar.

## Directory contents

```
clinosim/modules/output/fhir_r4/lib/
  __init__.py                        namespace-only (no re-exports)
  common.py                          fragment helpers (entry, survey_category, address / telecom / reference range / diagnosis / severity ...)
  context.py                         BundleContext dataclass
  dosage.py                          Dosage / route / IV-rate / MAR-status helpers
  ecs_extensions.py                  JP eCS institution / department extensions + placeholders
  fhir_time.py                       to_fhir_date / datetime / instant + tz suffix constants
  localization.py                    en / ja text localisation dispatch
  reference_data.py                  profile URIs + code-system URIs
  inline_bb.py                       11 legacy _bb_* builders (do not extend — split to domain subpackages instead)
  generator_metadata.py              _generator_metadata.json sidecar emission
  used_codes.py                      used-codes catalog accumulator (catalog/codes-used.ndjson)
  ed_reattribution.py                EncounterAttribution + attributed_encounter_id + attributed_order
  ids.py                             CLINOSIM_IDENTIFIER_SYSTEM_PREFIX + structural_key_system + derive_opaque_id + wrap_as_identifier
  sig_dose.py                        coded amount of a dose instruction stated in words, such as "1 drop" (reference_data/sig_dose_amounts.yaml)
  supply.py                          amount of medicine a supply period holds: MedicationDispense.quantity and dispenseRequest.quantity (reference_data/dispense_quantity_units.yaml)
  text_notation.py                   notation rules of emitted text (reference_data/emitted_text_notation.yaml)
  us_core_terminology.py             extra codings US output adds to meet a US Core value set
```

## Testing

```bash
pytest tests/unit -k "fhir_common or lib or generator_metadata or ed_reattribution or structural_key" -q
```

The AD-60 audit plug-ins (hai, antibiotic, order, imaging,
document, triage) import many constants from this layer for their
`canonical_constants` cross-checks; a rename here fails those audit
runs.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
