# Configuration and reference data — specification

Status: **normative**. Every change that adds or reads a reference-data YAML, a configuration table, an age-banded table or a constant follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md).

Related specs, linked rather than restated:
- How YAML is authored and read (`load_data_yaml`, `metadata.kind`, file placement), code tables and value sets: [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md) §3.1 / §3.6.
- Where a constant lives (YAML or Python): [`documentation-and-code-quality-policy.md`](documentation-and-code-quality-policy.md) §5 / §5.1.
- Loader conventions (path constants, `@lru_cache`, owner accessors): [`implementation-rules.md`](implementation-rules.md) §5.

## 1. Principles

1. **One reader, one shape check.** Reference data is read through its owner module's loader, and its shape is checked when it is loaded, not when a key is first missed. For a module's reference YAML (`clinosim/modules/<module>/reference_data/*.yaml`) and a simulator reference YAML (`clinosim/simulator/reference_data/*.yaml`) a Pydantic model with `extra="forbid"` does this, so a malformed or unknown key fails loudly at load time. The locale and code-table YAMLs are not yet model-validated (§5).
2. **One table per fact.** A value used by several stages (a follow-up interval, a named condition, an age-banded rate) lives in one table, and every stage reads that table through one accessor.
3. **One interpretation of a key format.** Shared key formats (age bands, code groups) are parsed by one helper, so every table spells and reads them the same way.
4. **Every rule has a guard.** Each rule names the test that enforces it; a rule without one is listed in §5.

## 2. Loading and validating

| Rule | Canonical code | Guard |
|---|---|---|
| Every data YAML is parsed by the one reader and declares its `metadata.kind`. | `clinosim/datafiles.py::load_data_yaml`, `data_metadata` | `tests/unit/test_data_yaml_conventions_2465.py` |
| A module's reference YAML is validated at load by a Pydantic model, so a missing required key or a wrong type fails at import. The guard checks every `modules/<module>/reference_data/*.yaml` file: the code that names the file must load it through `load_validated_yaml` or a model (`Model.model_validate` / `Model(**data)`), and no file is exempt. A model also rejects unknown keys (`ConfigDict(extra="forbid")`), and an open map is a typed `dict[str, X]` field, never `extra="allow"`. Codes the YAML names are checked to exist through `clinosim.codes`. A new key is added to the model first (AD-69). A validation error raised through `load_validated_yaml` carries the note `in <path>`, so the traceback names the file; its type and message are unchanged. | per module: `modules/<module>/` models (allergy, antibiotic, care_level, clinical_course, code_status, device, diagnosis, disease, document, drug_safety, encounter, family_history, hai, imaging, llm_service, monitoring, newborn, nursing, observation, order, patient, pediatric, physiology, population, procedure, prophylaxis, sdoh, triage) | `tests/unit/test_configuration_spec_guards.py::test_module_reference_yaml_has_a_model`, `::test_not_yet_modeled_stays_empty`, `::test_module_models_forbid_unknown_keys` (shrink-only ratchet), `::test_no_extra_allow_models`, per-module model tests |
| A cached loader's return value is shared and read-only. | `@lru_cache` loaders | `implementation-rules.md` §3 (review) |
| The complication blocks of a disease protocol are checked at load by a model with `extra="forbid"` and strict types at every depth (nested mappings are modelled, not plain dicts); a block key written as `null` fails. The error names the file and the key path. The check only reads the blocks: the protocol exposes them as written, in their key order, with no default added. | `clinosim/modules/clinical_course/complication_entry.py` (`ComplicationEntry`, `validate_complication_entries`), called by `clinosim/modules/disease/protocol.py::load_disease_protocol` | `tests/unit/modules/clinical_course/test_complication_entry_model_4138.py` |

## 3. Shared tables

