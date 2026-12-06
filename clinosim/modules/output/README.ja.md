# `clinosim.modules.output` — 出力アダプタ entry + CIF writer

## 概要

生成された CIF を消費し全 downstream フォーマットに emit する出力層。
pluggable adapter registry (AD-58)、CIF writer + reader、bundled
`csv` + `fhir-r4` adapter、discharge summary の fact を抽出する
`hospital_course_extractor` helper (CSV adapter と A/B prompt script が
使用。runtime の narrative pipeline は import しない) を所有する。
FHIR R4 emission 本体は [`fhir_r4/`](fhir_r4/README.ja.md) subpackage に。

## Scope

- **In scope**: `OutputAdapter` Protocol + `OutputContext` +
  `register_output_adapter` + `get_adapter` + `available_formats`、
  2 built-in adapter (`CsvAdapter`, `FhirR4Adapter`、`_ensure_builtins`
  で遅延自己登録);`write_cif` (構造化 CIF 用 JSON writer);
  `CIFReader` (構造化 CIF + 指定 narrative version を merge、
  `resolve_current_narrative_dir` が `narratives/current_version.txt`
  pointer file を解決);`HospitalCourseFact` +
  `extract_hospital_course` + discharge-summary narrative が使う
  `summarize_*` helper;FHIR-R4 subpackage の entry 再 export
  (`register_bundle_builder`, `available_builders`)。
- **Out of scope**: FHIR R4 emit logic 本体
  ([`fhir_r4/`](fhir_r4/README.ja.md) subpackage — resource builder、
  bundle assembly、post-processing);CIF フォーマット本体
  ([`clinosim.types`](../../types/));narrative content 生成
  ([`document.narrative`](../document/narrative/README.ja.md))。

### 縦断サービスラインの emission surface (v0.5 → v0.6.0)

2 種のサービスラインが追加 resource shape を発生させるが、既存 adapter
経由で FHIR に到達する (新規 resource-type builder は不要)。FHIR R4
subpackage は `_BUNDLE_BUILDERS` registry 経由で CIF から拾う:

- **産科 — 母親側分娩 Encounter** (admit / discharge dx `O80`、secondary dx
  `Z37.0`、分娩 Procedure US CPT `59400`、JP は保険外のため K コードなし) と **新生児
  Encounter** (`admit_source = "born"` —
  `AdmitSource.BORN` enum 値、詳細
  [`clinosim/codes/hl7_encounter.py`](../../codes/hl7_encounter.py)、
  `admit_source_encounter_id` が母親の分娩 encounter を指し新生児側の
  FHIR `Encounter.partOf` に emit)。新生児側 discharge dx `Z38.0`、
  産褥 (postpartum) 外来 encounter は `chronic_followup.yaml` 経由で
  `Z39`。新生児周産期 conditions P59.9 / P07.3 / P22.0 / L22 / L20.9
  は通常 Condition resource として FHIR 到達。中絶 outcome (O03.9 /
  O04.5) は外来日帰り手術 Encounter として emit。
- **オンコロジー — 化学療法 visit Encounter** に per-cycle
  `MedicationRequest` + `MedicationAdministration` (同一 `order_id`、
  詳細 [`order`](../order/README.ja.md))、放射線治療 `Procedure`、
  腫瘍マーカー `Observation` labs (CEA / CA19-9 / AFP / PIVKA-II /
  CA15-3 / PSA)。

いずれも built-in FHIR R4 adapter 経由で emit され、`country=JP`
コホートについては
[`fhir_r4/labs/README.ja.md`](fhir_r4/labs/README.ja.md) 記載の
JP-CLINS eCS profile URL attachment の対象となる。

## Public API

