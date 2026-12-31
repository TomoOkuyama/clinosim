# CLI リファレンス

`clinosim` は 3 つの独立ステージ + デバッグ / audit / dataset /
eval / benchmark subcommand で構成。Stage 1 (`simulate`) が
structural CIF を生成、Stage 2 (`narrate`) と Stage 3 (`export-fhir`)
は CIF 上で走り、Stage 1 と合成するか、または再現性・リモート LLM
実行・反復 narrative 実験のため独立に実行可能。`clinosim generate`
は `simulate` の deprecated alias として残る。

```
┌────────────────┐  ┌────────────────┐  ┌──────────────────┐
│ simulate       │→ │ narrate        │→ │ export-fhir      │
│ (Stage 1)      │  │ (Stage 2)      │  │ (Stage 3)        │
│ structured CIF │  │ narrative CIF  │  │ FHIR R4 NDJSON   │
└────────────────┘  └────────────────┘  └──────────────────┘
```

権威 source はサブコマンドごとの
`clinosim/simulator/cli_<command>.py` モジュール
([`clinosim/simulator/`](https://github.com/TomoOkuyama/clinosim/tree/master/clinosim/simulator)。`cli.py` は
登録と dispatch のみ) と、`clinosim/{audit,eval,benchmarks}/cli.py`
および `clinosim/dataset/__init__.py`。最新オプション一覧は `clinosim <subcommand> --help` で確認。

どのコマンドの `--seed` も `[0, 4294967295]` の整数を取ります。範囲外の値は使い方の誤り (usage error) になります。

## `clinosim simulate` — Stage 1 (structural シミュレーション)

集団駆動シミュレーション。structural CIF を生成し、末尾で
template Stage 2 narrative pass を自動実行するので
`clinosim simulate --format fhir-r4` だけで emit 可能な FHIR bundle
になる。`clinosim generate` は同じオプションを受け付ける。

| Option | Default | 説明 |
| --- | --- | --- |
| `-o, --output DIR` | `./output` (`--save-state` / `--resume` 指定時は `HOME/deltas/<終了日>`) | 出力ディレクトリ |
| `-p, --population N` | hospital config の `recommended_population` | Catchment population |
| `--country CODE` | `US` (`--resume` 時は保存値) | `US` または `JP` |
| `--start YYYY-MM-DD` | `--end` の 1 年前 | シミュレーション開始日 |
| `--end YYYY-MM-DD` | 前日 | シミュレーション終了日 = snapshot 日 |
| `--hospital-config PATH` | `clinosim/config/hospital_operations.yaml` (50 床) | Hospital config YAML |
| `--format ...` | `cif` (`--resume` 時は保存値) | `cif` / `csv` / `fhir-r4` (alias: `fhir`) から 1 個以上。出力アダプタのレジストリに `OutputAdapter` を登録することで追加できる。 |
| `-s, --seed N` | `42` (`--resume` 時は保存値) | ランダム seed |
| `--jp-insurance / --no-jp-insurance` | on (JP のみ) | JP 保険加入 / 被保険者番号 の含有 (FHIR `Coverage` として emit)。非 JP では無視。 |
| `--cache-dir DIR` | (未設定) | **非推奨**。今後のリリースで削除する。`--save-state` と `--resume` ([増分生成](incremental-generation.ja.md)) を使う。前回の出力ディレクトリの終わった入院を、シミュレーションし直さずに再利用する。入院を再利用した患者では、その入院で加わった病名と薬が後に引き継がれず、全期間を一度に実行した結果と異なることがある。 |
| `--save-state HOME` | (未設定) | 実行のエンジン状態をデータセットホーム `HOME` に保存 (`HOME/state/`。すべての出力を書き終えてから置き換える。`-o` なしの出力先は `HOME/deltas/<終了日>/`)。`--cache-dir`、`--resume` とは併用不可。[増分生成](incremental-generation.ja.md) を参照。 |
| `--full-recompute` | off | `--resume` と併用: 影響のある患者だけでなく全患者を再計算する。差分と状態は同じで、影響ありに含まれず取りこぼされた患者を報告する。[増分生成](incremental-generation.ja.md#再開が再計算する患者) を参照。 |
| `--resume HOME` | (未設定) | データセットホーム `HOME` に保存された実行を、保存された終了日の翌日から `--end` (既定は昨日) まで続ける。指定しなかったオプション (`--seed`、`--country`、`-p`、`--format`、`--jp-insurance`) は保存された状態から引き継ぎ、指定した値が異なれば拒否する。保存された終了日と同じ `--end` はやることがなく、終了コード 0 で終わる。出力は差分 (前回の実行と違うものだけ: 新規・変更されたリソースとレコード、`_deleted.ndjson`、`_deleted_records.txt`、`_replaced_records.csv`、マニフェストの `incremental`) で、空か新規でなければならない `HOME/deltas/<終了日>/` に書かれ、状態とその台帳は差分を書き終えてから置き換わる。`--save-state`、`--cache-dir` とは併用不可。[増分生成](incremental-generation.ja.md) を参照。 |
| `--log-file PATH` | `<output>/simulator.log` | 構造化 JSONL simulator ログ。`tail -f` で live 監視。level は `CLINOSIM_LOG_LEVEL` (default `INFO`)。 |
| `--allow-legacy` | off | (JP のみ) JP-CLINS package 未インストール時に legacy 5-digit JLAC10 OID 出力を許可。default は fail-loud — `--country JP` は eCS 準拠出力のため JP-CLINS package を要求。 |
| `--decision-log [RULE_PREFIXES]` | off | patient ごとの決定ログを `<output>/decisions.log` に書く。rule の判断 1 件につき JSON 1 オブジェクト (patient、encounter、入院日、rule が発火したか、その理由)。「なぜ自分の rule が発火しないのか」に答える。大きく (p=10000 で約 10^6 行)、生成レコードは変えない。rule prefix をカンマ区切りで渡す (例 `discharge.criterion,drug_safety.gate`) と、絞った実行で小さく保てる。 |

## `clinosim narrate` — Stage 2 (臨床文書)

> **注**: template モードの DocumentReference は Stage 1 の
> `TemplateNarrativePass` により自動 emit されるので、
> `clinosim simulate --format fhir-r4` は別途 `narrate` step なしでも
> `docStatus="final"` 文書付きの valid な FHIR bundle を生成。
> 後で `narrate` を実行すると新規 narrative version が書かれ、
> template provider の default で `current_version.txt` は新 version
> を指すよう更新される。

既存 CIF ディレクトリを読み、臨床文書を生成。
`<cif>/narratives/<version_id>/` に新規 narrative バージョンを書き
出す。

| Option | Default | 説明 |
| --- | --- | --- |
| `--cif-dir DIR` | **必須** | 既存 CIF ディレクトリへのパス |
| `--provider NAME` | `template` | Narrative 生成器: `template` (決定的)、または LLM provider: `bedrock`、`ollama`、`mock`、`vllm` (OpenAI 互換 `/v1/chat/completions`; SGLang 他 OpenAI 互換サーバも対象)、`openai_compatible` (`vllm` の alias)。 |
| `--llm-config PATH` | provider ごとの default | LLM サービス YAML (`clinosim/config/llm_service*.yaml`)。Default: `bedrock` → `llm_service.bedrock.yaml`、`ollama` → `llm_service.yaml`、`mock` → in-code `MockProvider`。 |
| `--version-id ID` | provider 名 | Narrative バージョンディレクトリ名 |
| `--tasks LIST` | 登録済の全文書種 | カンマ区切りの文書種フィルタ (registry の `type_key` 値。例: `admission_hp,discharge_summary,operative_note,procedure_note,death_certificate`) |
| `--country CODE` | 自動検出 | Country code (display 言語)。省略時は `cif/metadata.json` から読む。CIF metadata と矛盾する明示値は fail-loud。 |
| `--set-current / --no-set-current` | provider 依存 | `current_version.txt` を更新。Default: `--provider template` では yes、LLM provider (bedrock/ollama/mock) では no (試験 run が production export を知らないうちに上書きしないため)、`--patient-filter` 指定時はどの provider でも常に no (一部の患者だけの run を現行版にしないため)。明示指定は常に勝つ。 |
| `--seed N` | `42` | 決定性のための RNG seed |
| `--patient-filter REGEX` | (未設定) | 患者ファイル stem / `patient_id` に対する正規表現 — マッチする患者のみ narrate (リモートで患者ごとに繰り返し実行する用途)。フィルタは version manifest に記録。 |
| `--merge-into-version` | off | `--patient-filter` 併用時: 既に文書がある version ディレクトリへの書き込みを許可 (iterate-one-patient loop)。指定なしでは非空 version への filtered write は拒否。 |
| `--concurrency N` | `1` | narrate worker thread 数。値を上げると batching LLM backend (vLLM continuous batching 等) が N 個の in-flight `generate()` 呼を吸収 — サーバの `--max-num-seqs` またはその一部に合わせる。thread-safe provider (Ollama / vLLM / Mock) 必須。 |

**文書 scope** (デフォルト): CIF の国について
`clinosim/modules/document/narrative/registry.py::specs_for_country()`
に登録された全文書種 — US は 13 種 (入院時 H&P、経過記録、退院時サマリー、
死亡退院サマリー、死亡診断書、手術記録、処置記録、看護文書 3 種、外来 SOAP、
ED note、ED トリアージ note)、JP は 18 種 (同じ 13 種 + 入院診療計画書、
栄養管理計画書、リハビリテーション実施計画書、診療情報提供書、健診結果報告書)。

詳細は [../clinical_documents.ja.md](../clinical_documents.ja.md)
参照。

## `clinosim export-fhir` — Stage 3 (FHIR R4 NDJSON)

既存 CIF ディレクトリを読み、FHIR R4 Bulk Data NDJSON ファイルを
書き出す。`DocumentReference` は `record.documents`
(Stage 1 の `document_enricher` が populate。本文は選択した
narrative version が与える) から emit。

| Option | Default | 説明 |
| --- | --- | --- |
| `--cif-dir DIR` | **必須** | 既存 CIF ディレクトリへのパス |
| `-o, --output DIR` | `<cif>/../fhir_r4` | 出力ディレクトリ |
| `--country CODE` | `US` | `US` または `JP`。**CIF からは読み取らない** (`narrate` とは異なる): JP の CIF には `--country JP` を渡さないと US ロケールで出力される |
| `--narrative-version ID` | `current` | Narrative version id (default は `current_version.txt` を参照) |

## `clinosim catalog-codes` — リリースが出力しうる全コード

このバージョンが国ごとに出力しうる全コードのカタログを、データセットの `catalog/codes-used.ndjson` ([出力形式](output-formats.ja.md)) と同じ形式 (`count` と `patients` を除く) で書く。参照データは simulator と FHIR builder が使う関数 (薬剤カタログと投与経路クラス、検査・微生物のコード表、コード体系レジストリ) を通して解決するため、一覧は上界であり、ある seed が引くコードではなく参照データが許すコードを示す。薬剤名は全ての指示経路と組で載る。JP カタログはエクスポートと同様に JP-CLINS パッケージに従う (パッケージ無しで `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1` なら旧 JLAC10 コード)。リリースにファイルは添付されない。`clinosim terminology fetch` のあとでコマンドを実行する。

| Option | Default | 説明 |
| --- | --- | --- |
| `--country CODE` | **必須** | `US` または `JP` |
| `-o, --output FILE` | **必須** | 出力 NDJSON ファイル |
| `--previous FILE` | なし | 比較対象の以前のリリースの同国カタログ |
| `--diff-label TEXT` | `the previous release` | 比較で使う以前のリリース名 |
| `--diff-output FILE` | stdout | 比較 (追加・削除・display / 単位の変更) を Markdown で書く先 |

## `clinosim test-disease [DISEASE_ID]`

特定入院疾患の forced シナリオ生成 (デバッグ / golden fixture /
患者 profile からの起動)。`DISEASE_ID` は
`--patient-profile` 指定時は任意。

| Option | Default | 説明 |
| --- | --- | --- |
| `--patient-profile NAME` | (未設定) | 患者 profile fixture 名またはパス; CLI 引数は profile field を上書きし stderr `WARN` を出す |
| `-n, --count N` | 3 (または profile count) | 患者数 |
| `--severity LEVEL` | (YAML から) | severity 強制: `mild` / `moderate` / `severe` |
| `--archetype NAME` | (YAML から) | archetype 名強制 |
| `-s, --seed N` | 42 (または profile `random_seed`) | Random seed |
| `--country CODE` | US (または profile country) | Country code |
| `--format ...` | (stdout debug) | `cif` / `fhir-r4` / `csv` / `all` から 1 個以上。`-o` 必須。 |
| `-o, --output DIR` | (未設定) | 出力ディレクトリ (`--format` 指定時必須)。設定時は疾患別ミニコホートで 3-stage pipeline (structural CIF + template narrative + FHIR / CSV) を実行。 |

```bash
clinosim test-disease heart_failure_exacerbation \
  --severity severe --archetype treatment_resistant -n 3
```

## `clinosim test-encounter CONDITION_ID`

単一 ED / 外来 encounter YAML を通じて 1 (以上) の患者を simulate。

| Option | Default | 説明 |
| --- | --- | --- |
| `-n, --count N` | 1 | 患者数 |
| `-s, --seed N` | 42 | Random seed |
| `--country CODE` | US | Country code |
| `--age N` | (サンプリング) | 患者年齢強制 |
| `--sex M/F` | (サンプリング) | 患者性別強制 |
| `--format ...` | (stdout debug) | `test-disease` と同じ |
| `-o, --output DIR` | (未設定) | 出力ディレクトリ (`--format` 指定時必須) |

```bash
clinosim test-encounter migraine --age 35 --sex F
```

## `clinosim validate`

生成データを公開ベンチマークに対して品質 check。

| Option | Default | 説明 |
| --- | --- | --- |
| `-p, --population N` | 5000 | Population size |
| `-s, --seed N` | 42 | Random seed |
| `--country CODE` | US | Country code |

## `clinosim list-diseases`

全 36 入院疾患プロトコル (`clinosim/modules/disease/reference_data/*.yaml`)
+ 48 ED / 外来 encounter 症状
(`clinosim/modules/encounter/reference_data/*.yaml`) を表示。

## `clinosim check-attributes` — 個人の属性

個人の属性の宣言 (`clinosim/modules/clinical_course/reference_data/person_attributes/*.yaml`: 喫煙状況、飲酒、BMI、職業、婚姻状況) を検査する。宣言が挙げる判定点がすべて YAML の行または名指ししたコードで裏付けられていること、出力ファイルがそのフィールドを書いていること、国の表が宣言済みの水準だけを抽選することを確かめる。属性ごとに 1 行を表示し、不備ごとに `FAIL <file>: <key>: <what is wrong>` を表示する。不備があれば終了コード 1。

| Option | Default | 説明 |
| --- | --- | --- |
| `--cohort DIR` | — | 生成済みコホート (`--format cif`) から、各属性の宣言済み指標を水準ごとに表示 |
| `--attribute ID` | 全属性 | この属性だけ |
| `--min-age N`, `--max-age N` | — | `--cohort` 指定時: この年齢範囲の患者だけ |

コホートに含まれるのは期間中に病院に来た人なので、割合は患者の中での値である。ガイド: [個人の属性](../clinical/person-attributes.ja.md)。

## `clinosim enumerate` — 網羅的デバッグ

(疾患 × severity × course_archetype) と (encounter × severity) の
各組合わせをそれぞれ 1 患者ずつ生成。集団駆動サンプリングは大 `-p`
でも rare pattern が発火しないことがあるため、`enumerate` は
決定的に全組合わせをカバーする。

| Option | Default | 説明 |
| --- | --- | --- |
| `-o, --output DIR` | **必須** | `cif/` / `cif/narratives/template/` / `fhir_r4/` / `enumeration_manifest.json` を書き出す |
| `--level LEVEL` | `full` | `basic` (シナリオごとに 1)、`severity` (シナリオ × severity)、`full` (疾患 × severity × course_archetype、加えて encounter × severity ごとに 1) |
| `--country CODE` | `US` | `US` または `JP` |
| `--include-both-countries` | off | JP + US を 1 run で emit (case 数がおよそ倍) |
| `--seed N` | 42 | sub-seed 導出用のベース seed |
| `--yes-large` | off | coverage 爆発ガード (閾値: 2000 患者) をバイパス |
| `--format ...` | `cif fhir-r4` | `cif` / `fhir-r4` / `csv` / `all` |
| `--dry-run` | off | 計画のみ — 発見シナリオと case 数を表示、simulate / write せず |

## `clinosim diff` — snapshot diff → Bundle transaction

2 つの連続 snapshot を FHIR Bundle transaction に変換 (F3;
day-N vs day-M 追記)。export 済み FHIR ディレクトリで実行。

| Option | Default | 説明 |
| --- | --- | --- |
| `--old DIR` | **必須** | 前 snapshot の FHIR 出力ディレクトリ |
| `--new DIR` | **必須** | 現 snapshot の FHIR 出力ディレクトリ |
| `--output-bundle PATH` | **必須** | Bundle transaction JSON 出力パス |
| `--output-summary PATH` | stdout | サマリテキスト出力パス |
| `--old-cursor DATE` | old ディレクトリ名 | 前 cursor 日付 (サマリ用) |
| `--new-cursor DATE` | new ディレクトリ名 | 現 cursor 日付 (サマリ用) |

## `clinosim load` — FHIR NDJSON を FHIR サーバに送る

`<output dir>/fhir_r4/*.ndjson` を、`PUT <type>/<id>` エントリの transaction Bundle として FHIR R4 サーバに送ります。reference の多くがロード済みのリソースを指すロード順で送ります。標準の FHIR REST インターフェースだけを使います。詳細は [FHIR サーバへの読み込み](../fhir-server-ingestion.ja.md) を参照。データセットホーム (`--save-state` / `--resume`) の出力では、サーバごとにどの差分までロードしたかをホームに記録します。サーバにまだ無い過去の差分を古い順に先にロードし、ロード済みより古い差分は拒否します ([詳細](incremental-generation.ja.md#差分を-fhir-サーバにロードする))。

| Option | Default | 説明 |
| --- | --- | --- |
| `OUTPUT_DIR` | **必須** | 実行の出力ディレクトリ |
| `--server URL` | `--dry-run` 以外で必須 | FHIR ベース URL |
| `--batch-size N` | 200 | Bundle あたりのリソース数 |
| `--method transaction\|batch\|import` | `transaction` | Bundle の種類。`import` は Bulk Data `$import` を使う |
| `--source-base-url URL` | `import` で必須 | サーバが `<type>.ndjson` を取得する URL |
| `--import-timeout SEC` | 3600 | import ジョブを待つ秒数 |
| `--header "Name: value"` | なし | 追加の HTTP ヘッダ。繰り返し指定可。値は表示しない |
| `--bearer-token-env VAR` | なし | bearer トークンを保持する環境変数 |
| `--types A,B` | 存在する全型 | ロードするリソース型 |
| `--dry-run DIR` | off | Bundle を番号付き JSON として `DIR` に書き出し、何も送信しない |
| `--timeout SEC`, `--max-retries N` | 120, 5 | リクエストのタイムアウト。429/502/503/504 や接続断での Bundle ごとの再試行回数 |
| `--continue-on-error` | off | Bundle が失敗しても続行 |
| `--delete-after-load` | off | すべてロードできた後に、ロードした `fhir_r4/` と隣の `cif/`・`csv/` を削除する (`state/` は削除しない) |

終了コード 0 は全エントリが受理されたときだけです。既定値は `clinosim/config/fhir_load.yaml` にあります。

## `clinosim regenerate-goldens`

回帰テストが比較の基準とする叙述文書 (golden) を、
`tests/fixtures/patient_profiles/` 下の canonical 患者 profile について再生成する。1 document 1 ファイル:
`<profile>/<variant>/<document_id>.json` (`<variant>` は `template` または
`llm-<tag>`)。実行は再生成する profile と variant のディレクトリだけを書き換え、
生成されなくなった document のファイルを削除し、document が 1 件も生成されない
場合は何も削除せず失敗する。

| Option | Default | 説明 |
| --- | --- | --- |
| `--profile NAME` \ | `--all` | (どちらか必須) | 単一 profile 名、または全 profile |
| `--provider NAME` | `template` | `template` (`<name>/template/` を書く)、または `mock` / `bedrock` / `ollama` (`<name>/llm-<tag>/` を書く) |
| `--llm-config PATH` | (provider ごとの default) | `narrate` に渡す LLM サービス YAML |
| `--model-tag TAG` | provider 名 | LLM golden の variant ディレクトリ tag (`llm-<tag>`) |

## `clinosim check-narratives` — 意味的 narrative-CIF ゲート

LLM が書いた叙述文書の内容を、患者プロファイルの期待値と照合するゲート。LLM の文章は
毎回変わるため byte 比較が使えない。exit 0 = pass、1 = 検出あり。

| Option | Default | 説明 |
| --- | --- | --- |
| `--cif-dir DIR` | **必須** | CIF ディレクトリへのパス |
| `--version ID` | **必須** | check 対象 narrative version id (例: `llm-mock`、`ollama`) |
| `--profile NAME` | (未設定) | 患者 profile — expectation を `tests/fixtures/patient_profiles/<name>.llm-expectations.yaml` に解決 |
| `--expectations PATH` | (未設定) | 明示的 expectation YAML パス (`--profile` を上書き) |
| `--report PATH` | (未設定) | `SemanticCheckReport` 全体を JSON で書き出す |

## `clinosim audit` — per-Module PR ゲート

サブコマンドは 3 つ:

| サブコマンド | Option | 説明 |
| --- | --- | --- |
| `clinosim audit run` | `-d, --cohort-dir DIR` (**必須**)、`--module NAME` (繰り返し可、default: 登録済み全 module)、`--axis NAME` (繰り返し可、default: 全 axis)、`--report PATH` | 生成コホートに audit を実行し Markdown レポートを表示。`--report` で `PATH` にも書く。全体が FAIL なら exit 1、`--module` / `--axis` が不正なら exit 2。 |
| `clinosim audit smoke` | `-d, --cohort-dir DIR` (**必須**) | 高速な配管チェック。`silent_no_op` axis だけを実行。FAIL なら exit 1。 |
| `clinosim audit list` | (なし) | 登録済み module と、各 module が宣言する check を一覧表示。 |

audit はモジュールごとのプラグインで動く。現在登録済みのプラグインは
6 つ (`antibiotic`、`document_chain`、`hai`、`imaging_chain`、
`order_service_request`、`triage_chain`。最新の一覧は
`clinosim audit list` で確認)。`drug_safety` は audit プラグインではない。
`clinosim/audit/README.ja.md` と
[`../audit-cycles/`](../audit-cycles/README.ja.md) の workflow 参照。

## `clinosim terminology` — 外部の用語体系と FHIR パッケージ

`clinosim/codes/sources.yaml` に載っている外部の用語体系を表示・取得・取り込み・確認します。clinosim が同梱しないパッケージ (JP-CLINS、jpfhir-terminology、JP Core、JP-eCheckup) は、SHA256 とバージョンを検証したうえでキャッシュディレクトリ (`$CLINOSIM_TERMINOLOGY_DIR`、未設定ならユーザーのキャッシュ) に置かれます。詳しくは [用語体系の取得と更新](../getting-started/terminologies.ja.md) を参照してください。

| サブコマンド | オプション | 説明 |
|---|---|---|
| `clinosim terminology status` | `--country CC`, `--dir DIR`, `--json` | 用語体系ごとに、扱い方・固定した版・インストール先・ライセンスを表示 |
| `clinosim terminology fetch [SOURCE_ID ...]` | `--country CC`, `--with-validation`, `--dir DIR`, `--force`, `--accept-license SOURCE_ID`, `--snomed-rf2 PATH`, `--tx-server URL`, `--tx-delay SECONDS`, `--update` | 国の生成に必要なパッケージ (`--with-validation` で検証ツール専用のパッケージも) または指定した用語体系をダウンロード。取得済みで検証済みのものは飛ばします。`--update` は、提供元が更新のたびにファイルを置き換える用語体系 (診療行為マスター) 用で、提供元のページを読み、キャッシュに無い版が出ていればそれをダウンロードします。後ろの 4 つのオプションは、利用者がライセンスを持つ任意の SNOMED CT 用です (`fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct`、またはライセンスを持つターミノロジーサーバーの `--tx-server URL`)。[用語体系](../getting-started/terminologies.ja.md)参照 |
| `clinosim terminology import SOURCE_ID PATH` | `--dir DIR` | ご自身のライセンスで入手したファイルを、`user-imported` ソースのキャッシュフォルダへコピーする |
| `clinosim terminology update --check` | `--country CC`, `--json`, `--fail-on-newer`, `--timeout S` (既定 10) | 用語体系ごとに、提供元がマニフェストの記録より新しい版を公開しているかを報告。ダウンロードも変更もせず、失敗した用語体系だけを「不明」にします |
| `clinosim terminology validator --country CC` | `--jar` / `--args` / `--home HOME` のどれか、`--dir DIR` | FHIR validator の jar のパス、その国の追加フラグを表示、または検証用パッケージを `HOME/.fhir/packages` に配置 |
| `clinosim terminology refresh SOURCE_ID` | `--dry-run` | メンテナ向け: マニフェストが指定するスクリプトで同梱スナップショットを作り直す (リポジトリのチェックアウトとネットワークが必要) |
| `clinosim terminology provenance [FILE]` | `--code CODE` (`FILE` と併用: 説明するコード)、`--json` | 同梱コードレジストリの表示文字列の出どころを表示。`FILE` は `icd-10.yaml` のようなレジストリのファイル名 |

## `clinosim dataset` — 名前付きプリセット dataset builder

4 つの名前付きプリセット (`us-100`、`us-1000`、`jp-100`、
`jp-1000`) をビルドまたは一覧表示。詳細は
[`datasets-full.ja.md`](datasets-full.ja.md)。

```bash
clinosim dataset list
clinosim dataset build jp-100 --output ./jp-100
```

`-o, --output DIR` は必須で、ディレクトリが既に存在する場合は上書きされます。

`--allow-legacy` (JP プリセット、テストハーネス用のみ) は JP-CLINS パッケージ無しでビルドします。検査コードは JP-CLINS 非準拠の旧 5 桁 JLAC10 になるため、データ生成には使わないでください。

## `clinosim eval` — 公開 3 軸評価

生成コホートを structural / clinical / locale の 3 軸でスコア化。
[`../eval.ja.md`](../eval.ja.md) と
[`../eval-rules.ja.md`](../eval-rules.ja.md) 参照。

| Option | Default | 説明 |
| --- | --- | --- |
| `-d, --cohort-dir DIR` | **必須** | コホートのルートディレクトリ (`fhir_r4/` NDJSON を含む)、または Synthea の `fhir/` 出力ディレクトリ (自動検出し `<cohort-dir>/../synthea-normalized/` に正規化) |
| `--json PATH` | (未指定) | JSON レポートを `PATH` に書く |
| `--md PATH` | (未指定) | Markdown レポートを `PATH` に書く |
| `--country CODE` | 検出した全国 | 1 つの国のサブディレクトリに限定 (複数ならフラグを繰り返す) |
| `--strict` | off | いずれかの axis に FAIL の check があれば exit 1 (default は常に exit 0) |
| `--only-axes LIST` | 登録済み全 axis | axis id のカンマ区切り (例 `clinical,locale`)。未知の id は即エラー |
| `--synthea-normalize DIR` | `<cohort-dir>/../synthea-normalized/` | `--cohort-dir` が Synthea 出力のとき、正規化レイアウトの書き出し先 |

## `clinosim benchmark` — P2-15 予測ベンチマークハーネス

下流 ML 予測ベンチマーク (AKI、sepsis)。
[`../benchmarks.ja.md`](../benchmarks.ja.md) と
`clinosim/benchmarks/README.ja.md` 参照。

`clinosim benchmark {sepsis,aki} --cif-dir DIR [--json]`: タスクは位置引数、
`--cif-dir` (**必須**) は CIF のルートディレクトリ (`structural/patients/` を含む)、
`--json` は人間向けの要約の代わりに機械可読な JSON を出力する。

## 典型的ワークフロー

**ローカル template のみ実行 (LLM なし、決定的):**
```bash
clinosim simulate -o ./output -p 5000 --country US --format fhir-r4
# Stage 2 template narrative + Stage 3 FHIR NDJSON が ./output 配下に出る。
```

**ローカル LLM (Ollama):**
```bash
clinosim simulate -o ./output -p 5000 --country US --format cif
clinosim narrate --cif-dir ./output/cif \
    --provider ollama --version-id ollama_en_v1
clinosim export-fhir --cif-dir ./output/cif --narrative-version ollama_en_v1
```

**分割: ローカル Stage 1、EC2 Stage 2 (Bedrock)、ローカル Stage 3
に戻る:**
```bash
# ローカルマシン
clinosim simulate -o ./output -p 5000 --country US --format cif
scp -r ./output/cif ec2-user@ec2-host:/home/ec2-user/

# EC2 (IAM ロールに bedrock:Converse)
clinosim narrate --cif-dir /home/ec2-user/cif \
    --provider bedrock --version-id bedrock_sonnet_en_v1

# 結果を pull back、それから FHIR export をローカル実行
clinosim export-fhir --cif-dir ./output/cif \
    --narrative-version bedrock_sonnet_en_v1
```

EC2 + Bedrock セットアップガイドは
[../bedrock_setup.ja.md](../bedrock_setup.ja.md) 参照。

---
