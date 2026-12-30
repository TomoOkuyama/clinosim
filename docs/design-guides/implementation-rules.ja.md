# clinosim Implementation Rules — 実装者必読の不変則集

**Status:** Active
**Audience:** clinosim のコードを書く・直す全ての人とコーディングエージェント。
**位置づけ:** コーディング規則の入口。ここに書かれた規則は例外なく適用される。ドメインごとの詳細規則は binding spec (下表)、規則が指す共通ヘルパーは [`shared-helpers-catalog.ja.md`](shared-helpers-catalog.ja.md)、モジュール作成の HOW-TO は `docs/CONTRIBUTING-modules.ja.md` にある。
迷ったら判断 4 軸:**データ品質 / 臨床整合性 / メンテ性(責任分解点)/ コンセプト適切性**。

### 規則の所在

| 関心事 | 読む文書 |
| --- | --- |
| すべての変更に適用される規則 (本書) | `implementation-rules.ja.md` |
| X にどの共通ヘルパーを使うか | [`shared-helpers-catalog.ja.md`](shared-helpers-catalog.ja.md) |
| 文書の言語・コメント・定数の置き場所・dead code | [`documentation-and-code-quality-policy.ja.md`](documentation-and-code-quality-policy.ja.md) |
| コード体系・表示名・多言語化・fallback | [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) |
| 乱数・シード・時計 | [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md) |
| 参照データ YAML・年齢帯・定数 | [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md) |
| 薬剤オーダー・保留・投与・退院処方 | [`medication-lifecycle-spec.ja.md`](medication-lifecycle-spec.ja.md) |
| 検査値・オーダー・結果 | [`lab-orders-and-results-spec.ja.md`](lab-orders-and-results-spec.ja.md) |
| 文書計画と narrative の文言 | [`narrative-and-document-generation-spec.ja.md`](narrative-and-document-generation-spec.ja.md) |
| encounter の設定・スナップショット・FHIR 仕上げ | [`encounter-lifecycle-and-export-spec.ja.md`](encounter-lifecycle-and-export-spec.ja.md) |
| FHIR 完全性 (C1 / C2 / C3) | [`data-model-and-completeness-conventions.ja.md`](data-model-and-completeness-conventions.ja.md) |
| FHIR builder を書く | [`fhir-data-generation-logic.ja.md`](fhir-data-generation-logic.ja.md) |

---

## グランドデザイン: コードとデータの分離

clinosim は **ロジックをコードに、定数・変数・パラメータをすべてデータに**
置く。これは本ページのほかのすべての規則に優先する基本原則である。

- **国・年齢 / 年齢帯・性別**によって異なるもの、および調整対象の臨床・統計値
  (閾値・カットオフ・レート・確率・分布・期間と間隔・用量上限・コード・表示
  文言・書式・順序付きリスト) は YAML (`reference_data/`、
  `clinosim/locale/<country>/`、`clinosim/codes/data/`、`clinosim/config/`)
  に出典付きで置き、コードはローダー経由で読む。
- コードは国・年齢・性別の分岐で**値を選ばない**
  (`if is_jp(country): x = ...`、`country == "JP"`、`if age < 18: dose = ...`、
  `if sex == "F": ...`)。国・年齢帯・性別をキーに表を引く。国の追加や年齢帯の
  変更は YAML の編集だけで済む構造にする。
- 国固有の**処理** (ある国だけが使うアルゴリズム: 検証番号の計算、eGFR の式、
  JP Core 要素の組み立てなど) はコードに書くが、名前付きの実装としてコードに
  登録し、**どの国がどの実装を使うかは YAML で選ぶ**
  (`locale/<country>/egfr_equation.yaml` が式を指定し、コードは各式を実装する)。
  共通の流れは `if is_jp(...)` で分岐せず、国の YAML が指す実装を呼ぶ。新しい国は
  既存の実装なら YAML だけで済み、本当に新しいアルゴリズムのときだけコードを足す。

  | 何が違うか | 置き場所 |
  |---|---|
  | 値 (コード・文言・閾値・年齢帯・単位・表) | YAML |
  | 一部の国だけが使うアルゴリズム | コード (名前付きの実装) |
  | 国がどのアルゴリズム・構造を使うか | YAML |

