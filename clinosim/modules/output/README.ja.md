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

### 産科・オンコロジーの記録

産科 (分娩、新生児、中絶) とオンコロジー (化学療法 visit、放射線治療、腫瘍マーカー) の記録に専用の builder は不要です。FHIR R4 subpackage が同じ `_BUNDLE_BUILDERS` registry 経由で CIF から拾い、`country=JP` コホートでは他の記録と同様に JP-CLINS eCS profile URL が付きます ([`fhir_r4/labs/README.ja.md`](fhir_r4/labs/README.ja.md) 参照)。生成される内容は [`docs/reference/oncology-obstetric-service-lines.ja.md`](../../../docs/reference/oncology-obstetric-service-lines.ja.md)、resource の形は [`docs/reference/output-formats.ja.md`](../../../docs/reference/output-formats.ja.md) (「縦断サービスライン emit」) を参照してください。新生児 Encounter は `admit_source = "born"` と `admit_source_encounter_id` (FHIR `Encounter.partOf`) で母親の分娩 Encounter に結び付きます。

## Public API

```python
# Adapter registry (AD-58)
from clinosim.modules.output import (
    register_output_adapter,     # (adapter) — plug-in 登録
    register_bundle_builder,     # (fn) — FHIR R4 bundle builder 登録
    available_builders,          # () -> 登録済み builder list
)
from clinosim.modules.output.adapter import (
    OutputContext,               # dataclass (country, narrative_version, options, patients, on_resource, part)
    OutputAdapter,               # runtime_checkable Protocol (format_id, description, subdir, convert)
    get_adapter,                 # (format_id) -> OutputAdapter (未知 format は available list 付き KeyError)
    available_formats,           # () -> [(format_id, description), ...]
)

# Built-in adapter (必要時 _ensure_builtins で登録)
from clinosim.modules.output.adapters_builtin import CsvAdapter, FhirR4Adapter

# CIF writer + reader
from clinosim.modules.output.cif_writer import write_cif                # (dataset, output_dir, patients=None) -> None
from clinosim.modules.output.cif_reader import CIFReader, resolve_current_narrative_dir
from clinosim.modules.output.cohort_summary import (   # summary/cohort-summary.json (CIF から計算)
    build_cohort_summary,        # (records, *, country, period_start, period_end, snapshot_date) -> dict
    write_cohort_summary,        # (cif_dir, contributions=None) -> path; cif/metadata.json の "cohort_summary" も設定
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

CSV の全ての表の全ての行に `record_id` 列がある (`patient_id` の直後、表に `patient_id` がなければ先頭)。その行の元になった CIF レコードのキーで、再開の差分が行を置き換えるレコードを指定するのに使う。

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
  身体計測、進捗ログ)。`clinosim.modules.patient.medication_timeline`
  (`medications_of_record`: 記録の encounter 開始時の常用薬) も
  `cif_writer.py` が使用。
- `clinosim.codes`、`clinosim.modules.clinical_course.complications` —
  `csv_adapter.py` と `hospital_course_extractor.py` が使用。
- `adapter.py` / `adapters_builtin.py` / `cif_reader.py` は
  標準ライブラリのみ (`CIFReader` は生 JSON dict を扱う)。
- `fhir_r4/` subpackage は、シリアライズする事実を所有するドメイン module
  から読み込みます: `allergy`、`clinical_course`、`code_status`、
  `diagnosis`、`disease`、`document`、`encounter`、`family_history`、`identity`、
  `imaging`、`immunization`、`newborn`、`observation`、`order`、`patient`、
  `pediatric`、`population`、`sdoh`、`staff`、`triage` (import の多くは関数内の
  遅延 import)、および `clinosim.codes` と `clinosim.locale`。
  シンボル名の一覧は保守していません。正確なシンボルは
  `grep -rn "clinosim.modules" clinosim/modules/output/` で確認してください。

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
  `patients` は指定した患者だけを書き出します (CIF writer、CSV / FHIR の変換、narrative pass も同じ引数を持ち、その患者には全体の書き出しと同じ出力を与えます)。`on_resource` は書き出した各リソースについて `(type, id, 患者 id, レコードのキー)` で呼ばれ (患者に属さないリソースは `""`)、同じリソースを作る後のレコードごとにもう一度呼ばれます。`part` (`PartialExport`) は一部のレコードだけを書き出します (再開が使います)。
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
  SPEC.md                            3 段階出力の仕様 (実装どおり)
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
| Discharge-summary helper | `tests/unit/modules/llm_service/test_clinical_documents.py` | `extract_hospital_course` + `summarize_*` を使用。runtime の narrative pipeline はこの module を import しない。 |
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
