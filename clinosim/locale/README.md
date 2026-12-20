# `clinosim.locale` — locale-specific config bundles

## Purpose

Ships the country-specific data bundles that the rest of the
simulator consumes: name pools, address formats, demographic
distributions, formatting rules, per-country code-mapping tables
(diagnosis / drug / lab / procedure), reference ranges, immunization
schedules, and identity conventions.

Two locales ship out of the box:

- **US** (`us/`) — English names, US address format, RxNorm / LOINC /
  ICD-10-CM code mappings, US-specific reference ranges and
  demographics.
- **JP** (`jp/`) — Japanese names + kana, JP address format
  (都道府県 / 市区町村 / 番地), YJ / JLAC10 / HOT / ICD-10-JP code
  mappings, Japanese identity conventions (マイナンバー) and
  microbiology / susceptibility mappings.

International code registries themselves (ICD, LOINC, RxNorm, …)
were migrated to [`clinosim.codes`](../codes/README.md) and no
longer live here.

## Scope

- **In scope**: name pools, address templates, demographics
  distributions, per-country code-mapping tables (drug / lab /
  procedure / diagnosis / microbiology), reference ranges,
  immunization schedules, formatting rules, and identity-format
  YAMLs consumed by disease / observation / medication modules.
- **Out of scope**: the international code registries themselves
  (`clinosim/codes/`), the modules that consume the locale data
  (`clinosim/modules/*/`), the top-level country configuration YAMLs
  (`clinosim/config/{us,japan}.yaml`).

## Public API

`clinosim/locale/__init__.py` is **empty by design** — callers import
the loader helpers directly:

```python
from clinosim.locale.loader import (
    load_names,                     # (country) -> dict[str, Any]
    load_addresses,                 # (country) -> dict[str, Any]
    load_demographics,              # (country) -> dict[str, Any]
    load_formatting,                # (country) -> dict[str, Any]
    load_reference_ranges,          # (country) -> dict[str, Any]
    load_identity_config,           # (country) -> dict[str, Any]
    load_naming_rules,              # (country) -> dict[str, Any]
    load_code_mapping,              # (domain, country) -> dict[str, str]
    load_chronic_medications,       # () -> dict[str, Any] (shared)
    load_chronic_followup,          # () -> dict[str, Any] (shared)
    load_med_terms,                 # () -> multi-language catalog (shared med_terms.yaml)
    load_med_terms_ja,              # () -> dict[str, dict[str, str]] (deprecated alias)
    load_narrative_display_dict,             # () -> dict[str, str] (shared)
    load_department_display,        # () -> dict[str, dict[str, str]] (shared)
)
from clinosim.locale.text import (
    resolve_text,                   # (value, language) -> str
)
```

