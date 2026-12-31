# Recipe: add a country

Japanese: [`country.ja.md`](country.ja.md). Index: [`README.md`](README.md).

**What you add.** A country folder `clinosim/locale/<cc>/` and the four entries that live outside it. The complete guide, with the profile fields, the implementations, the FHIR profiles and the testing checklist, is [`docs/add-your-country.md`](../add-your-country.md); its table "What fails loudly and what falls back" says what each missing file does. This page is the measured sequence of the scaffold.

**Worked example.** `XX`, a copy of `clinosim/locale/us/` with `code: XX` in `country.yaml`, on a throw-away copy of this branch that was not committed. The values were the US ones; a real country replaces every one of them with its own sourced data, which the scaffold does not check.

## Files you touch

In the order the example stopped.

| # | File | What goes in it | What failed without it |
|---|---|---|---|
| 1 | `clinosim/locale/<cc>/` (copy of `us/`) and `country.yaml` (`code`, `healthcare_system`, `fhir_profiles`, `features`) | The country profile; a country exists when this file exists (there is no country-to-directory map) | A missing file of the folder: see the table of `docs/add-your-country.md` (the run stops for `addresses.yaml`, `care_practice.yaml`, `population_genetics.yaml`; the others fall back or leave values absent, silently) |
| 2 | `clinosim/config/<stem>.yaml` | The healthcare-system config named by `healthcare_system` | The example reused `us` and did not exercise this row |
| 3 | `clinosim/locale/shared/naming_rules.yaml` | A top-level `xx:` block | `KeyError: 'xx'` in `load_naming_rules` (`clinosim/locale/loaders/demographics.py`), at the first patient |
| 4 | `clinosim/modules/population/reference_data/anthropometric_reference.yaml`, `pediatric_growth` | A block `XX:` of height, weight and head circumference per age and sex | `pediatric_growth countries must be the supported countries ['JP', 'US', 'XX'], got ['JP', 'US']` at load |
| 5 | `clinosim/modules/encounter/reference_data/minor_burn.yaml` and `minor_laceration.yaml`, `diagnosis_variants[].codes` | A `xx:` code in each variant | `ValueError: invalid encounter condition YAML: minor_burn.yaml` |
| 6 | The code files and mappings of your country (`clinosim/codes/data/`, `code_mapping_*.yaml`) | Registered codes with their authoritative snapshots | `tests/unit/codes/test_diagnosis_code_coverage.py`; see [add a drug](drug.md), [add a lab](lab.md) |
| 7 | `tests/unit/docs/test_configuration_spec_guards.py::test_unvalidated_locale_yamls_list_only_shrinks` and its list `tests/unit/unvalidated_locale_yamls.txt` | Every YAML of the new folder either has a model or is listed there (the list is meant to shrink, so prefer a model) | The test names every file of the folder without a model |
| 8 | `tests/unit/modules/disease/test_disease_entry_completeness.py` (`_DISEASE_TABLES`) | The country's `disease_incidence` (with the `risk_factors` of each entry) and `seasonal_modifiers` of `demographics.yaml`, declared as the `us` and `jp` ones are, with the diseases the country has no value for in the allow-list and the reason | `test_every_per_disease_table_is_declared`: "a YAML mapping keyed by disease ids is not declared in _DISEASE_TABLES: [('clinosim/locale/<cc>/demographics.yaml', ('disease_incidence',)), ...]" |
| 9 | `tests/unit/core/test_country_profile_3140.py::test_supported_countries_are_the_profile_directories` | The new code in the pinned tuple `('JP', 'US')` | `assert ('JP', 'US', 'XX') == ('JP', 'US')` |
| 10 | A named implementation or a FHIR profile clinosim does not know | A core edit (`IMPLEMENTATION_MODULES` in `clinosim/country_profile.py`); a profile family is data (`fhir_profile_families.yaml`), only its builder code is new | Not exercised |

After rows 1, 3, 4 and 5 `clinosim simulate --country XX --population 5 --seed 42 --format fhir-r4` ran to the end. The full unit, module and simulator suite failed 7 tests on the example: three are rows 7 to 9, and the four others (`test_unknown_country_raises` in `tests/unit/modules/test_target_los_config_resolver.py`, `test_unsupported_country_raises` in `tests/unit/modules/identity/test_identity.py`, `test_a_country_without_a_profile_has_no_code[XX]` in `tests/unit/countries/test_country_checks_use_countries_2838.py`) and `tests/unit/countries/test_country_policy_3143.py::test_third_country_fails_loudly_where_its_data_is_missing` use `XX` as the code of a country that does not exist, which is a property of the example's code, not of the recipe. Use a code that is really yours and, if a test names it as the unsupported one, change the test.

## Order

1. Copy the folder, set `code`; run the command above and fix each stop (rows 3 to 5).
2. Replace every value of the scaffold with the country's own, with sources; this is most of the work, and nothing checks it.
3. Run the testing checklist of `docs/add-your-country.md`, including the two-runs byte comparison.

## Check

```bash
clinosim simulate --country XX --population 5 --seed 42 --format fhir-r4 --output <dir>
pytest tests/unit/docs/test_add_your_country_scaffold.py tests/unit/locale tests/unit/codes/test_diagnosis_code_coverage.py
```

## Sources the entry must cite

Every table of the folder cites its source in a comment: the census or registry of the country for demographics and names, the national laboratory society for reference ranges, the code system's authority for the code mappings. A value copied from `us/` and not replaced is a placeholder, and the pull request says so.

## See also

[`docs/add-your-country.md`](../add-your-country.md), [`docs/reference/extension-guide.md`](../reference/extension-guide.md).