| Rule | Canonical code | Guard |
|---|---|---|
| Age-banded tables use keys `"lo-hi"` (both ends inclusive) and `"lo+"` (open-ended), and are parsed and looked up only by the shared helper; the first band that covers the age wins, and each caller states what an uncovered age yields. | `clinosim/age_bands.py` (`parse_age_band`, `parse_closed_age_band`, `age_band_covers`, `find_age_band`, `lookup_age_band`) | `tests/unit/test_age_bands_2516.py`, `tests/unit/test_configuration_spec_guards.py::test_no_ad_hoc_age_band_parsing` |
| Follow-up vitals and visit intervals of chronic conditions come from one table, read by the simulator, the population calendar and the outpatient note. | `locale/shared/chronic_followup.yaml` via `clinosim.locale.loader` | `tests/unit/test_followup_from_yaml_2287.py` |
| A condition named in decision logic (severity modifiers, complication risk factors, lab flags: "diabetes", "dyslipidemia", ...) is resolved through the value sets, not by an ICD prefix written at the call site. | `clinosim/codes/valuesets.py` (`has_condition`, `concept_group`), `codes/data/valuesets.yaml` | `tests/unit/test_named_conditions_2285.py`, `tests/unit/test_valuesets_2280.py`, `tests/unit/test_diabetes_group_2281.py` |
| Probability vectors from YAML are normalized with `normalize_probabilities(p, fallback="raise")`. | `clinosim/modules/_shared.py` | [`determinism-and-rng-spec.md`](determinism-and-rng-spec.md) §2 |

## 4. Constants

| Rule | Canonical code | Guard |
|---|---|---|
| Placement of a constant follows three tiers (modular-hooks design §6.1; this is the first two, the third is the next row). Tier 1, Python `_<topic>_thresholds.py`: the coefficients and cut-points of one formula or of the latent-state model, and RNG salts, each a named, documented constant with its source (for example `clinosim/modules/physiology/_state_coupling_thresholds.py::VOLUME_HYPOVOLEMIA_THRESHOLD`, a latent-state cut-point; `clinosim/modules/metabolic/engine.py::_OSA_SALT`, an RNG salt). Tier 2, YAML with a source: the values a clinician, epidemiologist or hospital tunes or that a guideline, label or statistic states: doses, measured-value cut-offs, age tiers, per-severity tables, clock routines, release criteria, rates, order sets (for example `treat_threshold_mmol_l` in `clinosim/modules/drug_safety/reference_data/hyperkalemia_response.yaml`, whose `metadata.source` cites the guidelines). A table keyed by domain identifiers (disease, drug, lab, age band, country) lives in YAML. Code holds no unnamed clinical literals. | policy | [`documentation-and-code-quality-policy.md`](documentation-and-code-quality-policy.md) §5.1; `tests/unit/test_code_data_separation_3137.py` (rename-aware ratchet over `clinosim/`: country / language branches — `is_jp` / `is_us` / `uses_jp_clins_profile` calls and comparisons with `"JP"` / `"US"` / `"ja"` / `"en"` — and non-trivial numeric literals in comparisons outside `_<topic>_thresholds.py` / `_<topic>_defaults.py`; counted with the AST by `tests/unit/code_data_separation.py` against `tests/unit/code_data_separation_baseline.json`, which stores the total per rule and an informational list of content-keyed entries (key = rule + enclosing qualified name without the module path + normalized node text). The test fails only when a rule's total exceeds the stored total. A move is not a raise: a moved or renamed file keeps its keys. A decrease passes without editing the baseline; the stored totals are lowered by one command, `python -m tests.unit.code_data_separation --write`, which refuses to raise a total and is not required inside a feature change. New content keys are reported in the test output so a net-zero swap is visible to the reviewer) |

## 5. Gaps

| Gap | Where |
|---|---|
| The locale and code-table YAMLs are not validated by a Pydantic model, and the §2 guard looks at the locale ones only to list them: `clinosim/locale/**` (some files have hand-written checks in `clinosim/locale/loader.py`; the files no model validates are the shrink-only list `tests/unit/unvalidated_locale_yamls.txt`, Issue #4497) and `clinosim/codes/data/*.yaml`. An unknown key in these files is not rejected at load. | `tests/unit/test_configuration_spec_guards.py` globs `modules/*/reference_data/` and `simulator/reference_data/` only |
| A cached loader's return value is never mutated (§2). | review |
