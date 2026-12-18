# llm_service — LLM 連携サービス

## 目的
clinosim が大規模言語モデル (LLM) を呼ぶ唯一の入り口。プロバイダ (Ollama、Amazon Bedrock、vLLM または OpenAI 互換サーバ、モック) はここからだけ呼び、ほかのモジュールがプロバイダの SDK を import することはない。このモジュールが持つのは、タスクの一覧、プロンプトファイルとそのレンダラ、ディスク上の応答キャッシュ、リトライのループ、トークンのカウンタ、プロバイダのレジストリである。`clinosim narrate` が臨床文書を LLM で書くときにだけ関係し、構造化レコードの生成には LLM を使わない。

文書に何を書くかは決めず、テンプレートへのフォールバックも持たない。ナラティブのパス ([`document/narrative`](../document/narrative/README.ja.md)) がコンテキストを作ってプロンプトを描画し、`LLMService` が例外を投げたときは自前のテンプレートに戻る。

## 入力
- YAML の設定ファイル (`clinosim/config/llm_service.yaml`、`llm_service.bedrock.yaml`、`llm_service.sakura.yaml`、または `clinosim narrate --llm-config` で渡す任意のファイル)。`build_from_config_file` が読む。
- 1 回の呼び出しには `LLMService.complete_prompt(system, user, *, language, task_type, max_tokens=None, temperature=None)`: 描画済みのシステムプロンプトとユーザープロンプト。

## 出力
- `LLMResponse`: `text`、`source` (`"llm"` または `"cache"`。`"none"` はデータクラスの既定値で、呼び出しからは返らない)、`model`、`provider`、`input_tokens`、`output_tokens`、`cache_hit`、`finish_reason` (プロバイダの停止理由。出力が途中で切れたときは `"length"`)。
- `LLMService.cost_report()`: `total_calls`、`total_input_tokens`、`total_output_tokens`、`fallback_count`、`cache_hit_count`、`cache_stats` (`PromptCache` のカウンタ、なければ `None`)。`fallback_count` は 0 のままである。このサービスはフォールバックしない。フォールバックの回数はナラティブ生成器が自前で数える。

## 依存
- import 時に他の `clinosim.modules.*` は import しない。例外は、タスクの網羅性の検査に使う `clinosim.types.document.DocumentType`。`document_loinc_table()` は、`clinosim.modules.document` がこのモジュールを import しているため、関数の中で `clinosim.modules.document` を import する。ほかに `clinosim.datafiles` (検証付き YAML の読み込み)、`clinosim.codes` (LOINC の照会)、`httpx` (Ollama、vLLM)、`boto3` (Bedrock) を使う。後ろ 2 つは、そのプロバイダを使うときにだけ遅延 import する。

## 内部設計

```
modules/llm_service/
├── SPEC.md / SPEC.ja.md
├── __init__.py                       ← 公開面 (__all__ は 17 個)
├── engine.py                         ← LLMService、LLMResponse、LLMCompletionError、タスクの enum とメタデータ
├── factory.py                        ← build_from_config、build_from_config_file
├── prompt_registry.py                ← PromptRegistry、PromptSpec
├── cache.py                          ← PromptCache
├── prompts/{en,ja}/                  ← narrative_seed.yaml、narrative_seed_bundle.yaml
├── reference_data/
│   ├── task_categories.yaml          ← タスク種別から judgment / narrative へ
│   └── task_loincs.yaml              ← 文書パイプライン外のタスクの LOINC
└── providers/                        ← base (プロトコル、ProviderResponse)、ollama、bedrock、vllm、mock
```

---

## 確定仕様

### 1. 呼び出しの流れ (`complete_prompt`)