```python
# Adapter registry (AD-58)
from clinosim.modules.output import (
    register_output_adapter,     # (adapter) — plug-in 登録
    register_bundle_builder,     # (fn) — FHIR R4 bundle builder 登録
    available_builders,          # () -> 登録済み builder list
)
from clinosim.modules.output.adapter import (
    OutputContext,               # dataclass (country, narrative_version, options)
    OutputAdapter,               # runtime_checkable Protocol (format_id, description, subdir, convert)
    get_adapter,                 # (format_id) -> OutputAdapter (未知 format は available list 付き KeyError)
    available_formats,           # () -> [(format_id, description), ...]
)

# Built-in adapter (必要時 _ensure_builtins で登録)
from clinosim.modules.output.adapters_builtin import CsvAdapter, FhirR4Adapter

# CIF writer + reader
from clinosim.modules.output.cif_writer import write_cif                # (dataset, output_dir) -> None
from clinosim.modules.output.cif_reader import CIFReader, resolve_current_narrative_dir
from clinosim.modules.output.cohort_summary import (   # summary/cohort-summary.json (CIF から計算)
    build_cohort_summary,        # (records, *, country, period_start, period_end, snapshot_date) -> dict
    write_cohort_summary,        # (cif_dir) -> path; cif/metadata.json の "cohort_summary" も設定
)

# Narrative 向け extractor
from clinosim.modules.output.hospital_course_extractor import (
    HospitalCourseFact,
    extract_hospital_course,
    summarize_discharge_medications,
    summarize_procedures,
    summarize_admission_vitals,
    summarize_terminal_vitals,
)
```

登録済み format id: `"csv"`, `"fhir-r4"` (built-in)。third-party
adapter は本 facade を編集せず新 `format_id` を import 時に登録できる。

## 決定論

該当なし — 出力層は既に生成された CIF に対する純粋 serialiser。
`rng` 引数無し、`ENRICHER_SEED_OFFSETS` にも未登録。
`OutputContext.options` dict は format 固有設定用の forward-compat
だが現状未使用。

## 依存

- `clinosim.modules.output.fhir_r4` (subpackage) — FHIR R4 emit
  面、本 package `__init__` で再 export。
- `clinosim.types.output` — `CIFDataset` (`write_cif` が書き出す)。
- `clinosim.modules.population.pediatric_anthropometry` +
  `clinosim.log` — `cif_writer.py` が使用 (baby-snapshot
  身体計測、進捗ログ)。
- `clinosim.codes`、`clinosim.modules.clinical_course.complications` —
  `csv_adapter.py` と `hospital_course_extractor.py` が使用。
- `adapter.py` / `adapters_builtin.py` / `cif_reader.py` は
  標準ライブラリのみ (`CIFReader` は生 JSON dict を扱う)。