- そうした登録の仕組みがまだない箇所で、コードの国分岐が決めてよいのは、
  プロファイルが要求する構造 (US 出力にない JP Core / JP-CLINS の要素・スライス・
  リソース) を**出すかどうか**だけで、その中の値は YAML から取る。
- Python に数値を置いてよいのは、ポリシー §5.1 の文書化された式定数モジュール
  (`_<topic>_thresholds.py` / `_<topic>_defaults.py`) だけ: 1 つの式の係数、
  RNG の salt、YAML の fallback、enum とキー。
- 国・年齢・性別のデータをコードに直書きする変更はレビューで差し戻す。既存の
  直書きに触れたら、小さければ同じ PR で YAML に移し、大きければ Issue に
  する。
- ラチェットテスト (`tests/unit/repo/test_code_data_separation_3137.py`) は、国・言語の
  分岐と比較中の数値リテラルの合計を、記録した合計に保つ。増えれば失敗し、減れば
  ベースラインを編集せずに通り、ファイルの移動・改名は増加ではない。機能の変更で
  ベースラインを編集しない。記録した合計は
  `python -m tests.unit.code_data_separation --write` で下げる (合計は上げられない)。

置き場所の詳細: [文書・コード品質ポリシー §5](documentation-and-code-quality-policy.ja.md#5-定数と設定)、
[設定・参照データ仕様](configuration-and-reference-data-spec.ja.md)。

---

## 0. Workflow 規律(コードを書く前に)

1. **Workflow**: 1 GitHub Issue = 1 PR → コードと binding spec を読む → TDD 実装(test first)→
   生成コホートでの検証 → PR → レビュー(finding は実証必須)→ fix → 全 suite green → merge。
   拡張ポイントを追加・変更する設計は ADR を書く([`docs/architecture/`](../architecture/README.ja.md) 参照)。
2. **Scope discipline**: spec 確定後の scope 拡大禁止。scope 外の発見は
   「データ品質/臨床整合性に必須」の場合のみ対応、それ以外は
   **GitHub Issues board に formal entry 化** (`docs/roadmap.ja.md` 参照) — 文脈・file:line・修正案つきで。
3. **着手前 status audit**: TODO/ドキュメントの記述を鵜呑みにせず、**実装前に実測で検証**
   (先に生成コホートで挙動を数える — 報告された gap は既に直っていることが多い)。
4. **観測前に語らない**: ツール結果を見る前に「成功した」と書かない。検証は実行結果
   (test 出力・実 cohort の grep・sha256)で示す。
5. **Commit 規約**: `<type>(<module>): <要約>`、type は `feat` / `fix` / `refactor` / `docs` /
   `test` / `chore`。`git commit --signoff` で署名する (DCO)。push と PR 作成は検証 green 後。

## 1. コーディング標準

- Python 3.11+ / ruff (line length 120) / mypy (`mypy clinosim/`。CI は ruff check・ruff format --check・mypy の
  失敗で merge をブロックする) / vulture (未使用コード。フレームワークが読むメンバーは `.vulture-whitelist.py` へ)。
- **名前は [`naming-spec.ja.md`](naming-spec.ja.md) に従う**: 一つの意味に一つの名前。単位、日付か日時か、関数が乱数を引くかどうかは名前に書く。規則より前からある名前はラチェットが数えており、新しい名前でその数を増やさない。
- **コード内コメント・docstring は英語**。例外は文書ポリシー §4 の日本の仕様に関するカテゴリのみ。
  ドキュメントは `*.md` が英語、日本語版は `*.ja.md`
  ([`documentation-and-code-quality-policy.ja.md`](documentation-and-code-quality-policy.ja.md) §1)。
- **モジュール間で共有する型と CIF の型は `clinosim/types/` にのみ定義**(YAML config = Pydantic
  BaseModel(AD-18)、runtime = `@dataclass`)。モジュールの外に出ない private な型 (自モジュールの
  参照 YAML を検証する Pydantic モデル (`_models.py` か loader の隣) と内部用の補助型) はモジュール内に
  置いてよい。2 つ目のモジュールが必要とした時点で `clinosim/types/` に移す。
- **Public API = module の先頭 `_` を持たない submodule の、先頭 `_` を持たない名前。module README の
  `## Public API` に列挙する。** `__init__.py` は使いやすい一部を re-export してよく、全面 re-export は
  必須ではない (cycle を避けている遅延 import が eager になる)。`engine.py` が import してよいのは
  `## Dependencies` に宣言した module の public API だけ。リポジトリ外のコードは `clinosim.api` だけを使う。
  強制しているのは private 名の規則だけ (§2.1 の規則 3)。
- コメントは「コードが示せない制約」だけを書く。変更の経緯説明・自明な説明は書かない。

## 2. アーキテクチャ不変則(データフロー)

| 不変則 | 内容 |
| --- | --- |
| AD-17 | **CIF がシミュレーションの唯一の出力**。format adapter(FHIR/CSV)は CIF だけを読む |
| AD-30 | **CIF は code のみ、display text 禁止**。表示解決は出力時に `clinosim.codes.display(...)` と明示的な fallback |
| AD-65 | **structural / narrative の 2 層 file 分離**。Stage 1 は `ClinicalDocument` stub のみ(narrative=None)、narrative は post-simulation の `NarrativePass` が `narratives/<version>/` に書く。inline 混在禁止 |
| AD-31 | FHIR は Bulk Data NDJSON(resource id は type 内 globally unique、reference は同 export 内で解決) |
| AD-32 | `--end` = snapshot date。シミュレーションは終了日を読まない: 入院は最後まで生成し、`simulator/snapshot_view.py::view_records_at` が終了日で記録を切る。in-progress encounter semantics 遵守(determinism 仕様 §1.7) |
| AD-55/56 | module は `CIFPatientRecord.extensions[<module>]` に書く(typed field 追加は Base のみ)。拡張は 3 registry(`register_bundle_builder` / `register_output_adapter` / `register_enricher`)経由 — dispatch 本体を編集しない |
| AD-11 | **LLM 呼出しは `llm_service` 経由のみ**。narrative 層からは `LLMService.complete_prompt()` が唯一の seam。provider SDK の直接 import 禁止 |

## 2.1 モジュール境界

依存は下向きに限る: 基盤 → ドメインモジュール → シミュレータ (全体の進行)。
出力アダプタ、QA (`clinosim/eval/`、`clinosim/audit/`)、国別パッケージは、基盤と
モジュールの公開名を読み、シミュレータは読まない。`clinosim/` 内の
すべての import 文 (関数内と `TYPE_CHECKING` の import を含む) と、`reference_data`
ディレクトリへ組み立てるすべてのパスについて、次の 6 規則が成り立つ:

| # | 規則 |
|---|---|
| 1 | 基盤パッケージ — `datafiles`、`determinism`、`seeding`、`age_bands`、`timeutil`、`reference_data`、`log`、`countries/__init__`、`country_profile`、`codes`、`locale`、`types`、`modules/_shared` — は、`clinosim.modules` (`modules/_shared` を除く)、`clinosim.simulator`、`clinosim.eval`、`clinosim.audit` を import しない。 |
| 2 | ドメインモジュール `clinosim/modules/<m>/` (`output` 以外のすべての `m`) は `clinosim.simulator` を import しない。 |
| 3 | どのパッケージも、別のパッケージの `_` で始まるモジュールや名前を import しない。パッケージとは `clinosim/modules/<m>/`、`clinosim/countries/<cc>/`、またはそれ以外の `clinosim/` 直下のディレクトリ・ファイルである。 |
| 4 | `clinosim/modules/output/` は `clinosim.simulator` を import しない (AD-17、AD-58)。 |
| 5 | `clinosim/eval/` と `clinosim/audit/` は `clinosim.simulator` を import しない。 |
| 6 | どのパッケージも、別のパッケージの `reference_data` ディレクトリへのパスを組み立てない。所有モジュールのアクセサを通して読む (§5)。 |

規則 3 の明文化した例外: 式定数モジュール `_<topic>_thresholds` /
`_<topic>_defaults` (ポリシー §5.1)、`clinosim/modules/output/fhir_r4/builder.py`
または `audit.py` が import する `_bb_*` バンドルビルダー、
`clinosim/modules/_shared.py` (その中の `_` で始まる名前は非公開のまま)。

ラチェットテスト (`tests/unit/repo/test_module_boundaries.py`、計数は
`tests/unit/module_boundaries.py`) は、各規則の合計を
`tests/unit/module_boundaries_baseline.json` に記録した合計に保つ。import した
名前 1 つ (相対 import は絶対名に解決する) とパス式 1 つをそれぞれ 1 件と数え、
ファイル単独では所有者を解決できないパスも数える。記録はコード/データのラチェットと
同じ改名・移動に強い形式である: 増えれば失敗し、減ればベースラインを編集せずに
通り、ファイルの移動・改名は増加ではない。新しい内容キーはテスト出力に報告される。
機能の変更でベースラインを編集しない。記録した合計は
`python -m tests.unit.module_boundaries --write` で下げる (合計は上げられない)。
`python -m tests.unit.module_boundaries --clusters 10` は、合計と、規則ごとに
件数の多い `<import 元パッケージ> -> <対象>` のまとまり上位 10 件を表示する。

6 つの合計はすべて 0 で、テストがそれを検証する。新しい違反はベースラインに
記録せず、取り除く (所有モジュールの公開 API を import する、ロジックを所有
モジュールへ移す、データを所有モジュールのアクセサ経由で読む)。

## 3. 決定性(AD-16 / AD-74)— 絶対規則

**規範仕様:** [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md) が生成器の生成元・シード導出・結果を変える変更の報告・時計の規則とそのガードを定める。決定性とは同じオプションなら同じデータになることで、変更が他の出力を動かしてよく、その PR にどの出力が動いたかを書く。以下は要約。

- `random` と `numpy.random.default_rng` 禁止。生成器は必ず `clinosim.determinism.default_rng(seed)` で作り、
  seed は `clinosim/seeding.py` で導出する(`derive_sub_seed(master_seed, module_offset, key)` +
  `ENRICHER_SEED_OFFSETS` への登録。新しいオフセットは ASCII 2 文字の 16 ビット hex 値で、古い 10 進の 2 つは
  そのまま残す)。新しい乱数はスコープにある生成器 (集団・人物・入院の
  乱数列) から引く。機能ごとの名前付きシード関数は足さない (残っているものは 1 人・1 入院に 1 つの値を
  与えるもので、決定性 spec に一覧がある)。call site でシードをハッシュしない。
- 複数の層が ID だけから再計算する値 (FHIR 出力・ナラティブ) は `clinosim.determinism` のストリーム非消費の
  `sha_quantile` / `select_sha_bernoulli` / `sha_normal` / `sha_weighted_choice` を使い、`hashlib.sha256` の式を
  inline で書かない。他の出力を動かさないための手段ではない。
- **`datetime.now()` / `date.today()` を生成経路に書かない**。時計を読んでよいファイルは
  `tests/unit/docs/test_determinism_spec_guards.py` に固定されており、増やすのは禁止。narrative の `generated_at` は
  文書自身の時刻 (`NarrativePass._document_timestamp`)。
- **`@lru_cache` 済み loader の戻り値は shared instance — mutate 絶対禁止**
  (`load_disease_protocol` / `load_encounter_condition` / `load_healthcare_config` /
  `load_hospital_operations` / ほか全 cached loader)。
- enricher の実行順序(stage + order)を変えない。新 enricher は
  `simulator/enrichers.py:register_builtin_enrichers` に登録。
- `NarrativePass` の walk 順序((doc_type, language)→ sorted patients)は
  prompt-cache 最適化のため**変更禁止**。

## 4. Canonical single-source helpers(再実装・inline 化 絶対禁止)

同じロジックが 2 箇所以上 = 違反。共通ヘルパーはパスと governing spec 付きで
[`shared-helpers-catalog.ja.md`](shared-helpers-catalog.ja.md) に一覧がある。小さな処理を書く前に必ず引く。
特に誤りやすい規則:

| 関心事 | 規則 |
| --- | --- |
| 国判定 | `is_jp(country)` / `is_us(country)`(`clinosim/countries/__init__.py`)は国ごとの規則にだけ使う。`country == "JP"` 等の手書き比較禁止。表示言語は `lang_for(country)` で決め、`is_jp` では決めない |
| 国→コード体系 | `system_key_for(kind, country)` / `drug_system_key(code, country)`(`clinosim.codes`)。jlac10/loinc や yj/rxnorm の inline 分岐禁止 |
| system URI | `get_system_uri(key)`(`clinosim.codes`)。コード体系 URI の hardcode 禁止。複数ファイルで使う profile / identifier URI はモジュールレベル定数 1 つにする |
| code→display | `display(system, code, lang) or <明示的な fallback>`(`clinosim.codes`)、FHIR の coding は `dual_slot_concept` / `system_coding`。`lookup(...)` は旧 API で新規コードでは使わない。display 文字列の hardcode 禁止 |
| dict/dataclass 双対 read | `get_attr_or_key`(`modules/_shared.py`)。`isinstance(x, dict)` 分岐やローカル `_get` の新設禁止 (ガード: `tests/unit/repo/test_field_and_timestamp_readers_canonical.py`)。**cache key・比較・分岐などデータを読む全経路に適用**(dict に `getattr` を使い cohort 全体が同一 cache entry を共有した前例) |
| dict/dataclass 双対 write | `set_attr_or_key(obj, name, value)` / `get_or_create_container(obj, name, factory)` |
| ハッシュ抽選とシード | `clinosim.determinism.sha_*`(ストリーム非消費)またはスコープにある生成器。call site で `hashlib.sha256` + `int.from_bytes` を書かない。`clinosim/seeding.py` に残る名前付きシード関数は[決定性仕様](determinism-and-rng-spec.ja.md) §3 に列挙されており、新たに足さない(§3) |
| 年齢帯 | 年齢帯キーの YAML 表を `clinosim.age_bands` で引く。`if age < 18` 等の境界 hardcode 禁止 |
| 確率ベクトル | YAML 由来の全 `rng.choice(p=)` に `normalize_probabilities(p, fallback="raise")` |
| scenario/medication flags | `scenario_flags_from_protocol` + `medication_flags_from_context` を **merge して `**flags` 渡し**。named-arg 追加禁止(1 か所でしか読まれない flag は他の経路で無効になる) |
| 重症度 | `sample_severity` / `sample_severity_category` / `category_from_score`(`disease/severity.py`、AD-67)。疾患 YAML `severity.distribution × modifiers` が唯一の源。0.3/0.7 境界の hardcode 禁止(`SEVERITY_SCORE_RANGES` が唯一定義) |
| JP Core / JP-CLINS profile URI | spec の `StructureDefinition-*.json` の `fixedUri` を引用し、**推測しない**。モジュールレベル定数として定義し unit test で pin する(`tests/unit/output/test_fhir_jp_core_p14_slices.py` が手本)。推測 URI は validator に slice を無視させる。JP-eCheckup / SS-MIX2 の URI も同じ |
| locale 表示テーブル | `locale/loaders/` の cached loaders(`locale/loader.py` が re-export)。Layer 4 での raw YAML open 禁止 |

新しい共通処理が 2 module に必要になったら `_shared.py` か owner module に 1 箇所定義し
双方 import し、カタログに追加する。**第三の消費者が現れても import、再定義しない。**

## 5. Loader / reference data 規約

- Path 定数正規形: `_HERE = Path(__file__).resolve().parent` / `_REF_DIR = _HERE /
  "reference_data"` / `_LOCALE = _HERE.parents[1] / "locale"`。fragile な
  `.parent.parent.parent` 禁止。他 module の reference_data への直接 path 禁止
  (owner module に accessor を作る。例: `observation.microbiology.antibiotic_loinc_lookup`)。
- キャッシュ([`naming-spec.ja.md`](naming-spec.ja.md) §2): 引数のない loader は `@cache`、引数のある loader は `@lru_cache(maxsize=N)` とし、N は異なる引数の数以上にする(`(country)` → 2)。引数のない関数に付いた既存の `@lru_cache(maxsize=1)` は名称のラチェットが数えている。hand-rolled sentinel cache 禁止。
- **import/load 時 fail-loud validation 必須**: モジュール参照 YAML はすべて
  `load_validated_yaml(path, Model)` で読む(または load 時に Pydantic モデルで検証する)。外部 ID(SNOMED/LOINC/ICD/
  drug key)・確率重み・enum 値(`generation_frequency` / `stage2_strategy` 等)を参照する
  YAML は、canonical 集合との照合で未知キー・矛盾を **load 時に raise**。
  `dict.get()` の silent fall-through 禁止。
- aggregate loader(glob して全件 load)は **owner module に置く**(simulator 側から
  他 module の dir を glob しない)。
- **YAML-loaded Pydantic model は `extra="forbid"`**(AD-69)。`DiseaseProtocol` /
  `PatientProfile` は導入済。新しい top-level YAML キーは **model field を足してから**追加
  (足さないと load で raise = author-time silent-drop 防御)。`forbid` は `dict[str, Any]` field の内側の
  キーには届かない。そこは `disease/protocol_blocks.py` のモデルと
  `tests/unit/modules/disease/test_disease_yaml_key_coverage.py` のキー許可リストが守るので、新しいネスト
  キーは先にそこへ入れる。
- **FHIR completeness 3 不変則**(AD-67/68/69、`data-model-and-completeness-conventions.md`):
  ①**C1** 読まれない YAML キーを ship しない(forbid + 消費配線)②**C2** 生成した要素は必ず
  下流消費者を持つ — 特に **graded-stage 疾患(`_generate_stage`)は必ず `STAGE_SEVERITY` に
  entry を持つ**(`test_completeness_invariants.py` が強制)
  ③**C3** 急性疾患は `course_archetypes` + `complications` を author(fallback は感染チューニング
  で外傷/循環器に不整合)。regression ガード = `tests/unit/output/test_completeness_invariants.py`。

## 6. codes / locale / 多言語

**規範仕様:** [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) が YAML の書き方・解決関数・多言語対応・フォールバック規則を定める。コードに関わる変更はすべてこれに従う。以下は要約。

- `codes/data/*.yaml` は **`en` 必須**、出典は authoritative(CMS/NLM/WHO/JSLM/MHLW)。
  **コードの捏造絶対禁止** — 新 code は NLM API / WHO browser で検証してから登録。
- 診断コード追加時は「Diagnosis code coverage」手順(AGENTS.md)に従い
  `pytest tests/unit/codes/test_diagnosis_code_coverage.py` green を確認。
- **JP 出力は全 display/text/name が日本語、US 出力は日本語文字 0**(既知の例外 =
  `KNOWN_JA_ONLY_FALLBACK_SECTIONS`。勝手に拡げない)。緊急番号等の locale 依存表現に注意
  (実例: en テキストに「Call 119」が混入 → guard test あり)。
- Condition/Procedure 等は dual coding(local primary + interop)。数値 Observation は
  referenceRange + interpretation を両方 emit し出力時に再計算。

## 6.5 共通ロジック所在マップ(4 横断ロジック)

誰でも「◯◯のロジックはどこで、どの入口で書くか」を即引くための一覧。各ロジックは
**単一の canonical 入口**を持ち、call-site で再実装しない(§4 の原則の適用)。

| 横断ロジック | canonical 入口(owner) | 規約 / データ源 |
| --- | --- | --- |
| **データ参照**(YAML/参照データの load) | 各 module の `load_X()`(`@lru_cache` + `_HERE/_REF_DIR/_LOCALE` path 定数 + `load_validated_yaml` による load 時の Pydantic モデル検証)。他 module の reference_data は owner の accessor 経由(§5) | Layer 1 = `modules/*/reference_data/`・`locale/`・`config/`。cached loader の戻り値は shared read-only(mutate 禁止) |
| **データ生成**(乱数・生理・重症度) | 乱数 = スコープにある生成器、または `derive_sub_seed` + `ENRICHER_SEED_OFFSETS` で seed した `determinism.default_rng`(名前付きシード関数は新設しない)、複数の層が再計算する ID 由来の値 = `determinism.sha_*`。重症度 = `disease.severity.sample_severity`。course = `clinical_course.sample_archetype`。生理 = `physiology.engine`(initialize_state / derive_lab_values) | 全乱数 seed 由来で決定的(AD-16)。臨床値は疾患/検査 YAML 駆動、Python にハードコードしない。`rng.choice(p=)` は `normalize_probabilities(p, fallback="raise")` 経由 |
| **コードマッピング**(内部名→標準コード→表示) | 内部名→標準コード = `locale/<country>/code_mapping_*.yaml`。国→コード体系 = `system_key_for(kind, country)`。code→display = `display(system, code, lang) or <fallback>`。system URI = `get_system_uri(key)` | `codes/data/*.yaml`(EN 必須、国際標準、locale 非依存)。display 文字列・URI・コードの hardcode/捏造禁止。CIF は code のみ(AD-30) |
| **多言語対応**(i18n) | 国判定 = `is_jp`/`is_us`、表示言語 = `countries.lang_for(country)`。表示解決は [コードマッピングと多言語化の仕様](code-mapping-and-localization-spec.ja.md) に従う: コードは `display(...)`、FHIR の coding は `dual_slot_concept` / `system_coding`、語彙は `vocab_display` | 変換は language-neutral(AD-44):enrichment は英語構造化データを産み、LLM が翻訳。**JP 出力は全 display 日本語 / US 出力は日本語 0**(audit の jp_language 軸が強制) |

これらが「統一されているか」の判定は `data-model-and-completeness-conventions.md`(重症度)+ 本書 §4
(canonical helpers)+ audit の silent_no_op 軸。実装の end-to-end 像は
`data-generation-walkthrough.md`。

## 7. Narrative 層(Stage 2)規約

- Generator 契約 = `NarrativeGenerator` Protocol(`types/document.py`)。
  `NarrativePass` へは **constructor 注入**(hardcode 禁止)。
- LLM 経路: `LLMNarrativeGenerator` → `apply_replacement_strategy` →
  `LLMService.complete_prompt()`。fallback は generator の責務(complete_prompt は raise)。
- **prompt は `llm_service/prompts/{en,ja}/*.yaml` のみ**(AD-40)。Python 内での
  prompt 文字列組立て禁止。
- `DocumentTypeSpec` は YAML(`document_type_specs.yaml`)+ registry validation
  (frequency / stage2_strategy / llm_enabled_sections ⊆ composition_sections)。
- **partial version guard**: `--patient-filter` 実行は current を default で更新しない・
  既存 version への上書きは `--merge-into-version` opt-in。`regenerate-goldens` に
  filter を渡すことは永久に禁止。
- 実 LLM 出力の gate は `check-narratives`(semantic check 5 軸)。byte-diff は
  template / mock にのみ適用。

## 8. Golden / テスト / 検証 gate

- テストスイートは marker が網羅的でないためパスで選ぶ:
  `pytest tests/unit` / `pytest tests/integration` / `pytest tests/e2e`
  (CI は `test_alpha_golden.py` と `test_identity_jp.py` を実行)/
  `pytest tests/invariants` /
  `pytest tests/regression -m regression`(opt-in、全 canonical
  profile の narrative golden byte-diff、template + llm-mock)。
- **ラチェットと gate。** 以下はいずれも現在の状態を固定し、悪化させる変更を失敗させる。
  機能変更の中で baseline を書き換えて通すことはしない。baseline の合計値を下げるのは
  maintainer か夜間ジョブだけで、下表のコマンドを使う。ツールは合計値を増やす更新を拒否する。

  | gate | テスト / ジョブ | 下げるコマンド |
  |---|---|---|
  | コードとデータの分離(§1) | `tests/unit/repo/test_code_data_separation_3137.py` | `python -m tests.unit.code_data_separation --write` |
  | モジュール境界(§2.1) | `tests/unit/repo/test_module_boundaries.py` | `python -m tests.unit.module_boundaries --write` |
  | 型の緩いモデルフィールド(`Any`、素の `dict` / `list`、`object`) | `tests/unit/repo/test_loose_fields.py` | `python -m tests.unit.loose_fields --write` |
  | テスト配置(`tests/unit/test_*.py` の平置きを新設しない。患者はローカルの `_patient()` ではなく `patient_factory` fixture で作る) | `tests/unit/docs/test_test_layout_guard.py` | `python -m tests.unit.layout_ratchet --write` |
  | シナリオ corpus と US・JP cohort 上の record invariants | `pytest tests/invariants`、CI ジョブ `Record invariants`(必須) | `python -m tests.invariants --write`(新しい rule を現在の件数で受け入れるときは `--enter <rule>`) |
  | リファクタリングが出力を変えない証明 | `scripts/refactor-diff.sh <base> <head>`、`refactoring` ラベルの PR で走る CI ジョブ `Refactoring diff` | ラチェットではない: 出力が同一であること |

- **CIF schema version。** `CIF_SCHEMA_VERSION`(`clinosim/types/output.py`、`cif/metadata.json` に書き出す)は、
  CIF がどの形のレコードを持つかを読み手に伝える。`CIFMetadata` または `CIFPatientRecord` に最上位フィールドを
  追加するときは、記録済みのフィールド集合に 1 行足し、version は上げない。削除・改名のときは version を上げて
  新しい項目を足す(`tests/unit/output/test_cif_schema_shape_4596.py` は判断するまで失敗する)。どちらかを
  `CHANGELOG.md` に書く。`cif/metadata.json` を読むコードは、このフィールドが無いデータセットと、未知のキーが
  あるデータセットでも動き続けなければならない。
- **AD-66 Rule 1**: profile YAML か生成ロジックを変えたら `regenerate-goldens` +
  **YAML と golden を同一 commit**。golden は 1 document 1 ファイル
  (`tests/fixtures/patient_profiles/<profile>/<variant>/<document_id>.json`、
  Issue #3982): PR が書き換えるのは動かした document だけで、衝突するのは同じ
  document を動かした場合だけ。衝突は JSON を手で merge せず、rebase 後に
  `regenerate-goldens --profile <p> [--provider mock]` で再生成して解消する。
- **AD-66 Rule 2 + 臨床内容レビュー**: golden diff は「期待した種類の変化か」の categorize
  だけでなく**中身の臨床妥当性まで読む**(実例: 死亡退院患者に ICU 昇圧剤 drip が
  退院処方として golden に焼き込まれていた)。
- **byte-diff の使い分け**: refactor PR = byte-identical 必須(FHIR NDJSON + narratives の
  sha256 比較。CIF structural は既知 wall-clock 2 フィールドのみ許容)。new-feature PR =
  byte-diff intentionally broken、gate は audit + goldens + 実出力検証。
- **実出力 grep を verification に含める**: wiring/context 変更は下流 renderer の実出力を
  実 cohort で grep(破綻文・placeholder 残骸・locale 混入の検出)。test green だけでは不十分。
- `clinosim audit run -d <cohort>`(AD-60 4 軸)= 新機能 PR の一次 gate。

## 9. Silent-no-op 防御チェックリスト

新機能・修正が「実際に発火している」ことを構造的に証明する:

1. **canonical constants** を単一定義し writer/reader 双方が import(ID prefix、URI、
   `HAI_TYPES` 等)。
2. **import/load 時 cross-validation** で typo・欠落を fail-loud に。
3. audit `lift_firing_proof` に equality_checks(発火証明)を追加。
4. **"fired" counter / 観測可能性**: fallback や skip は counter + manifest/stderr で可視化
  (例: `generator_fallback_docs`、eligible>0 かつ fired=0 で WARN)。
5. **aspirational scaffold 禁止**: 登録したが未消費のコード(seed offset、config field、
   strategy 値)は **wire するか削除**。「後で使う」で ship しない。
6. 覚えておく前例: 1 か所でしか読まれない flag / YAML キーの大文字小文字不一致で機能全体が
   無音で無効化 / dict に `getattr` して cache key が 1 つに退化 / golden に臨床誤りが焼き込み
   (英語文中の「Call 119」、退院処方に ICU の drip)/ 古い TODO を実測せず着手。

## 10. FHIR builder(Layer 4)の要点

詳細 = [`fhir-data-generation-logic.md`](fhir-data-generation-logic.ja.md)。最低限:
CIF は read-only / display・URI・ID prefix は canonical source から / builder 登録は
registry 経由 / dict+dataclass 両 path のテスト必須 / reference integrity(dangling 禁止)。

---

## 読む順序(新規参加の実装者向け)

1. 本書(規則)と [`shared-helpers-catalog.ja.md`](shared-helpers-catalog.ja.md)(ヘルパーの所在)
2. [`README.ja.md`](README.ja.md)(読了パス)→ `MODULES.md`(全体地図)
3. 変更するドメインの binding spec(冒頭の表)
4. `docs/CONTRIBUTING-modules.ja.md`(モジュール HOW-TO)
5. FHIR builder を書くときは `fhir-data-generation-logic.ja.md`、Stage 2 narrative を触るときは `clinosim/modules/output/SPEC.md`
6. 未着手の作業は GitHub Issues board(`docs/roadmap.ja.md` 参照)

English counterpart: [`implementation-rules.md`](implementation-rules.md).