1. プロバイダは `task_type` のカテゴリ (`TASK_CATEGORY`) で選ぶ。判断 (judgment) のタスクは `judgment` セクションのプロバイダ、ナラティブ (narrative) のタスクは `narrative` セクションのプロバイダを使う。そのプロバイダが `None` なら `LLMCompletionError` を投げる。
2. モデルは、同じセクションの `model_map["medium"]`、なければ `model_map["small"]`、それもなければ空文字列 (このときプロバイダは自身の既定モデルを使う)。`small` と `large` の階層名を選ぶ呼び出しはない。
3. 呼び出し側が渡さなければ `max_tokens` は 1500、`temperature` は 0.4。ナラティブのパスはプロンプトファイルの値を渡す。`language` はシグネチャ上は受け取るが使わない。
4. `PromptCache` が付いていて `(system, user, model)` のエントリがあれば、それを `source="cache"` で返し、`cache_hit_count` を増やす。プロバイダは呼ばない。
5. なければ、プロバイダを最大 `retry_attempts` 回 (既定 3) 呼ぶ。最後でない試行が失敗したら `retry_backoff_seconds * (attempt + 1)` 秒 (既定 1.0) 待つ。待ち時間は線形に増える。どんな例外もリトライ対象で、タイムアウト、レート制限、パース失敗の区別はない。成功したらトークンのカウンタを増やし、応答をキャッシュに保存して、`source="llm"` の `LLMResponse` を返す。
6. すべて失敗したら、最後のエラー文を付けて `LLMCompletionError` を投げる。このサービスにテンプレートへのフォールバックはない。

`mode` 属性 (`llm`、`template`、`none`) は保持され、ナラティブのマニフェストに書かれるが、`complete_prompt` は読まない。template / none の振る舞いは呼び出し側が決める。`clinosim narrate --provider template` (既定) は `LLMService` をそもそも作らない。設定のセクションで `mode` が `template` か `none` なら、`build_from_config` はそのセクションのプロバイダを作らない。

### 2. タスクの一覧

`LLMTaskType` は 24 個ある。判断のタスク 4 つ (`diagnostic_reasoning`、`treatment_decision`、`clinical_judgment`、`consistency_review`) とナラティブのタスク 20 個 (`chief_complaint`、`admission_hp`、`progress_note`、`discharge_summary`、`death_summary`、`operative_note`、`procedure_note`、`admission_nursing_assessment`、`nursing_shift_note`、`nursing_discharge_summary`、`outpatient_soap`、`ed_note`、`ed_triage_note`、`admission_care_plan`、`nutrition_care_plan`、`rehabilitation_plan`、`referral_note`、`health_checkup_report`、`death_certificate`、`death_discharge_summary`)。判断のタスクで LLM を呼ぶコードはない。呼び出し箇所はナラティブの方式だけで、判断のタスクにはプロンプトファイルもない。

`TASK_CATEGORY` は `reference_data/task_categories.yaml` から読む。タスクに行がない、またはファイルが未知のタスクを挙げていると、import が `ImportError` で失敗する。`_validate_document_task_sync()` も、`clinosim.types.document.DocumentType` の値にナラティブのタスクがなければ import を失敗させる。逆は許される (`death_summary`、`operative_note`、`procedure_note`、`chief_complaint` は文書種別ではないタスク)。

`DOCUMENT_LOINC` (`document_loinc_table()`。初回の利用時に作る) は、文書を作る各タスクを LOINC コードに対応させる。文書種別のコードは文書モジュールの `document_type_specs.yaml` から取り、`reference_data/task_loincs.yaml` が加えるのは文書パイプライン外のタスクだけ (現在は `death_summary`、`47046-8`)。両方に同じタスクがあると `ImportError`。`task_loincs.yaml` の各コードは `clinosim/codes` に登録されていなければならない。`document_task_loinc(task_type)` はコードか `None` を返す。

### 3. プロンプトファイル (`PromptRegistry`、`PromptSpec`)

プロンプトは `prompts/<language>/<task>.yaml` で、キーは `task_type`、`version` (既定 1)、`system`、`user_template`、`max_tokens` (既定 1500)、`temperature` (既定 0.4)、`description`。`PromptRegistry.get(task, language)` は遅延して読み込み、結果を保持する。その言語のフォルダにファイルがなければ `en` に戻り、どちらにもなければ `FileNotFoundError` を投げる。パッケージ同梱以外のフォルダは、設定の `prompts.registry_path` で指定できる。