- `clinosim.modules.allergy` — `country_allergen_code`、`load_allergen_config`, `load_allergens`（関数内の遅延 import）。
- `clinosim.modules.clinical_course` — 追加で `complication_names`、`normalize_complication`（関数内の遅延 import）。
- `clinosim.modules.code_status` — `load_reference`。
- `clinosim.modules.diagnosis` — `is_never_principal_dx`, `is_visit_reason_zcode`、`encounter_primary_dx_code`（関数内の遅延 import）。
- `clinosim.modules.disease` — `working_diagnosis_code`。
- `clinosim.modules.document` — `ALLERGY_ID_PREFIX`, `CLINICAL_IMPRESSION_ID_PREFIX`, `COMPOSITION_ID_PREFIX`, `DOC_REFERENCE_ID_PREFIX`, `document_loinc`, `format_referral_destination_text`, `pick_external_hospital`, `resolve_section_loinc`, `resolve_section_title`、`load_document_type_specs`, `load_section_catalog`, `specs_for_country`（関数内の遅延 import）。
- `clinosim.modules.encounter` — `discharge_outcome`, `load_encounter_condition`, `visit_body_site`（関数内の遅延 import）。
- `clinosim.modules.identity` — `age_gate_config`, `age_on`。
- `clinosim.modules.imaging` — `ENDPOINT_ID_PREFIX`, `IMAGING_STUDY_ID_PREFIX`, `ImagingImpressionKeywords`, `RADIOLOGY_REPORT_ID_PREFIX`, `imaging_exam_display`, `load_body_sites`, `load_modalities`, `series_view_display`、`bedside_examination_names`, `imaging_laterality`, `imaging_procedure_loinc`, `imaging_template_read_is_abnormal`, `infer_imaging_metadata`, `resolve_imaging_procedure_code_key`（関数内の遅延 import）。
- `clinosim.modules.immunization` — `IMMUNIZATION_VISIT_DX`, `vaccination_visit_reason_codes`, `vaccine_administration`, `vaccine_program`、`ed_vaccine_cvx`, `load_schedule`（関数内の遅延 import）。
- `clinosim.modules.newborn` — `METABOLIC_SCREEN_OBS_ID_PREFIX`（関数内の遅延 import）。
- `clinosim.modules.observation` — `PediatricVitalRange`, `age_in_completed_months`, `age_independent_vital_range_text`, `canonical_lab_name`, `culture_order_match_window_hours`, `culture_order_names`, `gcs_components`, `get_lab_unit`, `medications_in_effect`, `pediatric_vital_range`, `pediatric_vital_range_text`, `reported_lab_value`, `specimen_transport_minutes`、`antibiotic_loinc_lookup`, `barthel_items`, `culture_test_loincs`, `organism_snomed_codes`, `pediatric_lab_range`, `pediatric_lab_range_text`, `therapeutic_range`（関数内の遅延 import）。
- `clinosim.modules.order` — `is_continuous_infusion`, `is_stop_marker`, `is_stop_order_id`, `load_panel_definitions`、`absolute_dose`, `is_per_body_unit`, `parse_dose_string`, `prescription_closures`（関数内の遅延 import）。
- `clinosim.modules.pediatric` — `is_acute_illness_condition`。
- `clinosim.modules.population` — 追加で `E11_UNCOMPLICATED_CODE`, `age_at_measurement`, `encounter_anthropometrics`, `is_complicated_diabetes_code`, `parse_encounter_datetime`, `pediatric_snapshot_profile`, `principal_code_for_problem_list`, `redundant_uncomplicated_diabetes_indices`、`DEVELOPMENTAL_STAGES`, `child_encounter_body`（関数内の遅延 import）。
- `clinosim.modules.sdoh` — `load_social_history`。
- `clinosim.modules.staff` — `roster_departments`。
- `clinosim.modules.triage` — `admitted_ed_stay`。
- `clinosim.modules.imaging` — 追加で `imaging_impression_keywords`。
- `clinosim.modules.order.dose_text` — `parse_strength`、`parse_route`、`StrengthVariant`、`RouteVariant` (`fhir_r4/lib/dosage.py`、MAR 用量テキストの量と投与経路、Issue #4509)。
- `clinosim.modules.patient` — `medications_of_record`(`medication_timeline`:記録の encounter 開始時の常用薬、Issue #4577)。

## 定数と設定

- **Adapter registry** (`adapter.py` の `_ADAPTERS`) — `format_id`
  キーの dict。`_ensure_builtins` が初回 `get_adapter` /
  `available_formats` 呼び出し時に
  `clinosim.modules.output.adapters_builtin` を import し 2
  built-in adapter を自己登録させる。
- **Adapter shape**: `format_id` (registry key + CLI 値)、
  `description` (CLI help + `available_formats()` に表示)、
  `subdir` (出力サブディレクトリ名)、
  `convert(cif_dir, out_dir, ctx: OutputContext) -> None` method。
- **`OutputContext`**: `country` (`"US"` / `"JP"`、default `"US"`)、
  `narrative_version` (`"current"` は
  `cif/narratives/current_version.txt` を解決、fallback `"template"`。
  CLI では `export-fhir --narrative-version` から流れる)、`options`
  (format 別自由 dict)。
- **FHIR builder registry**
  (`register_bundle_builder` / `available_builders`) — 新 FHIR
  resource 追加のための AD-56 plug-in 面。builder は
  `(ctx: BundleContext) -> list[resource]` の callable。registry
  実体は [`fhir_r4/`](fhir_r4/README.ja.md) 内。
- **Import path**: `clinosim.modules.output.fhir_r4` (旧 `fhir_r4_adapter.py`
  shim は Issue #2517 で削除)。

## ディレクトリ構造

```
clinosim/modules/output/
  __init__.py                        register_output_adapter + register_bundle_builder + available_builders
  adapter.py                         OutputAdapter Protocol + OutputContext + registry
  adapters_builtin.py                CsvAdapter + FhirR4Adapter (遅延登録)
  cif_writer.py                      write_cif (構造化 CIF 用 JSON writer)
  cif_reader.py                      CIFReader (構造化 + narrative merge) + resolve_current_narrative_dir
  cohort_summary.py                  CIF のコホート統計 -> summary/cohort-summary.json (スキーマ: docs/reference/output-formats.ja.md)
  csv_adapter.py                     per-domain CSV emission (`convert_cif_to_csv`)
  hospital_course_extractor.py       HospitalCourseFact + extract_hospital_course + summarize_* (narrative helper)
  fhir_r4/                           FHIR R4 emission subpackage (fhir_r4/README.md 参照)
  SPEC.md                            拡張設計参考 (runtime data ではない)
```

本レベルには **`audit.py` / `enricher.py` / `reference_data/` 無し** —
family 別 FHIR data は `fhir_r4/` subpackage に。

## Enricher 配線

該当なし — adapter は CLI export 時 (`clinosim simulate --format
fhir-r4 ...` または単独 `clinosim export-fhir`) に呼び出され、
`register_builtin_enrichers` 経由でない。`ENRICHER_SEED_OFFSETS`
にも seed 未登録。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| CLI `simulate --format` / `export-fhir` | [`clinosim/simulator/cli_common.py`](../../simulator/cli_common.py) (`_validate_formats` / `_run_exports`)、[`clinosim/simulator/cli_export_fhir.py`](../../simulator/cli_export_fhir.py) | `get_adapter(format_id).convert(cif_dir, out_dir, ctx)` を呼び出す。 |
| FHIR R4 builder / CSV adapter | [`fhir_r4/builder.py`](fhir_r4/builder.py)、[`csv_adapter.py`](csv_adapter.py) | `CIFReader` で構造化 + narrative-version-merged CIF を load。 |
| Memoize / document audit | [`clinosim/simulator/memoize.py`](../../simulator/memoize.py)、[`clinosim/modules/document/audit.py`](../document/audit.py) | `CIFReader` (memoize)、`resolve_current_narrative_dir` + `write_cif` (audit)。 |
| Discharge-summary helper | `scripts/prepare_ab_test_prompts.py`、`scripts/validate_5types_bedrock.py`、`tests/unit/modules/llm_service/test_clinical_documents.py` | `extract_hospital_course` + `summarize_*` を使用。runtime の narrative pipeline はこの module を import しない。 |
| Third-party plug-in | (user code) | `register_output_adapter(adapter)` で custom adapter、`register_bundle_builder(fn)` で custom FHIR bundle builder を登録。 |

## テスト

```bash
pytest tests/unit -k "output or cif_reader or hospital_course" -q
pytest tests/integration -k "output or export" -q
```

コホートサマリー: `tests/unit/output/test_cohort_summary.py` (件数、年齢帯、在院日数、ソート、決定性、表示言語) と `tests/integration/test_cohort_summary_files.py` (US/JP: ファイル出力、metadata のポインタ、`total_patients` と `total_records`)。

Coverage は広範 — `tests/unit -k output` で adapter 別 test、
CIF-reader test、hospital-course extractor test を検索。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