The list above is a commonly used subset: `clinosim.locale.loader`
re-exports 103 names in its `__all__` — 62 `load_*` functions plus
display / code-lookup helpers (`drug_code`, `lab_code`,
`map_diagnosis_code`, `department_display`, `lab_display`,
`lab_result_display` (qualitative results from `shared/lab_result_terms.yaml`,
Issue #3031), `condition_stage_display` (stage labels from
`shared/condition_stage_labels.yaml`, Issue #3032), …) —
implemented in
`clinosim/locale/loaders/` (`clinical.py`, `country_parameters.py`, `demographics.py`,
`fhir_identity.py`, `medical_display.py`, `narrative.py`).

Display names live in `clinosim/codes/`. `load_med_terms_ja` is a deprecated `ja`-only
view of `load_med_terms`. `load_code_mapping("drug", country)` unions
`<country>/code_mapping_drug.yaml` with the drug-identity catalog
`clinosim/codes/data/drugs.yaml` (the yaml wins on key collision). JP has no
such file: JP drug codes are the catalog's YJ products, picked by route through
`clinosim.codes.drugs.jp_drug_code` (Issue #2347).

## Determinism

Not applicable — the package is a data-loader layer. All loaders are
`@lru_cache`-decorated (bounded cache keys: country string), so
repeated calls return the identical `dict` instance. YAML parsing is
via `yaml.safe_load`, which is deterministic byte-in → dict-out.

## Dependencies

- `pyyaml` for YAML loading (via `clinosim.datafiles.load_data_yaml`
  in `_io.py`; `i18n.py` imports it directly).
- Standard library `pathlib`, `functools`, `typing`, `re`,
  `dataclasses`.
- Import-time `clinosim.*` dependencies: `clinosim.datafiles`
  (`_io.py`), `clinosim.countries` (`lang_for` / `normalize_lang` /
  `is_jp` in `text.py`, `free_text.py`, `localized.py`,
  `loaders/demographics.py`) and `clinosim.codes` (`data_table` in
  `loaders/medical_display.py`).
- Lazy imports inside function bodies: `clinosim.codes.drugs` and
  `clinosim.codes.system_key_for` (drug catalog union / drug code
  lookup) and `clinosim.codes.route` (route vocabulary validation of
  `chronic_medications.yaml`).
  Consumers pass the returned dicts into their own types.

## Constants and configuration

- **`_LOCALE_DIR`** = `Path(__file__).parent` (in `_io.py`) — root of
  the locale bundle at import time.
- **`_country_dir(country)`** — the locale directory is the lower-case
  country code. The supported countries are the directories that hold a
  `country.yaml` (`clinosim.country_profile.supported_countries`).
- **Safeguard** — `_country_dir` rejects any resolved directory
  name that starts with `_`. This prevents `_template/` (the
  new-locale scaffold) from ever being usable as a real country —
  attempting `country="_template"` raises `ValueError`. Adding a new
  country must not use a leading underscore.
- **`@lru_cache`** — all loaders are memoised; the cache key is the
  (country, [domain]) tuple, so cache size stays bounded across a
  run.
- **`resolve_text`** convention: a string value is returned as-is; a
  `{lang: string}` dict returns the requested language with a
  fallback to English. This is the mechanism modules use to keep
  YAML records human-readable in both locales without duplicating
  files.

## Directory contents

```
clinosim/locale/
  __init__.py                     (empty by design — import direct
                                   from .loader / .text)
  loader.py                       re-export facade (103 names, 62 of
                                   them public load_* functions)
  _io.py                          shared YAML primitives (_LOCALE_DIR,
                                   _country_dir,
                                   _load_yaml, fallback defaults)
  loaders/                        @lru_cache YAML loaders by topic:
                                   clinical, country_parameters, demographics, fhir_identity,
                                   medical_display, narrative
  text.py                         resolve_text (multi-language text
                                   resolution helper)
  i18n.py                         t(key, lang, **params) phrase
                                   translator over the shared phrase
                                   catalogs
  localized.py                    localized / localized_field / label /
                                   language_slot — the one retrieval
                                   API for localized strings and fields
  table.py                        LocalizedTable base class for display
                                   and translation tables
  free_text.py                    free-text medication / procedure /
                                   allergen name translator
  clinic_calendar.py              is_clinic_day / clinic_visit_day — the
                                   days scheduled outpatient care is held
                                   (clinic_calendar.yaml, Issue #3018)
  _root/country.yaml              country-profile defaults every country
                                   inherits (Issue #3140; loaded and
                                   validated by clinosim.country_profile;
                                   docs/design-guides/country-profile-spec.md)
  us/                             US-specific bundle (27 YAMLs):
                                   addresses, ambulatory_visit_length,
                                   care_practice, chronic_followup_interval
                                   (the US diabetes follow-up interval,
                                   Issue #5074), ckd_under60_prevalence,
                                   clinic_calendar,
                                   country (profile overrides),
                                   code_mapping_{diagnosis,discharge_disposition,drug,lab,procedure},
                                   code_status_rates, demographics, egfr_equation,
                                   facility_identity (the hospital's NPI,
                                   phone and address, Issue #4832),
                                   family_history_prevalence, formatting,
                                   identity, immunization_schedule,
                                   population_genetics,
                                   maintenance_dialysis_share, sogi_demographics,
                                   stage_initial_distribution (the US
                                   starting CKD stage mix) and
                                   chronic_onset_rates (the US yearly CKD
                                   onset rate), Issue #5069,
                                   marital_status (census marital status by
                                   sex and age band, and the emergency-contact
                                   relationship conditional on it,
                                   Issue #3189), names, reference_range_lab
  jp/                             JP-specific bundle (40 YAMLs — the US
                                   set minus ckd_under60_prevalence,
                                   code_mapping_drug and sogi_demographics, plus
                                   code_mapping_{icd10_form,loinc,medication_category,procedure_receipt,snomed},
                                   care_level_rates,
                                   chronic_followup_interval (Japan's own
                                   chronic follow-up intervals, Issue #5057),
                                   stage_initial_distribution (Japan's own
                                   starting CKD stage mix) and
                                   chronic_onset_rates (Japan's own yearly
                                   CKD onset rate), Issue #5065,
                                   code_mapping_microbiology,
                                   code_mapping_microbiology_susceptibility,
                                   code_mapping_vaccination_reason,
                                   external_organizations,
                                   checkup_report_items (health-checkup
                                   item codes of the report
                                   Observations, Issue #3154; body
                                   measurements, Issue #3167),
                                   (its own facility_identity holds the
                                   hospital's 医療機関コード, Issue #3129),
                                   patient_instructions_ja,
                                   practitioner_qualifications,
                                   checkup_questionnaire,
                                   encounter_type_profiles)
  shared/                         cross-locale data (43 YAMLs), e.g.
                                   actuarial_life_table, chemo_regimens
                                   (chemo regimen library), chronic_followup,
                                   chronic_medications, chronic_onset_min_age,
                                   condition_mortality_smr, country_language,
                                   department_display,
                                   encounter_disposition_defaults,
                                   fallback_defaults, iv_infusion_defaults, med_terms,
                                   naming_rules, narrative_* (9 files),
                                   perinatal, specialty_routing
  shared/longitudinal/            longitudinal attribute catalog (64
                                   YAMLs; see its README)
  _template/                      new-locale scaffolding — README + all
                                   required YAMLs stubbed. Never resolvable
                                   as a country per the leading-underscore
                                   guard.
```

## Extending — adding a new locale

1. Create `clinosim/locale/<cc>/` (two-letter ISO country code,
   lowercase; **must not start with `_`**). Copy `_template/` as the
   scaffold; `country.yaml` (the country profile, overrides of
   `_root/country.yaml` only) makes the directory a supported country.
2. Populate the bundle following the shape of `us/` or `jp/`:
   - `names.yaml` — first / family / phonetic name pools.
   - `addresses.yaml` — postal-format templates and city / region
     pools.
   - `demographics.yaml` — age / sex / ethnicity distributions.
   - `code_mapping_{diagnosis,drug,lab,procedure}.yaml` — clinical
     key → national code resolution.
   - `formatting.yaml` — phone / date / currency formatting.
   - `reference_range_lab.yaml` — country-typical lab reference
     intervals.
   - `immunization_schedule.yaml` — country vaccination schedule.
   - Other `code_mapping_*.yaml` files as needed (JP adds
     `microbiology` + `microbiology_susceptibility`).
3. Add `clinosim/locale/<cc>/country.yaml` (copy
   `_template/country.yaml`): the country profile that makes the country
   supported and selects its code systems, FHIR profiles and features.
4. Add a top-level `clinosim/config/<country>.yaml` for the country
   healthcare-system defaults (`lab_frequency_multiplier`,
   `discharge_criteria`, `target_los_multiplier`, code-system names)
   and name it in the country profile (`healthcare_system: <stem>` in
   `clinosim/locale/<cc>/country.yaml`).
5. Extend the country dispatch in the modules that switch on
   `SimulatorConfig.country`.
6. Add integration tests covering the new country.

See also [`docs/add-your-country.md`](../../docs/add-your-country.md).

## Testing

```bash
pytest tests/unit -k locale -q
pytest tests/integration -k locale -q
```

About 80 test files reference `clinosim.locale`, covering loader
validation, `_template` guard, `resolve_text` fallback chain, and
per-country YAML shape assertions.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