`PromptSpec.render(variables)` は `string.Template` (`${name}`) で `(system, user)` を返す。ユーザーテンプレートは `substitute` (変数が欠けると `KeyError`)、システムのテキストは `safe_substitute`。値は文字列に変換する。リストは `- 項目` の行 (空なら `(none)`)、dict は `key: value` の行、`None` は空文字列。

同梱のプロンプトは、生成する文書と同じ言語で書いてある (英語の文書には英語のプロンプト、日本語の文書には日本語のプロンプト)。`narrative_seed` は文書の 1 セクション用 (version 3、1500 トークン、temperature 0.1。セクション単位のフォールバックに使う)。`narrative_seed_bundle` は 1 つの文書の全セクションを JSON オブジェクトで返させるもの (8000 トークン、temperature 0.1。version は `en` が 24、`ja` が 25)。文言とナラティブのパスでの使い方は [`narrative-and-document-generation-spec.ja.md`](../../../docs/design-guides/narrative-and-document-generation-spec.ja.md) にある。

### 4. 応答キャッシュ (`PromptCache`)

内容アドレス方式のディスクキャッシュ。キーはシステムプロンプト、ユーザープロンプト、モデルに区切りを挟んだ `sha256`。タスク種別と temperature はキーに含まれないので、同じモデルへのバイト単位で同一のプロンプトにだけ当たる。エントリは `<directory>/<16 進の先頭 2 桁>/<sha256>.json` の 1 ファイルで、テキスト、トークン数、モデル、レイテンシ、メタデータ (`finish_reason` を含む) を持つ。書き込みは原子的 (一時ファイルのあと `os.replace`) で、カウンタ (`hits`、`misses`、`writes`) はロックで守られるため、1 つのキャッシュを narrate の複数のワーカースレッドで共有できる。ファイルがない、または読めないときはミス扱い。`max_entries` は保持されるが、エントリを追い出すことはない。

### 5. 設定 (`build_from_config`)

最上位のセクションと、読まれるキー:

- `narrative` と `judgment`: `provider` (レジストリのキー)、`mode`、`model_map` (`small` / `medium` / `large`)、プロバイダと同名のサブブロック (そのプロバイダの設定)。`retry_attempts` (既定 3) と `retry_backoff_seconds` (既定 1.0) は `narrative` セクションからだけ読み、両方に適用する。サービスの `mode` は narrative セクションの値、なければ judgment セクションの値、それもなければ `template`。
- `cache`: `enabled` (既定 true)、`directory` または `cache_dir`、`max_entries` (既定 100000)。有効でも directory がなければ警告を出し、キャッシュは作らない。
- `prompts.registry_path`。

同梱のファイルにあるがコードが読まないキー: `timeout_seconds` (Ollama プロバイダのタイムアウトは 180 秒で固定、vLLM はサブブロックの自分の `timeout_seconds` を読み、Bedrock にはない)、`max_tokens_per_run` と `fallback_on_budget_exceeded` (トークン予算の仕組みはない)。`clinosim/types/config.py` の `LLMServiceConfig` はサービスを作る元ではない。そのうち読まれるのは `llm.judgment.mode` だけで、出力のメタデータにコピーされる。

同梱ファイル: `llm_service.yaml` (手元の Ollama、モデル `llama3.1:8b`、キャッシュ `./.llm_cache/local`、`max_entries` 5000)、`llm_service.bedrock.yaml` (Amazon Bedrock、リージョン `us-east-1`、階層ごとに Claude のモデル、キャッシュ `./.llm_cache/bedrock`)、`llm_service.sakura.yaml` (`qwen3:32b-q4_K_M` と `think: false` の Ollama サーバ、キャッシュ `./.llm_cache/sakura`)。Bedrock と Sakura のファイルは `judgment: {mode: template, provider: ""}` も設定している。

