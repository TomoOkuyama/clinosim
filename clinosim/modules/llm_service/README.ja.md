# `clinosim.modules.llm_service` — 単一 LLM ゲートウェイ (AD-11)

## 概要

他モジュールが LLM 呼び出しに使う唯一のゲートウェイ (AD-11 —
「LLM 呼び出しは `llm_service` 経由のみ」、AD-24)。provider SDK
(Ollama / Bedrock / vLLM / mock) は他モジュールから
**直接呼ばれない**。task-type enum、prompt 構築、response 検証、
prompt cache、provider 選択を所有する。

## Scope

- **In scope**: `LLMService` (top-level orchestrator、sync +
  concurrency-safe な call 面)、`LLMTaskType` / `LLMTaskCategory`
  (StrEnum task 一覧)、`TASK_CATEGORY` (task → category map)、
  `DOCUMENT_LOINC` / `document_task_loinc(task_type)` (document 生成 task ごとの
  LOINC コード)、
  `LLMResponse` + `LLMCompletionError`、document-task validation
  (`_validate_document_task_sync`)、
  `PromptRegistry` + `PromptSpec` (task 別 prompt manifest)、
  `PromptCache` (再現性 + Stage 2 再実行の economy のための
  SHA-256 keyed disk cache)、`build_from_config` +
  `build_from_config_file` factory、`providers/` 配下の 4 bundled
  provider (`bedrock`, `ollama`, `vllm`, `mock`) とその alias
  (`local` → `ollama`, `openai_compatible` → `vllm`)。
- **Out of scope**: narrative content 組立 / template rendering
  ([`clinosim.modules.document.narrative`](../document/narrative/README.ja.md)
  が 2-pass narrative を所有し `LLMService` を import する)、
  cost tracking / 予算管理 (`LLMService.cost_report()` は call /
  token / cache-hit の件数を返すだけ)、FHIR emission
  ([`clinosim.modules.output`](../output/README.ja.md))。

## Public API

全 downstream module は package root から import する。下記 16
symbol (`__all__`) が公開 surface の全て:

```python
from clinosim.modules.llm_service import (
    # Core
    LLMService,                  # top-level gateway (sync + concurrency-safe)
    LLMTaskType,                 # StrEnum task 一覧 (judgment + narrative task ごと)
    LLMTaskCategory,             # StrEnum {"judgment", "narrative"}
    LLMResponse,                 # 正規化 response dataclass
    LLMCompletionError,          # RuntimeError subclass

    # Task metadata
    TASK_CATEGORY,               # {LLMTaskType: LLMTaskCategory}
    DOCUMENT_LOINC,              # {LLMTaskType: LOINC code} (遅延、= document_loinc_table())
    document_task_loinc,                   # (task_type) -> LOINC | None

    # 入力 DTO

    # Factory + registry
    build_from_config,           # (config_dict) -> LLMService
    build_from_config_file,      # (path) -> LLMService
    PromptRegistry,
    PromptSpec,
    PromptCache,

    # Provider 面 (providers/README.md 参照)
    LLMProvider,                 # Protocol
    ProviderResponse,            # dataclass
    MockProvider,                # test 用決定論的 fixture
)
```

## 決定論