`clinosim narrate --provider {bedrock,ollama,vllm,openai_compatible,mock,template}`: 既定は `template` で、LLM を使わない。LLM のプロバイダでは `--llm-config` がファイルを指す。指定しない場合、`bedrock` は `llm_service.bedrock.yaml` を、`mock` はコード内の `MockProvider` を作り、それ以外のプロバイダ名はすべて `llm_service.yaml` を読む (そのため `vllm` と `openai_compatible` では、`vllm` または `openai_compatible` セクションを持つファイルを `--llm-config` で渡す必要がある)。

### 6. プロバイダ

すべてのプロバイダは `LLMProvider` プロトコルを実装する。`complete(prompt, model=None, max_tokens=1000, system_prompt="", temperature=0.4, stop_sequences=None) -> ProviderResponse` (`text`、`input_tokens`、`output_tokens`、`model`、`latency_ms`、`metadata`) と `health_check()`。レジストリ (`providers.build_provider`。`register_provider` で拡張する) のキーは次のとおり。

| キー | クラス | サブブロックから読む設定 |
|---|---|---|
| `local`、`ollama` | `OllamaProvider` | `endpoint` (既定 `http://localhost:11434`)、`model` (既定 `llama3.1:8b`)、`think` (設定したときだけ送る)。`/api/generate` を呼ぶ。 |
| `bedrock` | `BedrockProvider` | `region` (既定 `us-east-1`)、`profile`、`model_id`、`inference_profile_arn` (あればモデルより優先)。boto3 で Converse API を使う。 |
| `vllm`、`openai_compatible` | `VLLMProvider` | `endpoint` (既定 `http://localhost:8000`)、`model`、`enable_thinking`、`seed`、`timeout_seconds` (既定 300)、`response_format`。`/v1/chat/completions` を呼ぶ。 |
| `mock` | `MockProvider` | なし。定型のテキストを返す (プロンプトがバンドルを求めるときは、プレースホルダのセクションの JSON オブジェクト)。呼び出し回数を数える。 |

どのプロバイダも、出力が切れたことを `metadata["finish_reason"] == "length"` で報告する (Ollama は `done_reason`、Bedrock は `max_tokens`、vLLM は `finish_reason`)。バンドル方式はこれを使って、より大きな `max_tokens` で 1 回だけやり直す。Anthropic 直接のプロバイダはない。`register_provider` で追加できる。

## 未実装

以前の草稿の仕様書は、もっと大きなサービスを記述していた。次のものはコードにない。

- `LLMRequest`、`ClinicalEventData`、`PatientSummary`、`llm_service.request()`、`generate()`。モジュールが構造化されたイベントをこのサービスに渡すことはなく、サービスがそれからプロンプトを作ることもない。
- プロンプトファイルによるタスクごとのモデル階層 (`model_tier`)、プロンプトのフォーマッタ、イベントデータのスキーマ、応答パーサ。
- シナリオを一般化する `NarrativeCache` と `CachedNarrative.adapt`、`CostTracker`、トークン予算とテンプレートへのフォールバック、`LLMHealthReport`。
- 指数バックオフ、タイムアウト・レート制限・パース失敗の個別の扱い、サービス内での構造化データのみへの縮退。
- EC2 の Bedrock ゲートウェイ、`AnthropicDirectProvider`、独立クラスとしての `OpenAICompatibleProvider`、`create_provider` ファクトリ。
- 判断タスクのプロンプトと呼び出し側 (診断推論、治療決定、臨床判断、整合性レビュー)。

## 設計メモ
- LLM を呼ぶのはこのモジュールだけである。プロバイダの SDK は遅延 import するので、LLM を使わない実行に `boto3` や `httpx` は要らない。
- プロンプトは YAML ファイルなので、コードを変えずに文言を変えられる。プロンプトの言語は、生成する文章の言語と一致させる。
- リトライ、キャッシュ、トークンの集計はここにあり、内容面のフォールバック (LLM が失敗したときのテンプレート) は呼び出し側にある。そのため、サービスが失敗を隠すことはない。
- 失敗のあとに `clinosim narrate` を再実行しても、すでに成功したプロンプトは、同一のプロンプトがキャッシュに当たるので、二重には課金されない。