- 呼び出し経路は `LLMService.complete_prompt(...)` の一つ。文書は narrative
  パイプライン (`clinosim narrate`) が生成する。旧 `LLMService.generate(...)`
  のテンプレート経路と `PatientSummary`・`ClinicalEventData` は削除した
  (Issue #2556、#2541 で非推奨化)。
- `LLMService.complete_prompt(...)` 経路は
  `PromptCache` 有効かつ underlying provider が `MockProvider` または
  `temperature=0` の実 provider のときに決定論的。cache key は
  `sha256(system_prompt + user_prompt + model)` (`PromptCache._hash`。
  task type と temperature は key に含まれない) で content-addressed。
- 並行安全: `PromptCache` は counter を `threading.Lock` で保護し、
  entry を atomic に書き込む (temp file + `os.replace`)。`LLMService`
  自体は呼び出しごとの lock を持たない。
  `tests/unit/modules/llm_service/test_narrate_concurrency_byte_identity.py` が
  `concurrency=1` と `concurrency=8` の narrate の byte-identity 契約を
  pin する。
- Stage 2 再実行 economy: narrate 失敗後の同一 prompt は LLM を
  再呼び出しせず `PromptCache` が既 JSON entry を返す。on-disk 配置は
  [`cache.py`](cache.py) 参照 (`<cache_dir>/<sha256_prefix>/<sha256>.json`)。

## 依存

- `clinosim.modules.llm_service.providers` — `LLMProvider` Protocol
  と 4 bundled provider (bedrock / ollama / vllm /
  mock)。
- Provider SDK (`llm_service` 自体ではなく各 provider file で遅延
  load): `boto3` (bedrock)、`httpx` (ollama + vllm)。
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`
  (`reference_data/task_categories.yaml` と `task_loincs.yaml` は
  `engine.py` の Pydantic model `_TaskCategoriesFile` /
  `_TaskLoincsFile` で検証)。
- `clinosim.codes` — `lookup` (task の LOINC code が登録済みか検証)。
- `clinosim.types.document` — `DocumentType` (task と文書種別の同期
  検査)。
- `clinosim.modules.document` — `load_document_type_specs` (文書コード。`document` パッケージが本モジュールを import するため `document_loinc_table()` の関数内で import)。
- `hashlib.sha256` — cache key 導出。
- `yaml` — `factory.py` の config file loader と `prompt_registry.py`
  の prompt manifest、`pydantic` — reference YAML model。
- import 時には他の `clinosim.modules.*` を import しない (本モジュールは
  全 module が依存できる leaf)。`document_loinc_table()` は、`document`
  package が本モジュールを import するため、初回使用時に関数内で
  `clinosim.modules.document` (`load_document_type_specs`) を import する。

## 定数と設定

- **`LLMTaskType`** (StrEnum) — 完全な task 列挙
  (24 値: judgment task 4 個 — `diagnostic_reasoning`,
  `treatment_decision`, `clinical_judgment`, `consistency_review` —
  と narrative task 20 個。例: `chief_complaint`, `admission_hp`,
  `progress_note`, `discharge_summary`, `death_summary`,
  `operative_note`, `procedure_note`、看護 / ED / 計画書系 document
  type、`referral_note`, `health_checkup_report`,
  `death_certificate`, `death_discharge_summary`)。
  `clinosim.types.document.DocumentType` の全値がここに存在する必要が
  ある (`_validate_document_task_sync` が import 時に検査)。
- **`TASK_CATEGORY`** — `{LLMTaskType: LLMTaskCategory}` mapping。
  caller が task list を hard-code せず category (judgment vs
  narrative) で gate でき、judgment / narrative provider の選択にも
  使われる。データは
  [`reference_data/task_categories.yaml`](reference_data/task_categories.yaml)。
- **`DOCUMENT_LOINC`** — document 生成 task ごとの LOINC code。
  `document_task_loinc(task_type)` で参照する。`DOCUMENT_LOINC` は (module
  `__getattr__` により) キャッシュ済みの `document_loinc_table()` に解決され、
  初回使用時に構築されるため、YAML の不整合は import 時ではなくその時に失敗する。文書種別のコードは唯一の定義である
  `document_type_specs.yaml` から取り (Issue #2344)、
  [`reference_data/task_loincs.yaml`](reference_data/task_loincs.yaml)
  には文書パイプライン外の task (`death_summary`) だけを置く。
- **Prompt manifest**: [`prompts/{en,ja}/`](prompts/) — 言語別
  prompt file を `PromptRegistry` が load。新言語追加は folder +
  `PromptSpec` entry を足すだけで engine code 変更不要。
- **Config schema** (`build_from_config` が消費。例は
  [`clinosim/config/llm_service*.yaml`](../../config/)): top-level の
  `judgment` / `narrative` section。各 section は `provider`
  (`providers/` の registry key: `local` / `ollama` / `bedrock` /
  `vllm` / `openai_compatible` / `mock`、または `register_provider`
  で追加したもの)、`mode` (`"llm" | "template" | "none"`。`template` /
  `none` では provider を build しない)、`model_map` (`small` /
  `medium` / `large` → 実 model ID)、provider key と同名の provider 別
  sub-block、(narrative section の) `retry_attempts` /
  `retry_backoff_seconds` を持つ。加えて `cache` (`enabled`,
  `directory` / `cache_dir`, `max_entries`) と
  `prompts.registry_path`。

## ディレクトリ構造

```
clinosim/modules/llm_service/
  __init__.py                    公開 API surface (16 symbol)
  engine.py                      LLMService + task enum + task metadata loader (task_categories / task_loincs YAML model)
  factory.py                     build_from_config + build_from_config_file
  prompt_registry.py             PromptRegistry + PromptSpec
  cache.py                       PromptCache (SHA-256 keyed disk cache)
  prompts/
    en/                          英語 prompt manifest
    ja/                          日本語 prompt manifest
  reference_data/
    task_categories.yaml         LLMTaskType -> judgment / narrative (TASK_CATEGORY)
    task_loincs.yaml             LLMTaskType -> LOINC (DOCUMENT_LOINC)
  providers/                     LLMProvider Protocol + 4 concrete provider (bedrock/ollama/vllm/mock)。anthropic_direct は bundle 外 (register_provider で追加)
  SPEC.md / SPEC.ja.md           仕様書 (呼び出しの流れ、タスク、プロンプト、キャッシュ、設定、プロバイダ)
```

**`audit.py` / `enricher.py` は存在しない**。

## Enricher 配線

該当なし — 本モジュールは narrative と CLI 経路から呼ばれる leaf
library。`register_builtin_enrichers` に登録なく、`ENRICHER_SEED_OFFSETS`
にも seed 未登録。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Narrative pass | [`clinosim/modules/document/narrative/llm_generator.py`](../document/narrative/llm_generator.py), [`replacement_strategy.py`](../document/narrative/replacement_strategy.py), [`passes.py`](../document/narrative/passes.py) | Stage 2 narrative 生成が document 種別ごとに `LLMService.complete_prompt(...)` を呼び出す。 |
| CLI `narrate` subcommand | [`clinosim/simulator/cli_narrate.py`](../../simulator/cli_narrate.py) | boot 時に `--llm-config` (無ければ `--provider` に応じ同梱 `config/llm_service*.yaml` または in-code `MockProvider`) から `LLMService` を build (`PromptCache` は `build_from_config` が配線)、`LLMNarrativePass` を実行。 |

## テスト

```bash
pytest tests/unit -k "llm" -q
```

個別ファイル:

- [`tests/unit/modules/llm_service/test_llm_service_complete_prompt.py`](../../../tests/unit/modules/llm_service/test_llm_service_complete_prompt.py)
  — `LLMService.complete_prompt` (retry、PromptCache、template fallback なし)。
- [`tests/unit/modules/llm_service/test_llm_task_enum_sync.py`](../../../tests/unit/modules/llm_service/test_llm_task_enum_sync.py)
  — `LLMTaskType` ↔ `TASK_CATEGORY` ↔ `DOCUMENT_LOINC` の coverage
  invariant。
- [`tests/unit/modules/llm_service/test_llm_narrative_pass.py`](../../../tests/unit/modules/llm_service/test_llm_narrative_pass.py)
  — narrative-pass の `LLMService` 経由 integration。
- [`tests/unit/modules/llm_service/test_narrate_concurrency_byte_identity.py`](../../../tests/unit/modules/llm_service/test_narrate_concurrency_byte_identity.py)
  — 並行安全 (`concurrency=1` vs `concurrency=8` narrate が同一出力)。
- [`tests/unit/modules/llm_service/test_clinical_documents.py`](../../../tests/unit/modules/llm_service/test_clinical_documents.py)
  — cross-module document emission guard。
- [`tests/fixtures/patient_profiles/`](../../../tests/fixtures/patient_profiles/)
  配下の fixture pack — `*.llm-expectations.yaml` +
  `<profile>/llm-mock/<document_id>.json` per-profile・per-document の
  golden narrative (mock provider 用)。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.ja.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
