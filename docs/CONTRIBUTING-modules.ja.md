# コントリビューターガイド: モジュール/プラグインの追加

このドキュメントは、新しいコントリビューターが clinosim に **モジュール/プラグインを追加し、データを生成し、どのデータ/コードを使うかを正しく選択する** ための実践 playbook です。アーキテクチャ原則 (ADR) は `DESIGN.md`、規約の総覧は `AGENTS.md` を参照してください。本書はそれらと重複せず、**HOW-TO** に集中します。

> **本書は CIF 生成 layer(Layers 1-3 = 参照 YAML、loader、CIF generation module)が中心** です。**FHIR builder layer(Layer 4 = `fhir_r4/<domain>/*.py`)を追加・拡張する場合は** [`docs/design-guides/fhir-data-generation-logic.md`](design-guides/fhir-data-generation-logic.ja.md) を参照してください(BundleContext / display() / 多言語 display / identifier system 規約 / register_bundle_builder)。

> **新規モジュール作成時**: [`.github/TEMPLATE_MODULE_README.md`](../.github/TEMPLATE_MODULE_README.md) をコピーして開始。全 41 module(counting rule: `clinosim/modules/` 配下の package 数。`_shared.py` 等の非 package ファイルは含まない)の俯瞰は [`MODULES.md`](../MODULES.ja.md) を参照。PR 検証手段の選び方は本書の「PR 検証ガイド: byte-diff vs 3-axis DQR」セクション参照。読む順序の全体像は [`docs/design-guides/README.md`](design-guides/README.ja.md) を参照。

実コードの正本パス:
- Enricher registry: `clinosim/simulator/enrichers.py`
- Output adapter registry: `clinosim/modules/output/adapter.py`
- FHIR bundle builder registry: `clinosim/modules/output/fhir_r4/builder.py`
- 共有型: `clinosim/types/`
- コードシステム: `clinosim/codes/`
- locale データ: `clinosim/locale/`

## 最初に読む ADR(curated、全文は `docs/architecture/`)

ADR (AD-1 〜 AD-74) は [`docs/architecture/`](architecture/README.ja.md) 配下にある — 要約表は `design-principles.md` と `architecture-notes.md`、ADR ごとの本文 section は `adr-history.md` (`DESIGN.md` はそれらへの landing pointer)。新規 module 著者が最初に把握すべきは以下の 9 つ:

| ADR | 一言サマリ |
| --- | --- |
| AD-16 | 決定論: 同 seed + 同 config = byte-identical な structural 出力。全乱数は sub-seed 由来の `numpy.random.Generator`(`random.random()` 禁止) |
| AD-17 | CIF が唯一の simulation 出力。format adapter(FHIR/CSV)は CIF だけを読む — simulation 内部に触れない |
| AD-25 | CIF は language-neutral。localization(用語翻訳・単位・整形)は出力時に行う(CIF 生成時の国別データは氏名のみ) |
| AD-30 | Code is the truth: CIF は code のみ保持、display text は出力時に `display()` で解決 |
| AD-55 | データ追加の 3 分類: Base(always-on、core 型拡張)/ opt-in Module / always-on Module(near-essential clinical cascade) |
| AD-56 | 拡張は registry 経由(`register_bundle_builder` / `register_output_adapter` / `register_enricher`)。core dispatch を編集しない |
| AD-59 | per-order lab RNG isolation (AD-74 で置き換え: 検査結果は入院の乱数列から引く) |
| AD-60 | `clinosim audit run` = 新機能 PR の統一 verification gate(structural / clinical / jp_language / silent_no_op の 4 軸) |
| AD-65 | two-pass CIF: structural(Stage 1、immutable)と narrative(Stage 2、versioned)を file-level 分離。canonical spec = [`clinosim/modules/output/SPEC.md`](../clinosim/modules/output/SPEC.md) |

---

## 判断: Base か Module か

新しいデータ/機能を追加するとき、最初に **Base (always-on, core を拡張)** か **opt-in Module (`SimulatorConfig.modules` + `config.module_enabled()` でゲート)** か **always-on Module = near-essential clinical cascade**(AD-55 PR3b-1 supplement、2026-06-25 追加: 上流 `extensions[X]` の存在を前提に clinically coherent な拡張を不可避的に出すモジュール。例 `device`/`hai`/`antibiotic`/`imaging`)を決めます (AD-55)。

**always-on Module 先例 (2026-07-01 時点):**(Tier 1 #3 系列の全体 roadmap = [`docs/design-notes/2026-06-30-tier1-document-and-event-density-master-plan.md`](design-notes/2026-06-30-tier1-document-and-event-density-master-plan.md))
- `device` (PR-A): ICU デバイス配置 (POST_ENCOUNTER order=70)
- `hai` (PR-B): CDC NHSN HAI サンプリング (POST_ENCOUNTER order=80)。`extensions["device"]` の存在を前提。
- `antibiotic` (PR3b-1): HAI 経験的抗菌薬 (POST_ENCOUNTER order=85)。`extensions["hai"]` の存在を前提。
- `imaging` (Tier 1 #2, AD-62): 画像診断メタデータチェーン (POST_ENCOUNTER order=90)。disease YAML の `imaging_orders` が存在する encounter でのみ `extensions["imaging"]` を生成し、ImagingStudy + Endpoint + 放射線科 DR + imaging SR を emit する。upstream extensions に依存しない (device/hai とは独立)。
- `allergy` (Tier 1 #3, AD-63): AllergyIntolerance 8-field SNOMED-coded スキーマ upgrade (POST_POPULATION order=10)。`PersonRecord.allergies: list[Allergy] | None` に 15% prevalence で allergy サンプリングし、`fhir_r4/conditions/allergy_intolerance.py` builder が emit。activator.py inline sampling を置換。
- `document` (Tier 1 #3, AD-63): Stage 1 テンプレート起動の臨床文書 emit (POST_ENCOUNTER order=95)。ClinicalDocument stub を `record.documents` に、ClinicalImpressionRecord を `extensions["clinical_impressions"]` に書き込み、3 FHIR builder (`fhir_r4/documents/documents.py` / `fhir_r4/documents/composition.py` / `fhir_r4/conditions/clinical_impression.py`) が emit。`enabled=lambda c: True`、upstream `extensions["allergy"]` に依存しない(患者アレルギー情報はビルダーが `patient.allergies` を直接参照)。
- `triage` (Tier 1 #3 α-min-2, AD-64): ED encounter の triage level (JTAS/JP・ESI/US) + arrival_mode + acuity_score を sample (POST_ENCOUNTER order=93)。`EncounterRecord.triage_data` に書き込み、`document_enricher` が `ED_TRIAGE_NOTE` (LOINC 54094-8) dispatch に使用。`enabled=lambda c: True`、ED-only (非 ED encounter は no-op early return)。
- `nursing_assignment` (Tier 1 #3 α-min-2, AD-64): 入院/ICU/rehab encounter に primary nurse を assign (POST_ENCOUNTER order=94)。`EncounterRecord.primary_nurse_id` に書き込み、`fhir_r4/encounters/care_team.py` builder が CareTeam.participant[1] に使用。`enabled=lambda c: True`。**注意**: このモジュールは `modules/nursing/` ディレクトリだが POST_ENCOUNTER 担当の nursing_enricher 関数(primary nurse 割当)。同ディレクトリには POST_RECORDS の nursing flowsheet 担当 enricher (NEWS2/GCS/Braden/Morse) も存在する。混同注意。

### 決定チェックリスト

以下にすべて Yes なら **Base**。1 つでも No 寄りなら **opt-in Module**。

1. ほぼすべての EHR で必須のデータか? (例: 入院基本情報、vital、検査結果)
2. 国/テーマに依存せず、ほぼ全 encounter に存在するか?
3. CIF の core 型 (`CIFPatientRecord` / `CIFDataset`) に typed field として常時持たせるべきか?

逆に、以下に当てはまるなら **opt-in Module**:

- 特定テーマ 1 つに閉じている (`health_checkup` = 健診結果, `immunization` = 予防接種)
- 特定国でのみ意味がある (JP 保険番号など) / ユーザーが OFF にしたい可能性がある
- core 型を汚さず `CIFPatientRecord.extensions[<module>]` に書ける

### ゲートの実装 (opt-in の場合)

opt-in module は `Enricher.enabled` で gate します。`config.module_enabled(name, default=...)` を使うのが正しい作法です (AD-56)。

```python
# clinosim/simulator/enrichers.py の register_builtin_enrichers() 内
register_enricher(Enricher(
    name="my_module",
    stage=POST_RECORDS,
    run=run_my_module_enricher,
    order=200,
    enabled=lambda c: c.module_enabled("my_module", default=True),
))
```

> **注意 (EXT-5):** `SimulatorConfig.modules` はプログラムからのみ設定 (CLI フラグなし) され、現在 `module_enabled()` で gate する built-in enricher は `health_checkup` (JP、既定 off) のみです。他の built-in enricher は `enabled=lambda c: True` か国判定です。新規 opt-in module は上記のように `module_enabled` 経由で gate してください。`default=True` を保てば既存 golden は不変です。

### locale 依存の signature 規約

locale 別データ(国別 prevalence、reference range、code mapping 等)をロードする関数は、**`country: str` パラメータを必ず受け取り**、対象外の国では `{}` / `""` 等の no-op 値を早期 return します:

```python
from functools import lru_cache

from clinosim.modules._shared import is_jp

@lru_cache(maxsize=2)
def load_rates(country: str = "JP") -> dict:
    """Load rates for ``country``. Returns {} for unsupported countries."""
    if not is_jp(country):        # 国判定は必ず is_jp() 経由(下記「共有ヘルパ」参照)
        return {}
    with open(_LOCALE / "jp" / "...") as f:
        return yaml.safe_load(f)
```

理由 — モジュールが現状 1 国対応(例: care_level は JP 専用)であっても、signature を統一しておけば将来 US 対応を追加する際に caller の API を変えずに済みます。`_LOCALE / "jp" / ...` のように country 引数なしでハードコードするのは consistency bug です。

`@lru_cache(maxsize=...)` を併用して反復ロードを避ける(他モジュール — immunization / family_history / code_status — もこのパターン)。

---

## モジュールの構造

各モジュールは `clinosim/modules/<name>/` 配下の 1 パッケージで、**他モジュールへの依存は README の Dependencies に明記したものだけ** に限定します。

### 正準レイアウト (canonical layout)

```
clinosim/modules/<name>/
  __init__.py            <- public API のうち使いやすい一部を re-export してよい (任意。「`__init__.py` で public API を明示する」参照)
  engine.py              <- pure-function 群。import してよい他モジュールは ## Dependencies に宣言した module の公開 API のみ
  protocol.py            <- (任意) YAML を Pydantic で validate して load
  reference_data/*.yaml  <- データ駆動の定義 (Pydantic で検証)
  README.md              <- 日本語 + 英語技術用語。## Dependencies を持つ
```

### 共有ヘルパは `clinosim/modules/_shared.py` に集約する

複数 enricher で同じ helper を持つ場合(例: `get_attr_or_key(obj, name, default)` で dict / dataclass 両対応の属性アクセス)、各モジュールに local 定義を書かず **`clinosim/modules/_shared.py`** に置きます。新規モジュールも以下のように import します:

```python
from clinosim.modules._shared import get_attr_or_key as _get
```

`as _get` alias で短い local 名を維持し、call site の可読性も保ちます。新しい cross-module helper を追加する場合は **2 モジュール以上で実需が生じたタイミング**で `_shared.py` に昇格させます(YAGNI — 1 モジュールしか使わないなら local 定義のまま)。

現在 `_shared.py` に集約されている helper(PR-A 2026-06-26 で `normalize_probabilities` 追加、共通ロジック統一 2026-07-02 で `is_jp` / `lang_for` 追加):

- `get_attr_or_key(obj, name, default)` — dict/dataclass 両対応の属性アクセス
- `normalize_probabilities(probs, fallback="uniform") -> np.ndarray` — 確率配列を 1.0 へ正規化(下記「確率サンプリング規約」参照)
- `is_jp(country) -> bool` — **JP 判定の唯一の正準 idiom**(case-insensitive + strip 正規化)
- `countries.lang_for(country) -> str` — **display 言語選択の唯一の正準 idiom**(JP → `"ja"`、その他 → `"en"`)

**国・言語の判定。** 国と出力言語は `is_jp(country)` / `lang_for(country)` でのみ判定し、手書きの比較は書きません。国による分岐でしてよいことは限られています([`implementation-rules.ja.md`](design-guides/implementation-rules.ja.md#グランドデザイン-コードとデータの分離) のグランドデザイン: コードとデータの分離)。

- 国による分岐が決めるのは、**国のプロファイルが必須とする構造を出力するかどうか**(JP Core の `meta.profile`、JP のみのセクションなど)だけです。値を選んではいけません。
- 国で異なる**値**(ラベル・コード・範囲・率・文言)は、locale の YAML またはコード表から、出力言語や国をキーに引きます([`code-mapping-and-localization-spec.ja.md`](design-guides/code-mapping-and-localization-spec.ja.md#5-多言語対応) §5)。
- **国ごとに異なるアルゴリズム**は、YAML で選ぶ名前付きの実装にします。locale のファイルが実装名と係数を持ち、コードはその名前で処理を振り分けます(例: `locale/<cc>/egfr_equation.yaml` の `type: jsn` / `ckd_epi_2021` を `physiology/egfr.py` が読む)。

```python
from clinosim.countries import lang_for
from clinosim.locale.loader import narrative_label
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta

lang = lang_for(ctx.country)                                    # "ja" / "en"
obs = {"code": {"text": narrative_label("fall_risk_level", level, lang)}}  # 値: 多言語の表から
obs.update(profile_meta("Observation", ctx.country))           # JP Core プロファイルが必須とする構造 (国プロファイルで判定)
```

> **アンチパターン:** 手書きの国判定(`country == "JP"` / `country.lower() == "jp"` / `str(country).upper() == "JP"` / `lang = "ja" if country == "JP" else "en"`)— 大文字小文字の違いで JP の判定が黙って外れたことがあり、`is_jp` / `lang_for` が唯一の正規化点です。また、分岐で値を選ぶこと(`label = "転倒リスク高" if is_jp(country) else "High fall risk"`)— 値は多言語の表に置きます。

### パス定数の正規形(PR-A 2026-06-26 で確立)

モジュールが reference_data や locale データを読み込むときの**正規パターン**:

```python
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"        # reference_data/ を持つなら
_LOCALE = _HERE.parents[1] / "locale"      # clinosim/locale/ を参照するなら
```

call site では `_REF_DIR / "X.yaml"` / `_LOCALE / country / "X.yaml"` で path を組み立て、`Path(__file__).parent / ...` の inline を避けます。理由:

- `_HERE` を起点にすると `parents[N]` の `N` が module の深さに依存しないので **fragile な `.parents[2]` 問題**(immunization の旧パターン)が避けられます。
- 命名統一(`_REFERENCE_DATA_DIR` / `_DATA` / `_HAI_REF_DIR` のような揺れを廃止)で grep / refactor が容易。
- データ専用 module variant も同じ`_HERE` + `_REF_DIR` を採用。

### `@lru_cache` の `maxsize` 規約(PR-A 2026-06-26 で確立)

| loader の signature | `maxsize` |
| --- | --- |
| `load_X() -> dict`(no parameter) | `1` |
| `load_X(country: str) -> dict` | `2`(US + JP) |
| `load_X(country: str, language: str)` | `4`(将来の多言語拡張用、現在は未使用) |

`maxsize` は eviction policy にしか効きませんが、**意図を読みやすくする load-bearing な signal** です。`maxsize=4` を country-only loader に付けるとレビュアーが「将来 4 国対応?」と誤解します。

**PR-B1 (2026-06-27) + adversarial fix で完成**: 残存していた hand-rolled cache pattern(`global X; if X is None: ... else return X` を **6 loader**で使用)を撤廃し、全 module の loader が `@lru_cache` 標準。touch 対象は `clinosim/modules/encounter/protocol.py:load_all_encounter_conditions` / `clinosim/simulator/helpers.py:_load_all_disease_protocols` / `clinosim/modules/output/fhir_r4/labs/diagnostic_report.py:load_panel_groups` / `clinosim/modules/output/fhir_r4/lib/common.py` (localization helpers) の `_load_med_terms_ja` + `_load_narrative_display_dict` + `_load_department_display`。新規 module で global mutable `_cache` 変数を導入することは禁止(`test_*` で `load_X.cache_clear()` を使う標準テスト pattern と相反するため)。同 PR で `clinosim/simulator/helpers.py:_load_all_disease_protocols` の `try/except pass` silent skip も削除済(silent-no-op 防御強化、PR #102 silent-no-op 防御 3 層との整合)。**brainstorming Step 1 での sweep grep は `grep -i "cache\ |state\ |memo"` 等の意味フィルタを使わず、`grep -E "^_[A-Za-z_]+: *.+ *= *None"` の generic sentinel pattern を必ず使うこと**(PR-B1 adversarial review 教訓: 意味フィルタが `_drug_names_ja` 等の cache を false-negative)。

**共通ロジック統一 (2026-07-02) で protocol / config loader も `@lru_cache` 化済**: `load_disease_protocol(disease_id)`(maxsize=64)/ `load_encounter_condition(condition_id)`(maxsize=64)/ `load_healthcare_config(country)`(maxsize=2)/ `load_hospital_operations()`(maxsize=1)。

> **必須ルール: cached loader の戻り値は共有 instance — 絶対に mutate しない。** `@lru_cache` 付き loader が返す dict / Pydantic model は全 caller 間で同一 object を共有する(Pydantic model は default で mutable、dict は当然 mutable)。caller が field を書き換えると同 process の他の全 caller に silent に伝播する = PR-90 class の隠れ状態バグ。read-only で扱い、変更が必要なら caller 側で `copy.deepcopy(data)` / `model.model_copy(deep=True)` してから触ること。

### Aggregate loader は owner module に置く(2026-07-02)

他 module の `reference_data/` を glob / 走査する aggregate loader を simulator 等の外部 package に書かない。**reference_data の layout と validation は owner module の責務**(責任分解点)であり、外部 package が path 構造を知っていると layout 変更時に silent break する。

- 正準例: `load_all_disease_protocols()` は `clinosim/modules/disease/protocol.py`(owner)に定義。`clinosim/simulator/helpers.py` は同 lru_cache object を同名で re-export する (旧 `_load_all_disease_protocols` alias は deprecation 期間後に削除済) ので、`.cache_clear()` テスト pattern はそのまま使える。
- 同様に、他 module の YAML を直接 path join で読むのも禁止 — owner module の public accessor を使う(例: `modules/antibiotic` は `microbiology.yaml` を直接読まず `clinosim.modules.observation.microbiology.antibiotic_loinc_lookup()` を import する)。

### 確率サンプリング規約(PR-A 2026-06-26 で確立)

`rng.choice(items, p=weights)` を呼ぶ前に **必ず `normalize_probabilities()` でラップ**します:

```python
from clinosim.modules._shared import normalize_probabilities

probs = normalize_probabilities(weights)   # idempotent on already-normalized arrays
idx = int(rng.choice(len(items), p=probs))
```

理由:`numpy.random.Generator.choice` は `p=` を**自動正規化しません**(sum ≠ 1.0 で `ValueError`)。YAML を手作業で正規化していると、編集ミスで sum が崩れた瞬間に silent regression / runtime crash になります。`normalize_probabilities` は

- すでに正規化済みなら `np.asarray(probs, dtype=float)` と byte-identical(byte-diff invariant 保持)
- 非正規化なら正規化
- sum=0 なら uniform fallback(`fallback="raise"` で `ValueError` も可)
- 負の重みは `ValueError`

の挙動。inline literal(`p=[0.6, 0.4]` 等)は正規化済が自明なので migration 不要です。

### Import 時 cross-validation(canonical-constants gate)

YAML data に外部 ID(SNOMED / LOINC / antibiotic key 等)を埋めるモジュールは、**load 時に canonical 集合へ cross-check** し、未知のキーは `ValueError` で loud-fail します(silent-no-op の構造的防御 — PR-90 教訓)。先例:

- `clinosim/modules/hai/__init__.py:load_hai_antibiogram` — `HAI_TYPES` × `hai_organisms.yaml` SNOMED × `ANTIBIOTIC_LOINC_LOOKUP` の 3-way 検証
- `clinosim/modules/observation/microbiology.py:MicrobiologyConfig` — Pydantic model。`_references_resolve` model validator が organism antibiogram key と disease profile の参照を `antibiotics` / `organisms` / `specimens` section と照合
- `clinosim/modules/antibiotic/audit.py:_validate_nhsn_resistance_bands` — `_NHSN_RESISTANCE_BANDS` の cohort/antibiotic を canonical に対し検証
- `clinosim/modules/hai/engine.py:HaiOrganisms` — Pydantic model (`load_validated_yaml` 経由で load)。`hai_organisms.yaml` を `HAI_TYPES` × SNOMED non-empty × non-negative weight × non-zero-sum で検証
- `clinosim/locale/loaders/demographics.py:_validate_demographics` / `_validate_names` / `_validate_addresses` — `demographics.yaml` の lifestyle_distribution + `names.yaml` の surnames/given_names + `addresses.yaml` の cities を、各 weight の非負 + sum > 0 で検証(本 PR 2026-06-27、4 主要 loader 完備)
- `clinosim/modules/antibiotic/engine.py:_validate_narrow_ladder` — `narrow_ladder.yaml` を **4-way 検証**: `HAI_TYPES` × `hai_antibiogram.yaml` (forward + reverse-coverage) × `ANTIBIOTIC_DRUGS` + 空コンテナ(top-level / drug list)拒否(PR3b-3 + adversarial-2 stage-3、reverse-coverage は新組織追加時の silent-no-op 防御)
- `clinosim/modules/antibiotic/audit.py:_validate_narrow_rate_bands` — `_NARROW_RATE_BANDS` cohort string format (per-hai_type のみ、no slash) + 必須 key + [0, 1] 範囲 + 空 list 拒否(PR3b-3 adversarial-1 / 2、cohort string typo 防御)
- `clinosim/modules/hai/engine.py:HaiRates` — Pydantic model。`per_day_risk ∈ [0, 1]` + `source_device_type ∈ load_devices_config()["devices"]`
- `clinosim/modules/hai/engine.py:HaiCodes` — Pydantic model。`icd10_us_billable` / `icd10_jp_who` / `snomed` を `_registered()` で権威 `codes/data/*.yaml` への exact membership 検証
- `clinosim/modules/hai/engine.py:HaiSpecimens` — Pydantic model。`specimen_snomed` / `test_loinc` を同様に検証
- `clinosim/modules/hai/lab_lift.py:load_hai_lab_lift_config` — 内部の validator が `ramp_peak_days > 0` + lift values ∈ [0, 1] + HAI_TYPES forward-coverage を検証

新規 module で外部 ID 参照 YAML または確率重み YAML を作る場合は同パターンを必須化してください(`load_X` 内で validate — `clinosim.datafiles.load_validated_yaml` に Pydantic model を渡す形を推奨、または `_validate_X(data)` 関数、`fallback="raise"` と組み合わせて後方防御も同時に確保)。**Reverse-coverage**(canonical set ⊆ data set)も忘れずに wire — adv-1 stage-2 sibling sweep で発覚した通り、forward-only validation は新 canonical 追加時の silent-no-op を防げない。

### Per-dimensional cohort filter(PR3b-3 D1+D2, 2026-06-29)

監査 clinical-axis の gate が per-(dim1, dim2, ...) cohort の threshold で calibrate されているが gate filter が dimension を捨てている場合、production scale で threshold の意味が崩壊する(現状は n<30 WARN guard でマスクされる)。例: PR3b-3 D1 は band `clabsi/3092008/cefazolin`(S.aureus only)を `hai_type` only で filter していた = S.aureus + S.epidermidis + E.coli 混在計測。D2 は empty-rate threshold(5%)が NHSN panel-eligible denominator 想定なのに全 HAI cohort denominator で計測 = E.faecalis / C.albicans no-panel が分子・分母 inflate。

**新ルール**: 監査 gate を実装するとき、band cohort key の各 dimension を gate filter が消費しているか確認する。消費していない dimension は cohort key から除くか、その dimension の lookup map を build して filter に組込む。**lookup map は (country, audit-run) 内で 1 回 build して複数 gate で再利用**(D1 R-rate + D2 empty-rate が `_organism_per_encounter` を共有する pattern が precedent)。

- 先例: `clinosim/audit/axes/clinical.py:_organism_per_encounter` — `Observation.ndjson` mb-org-* を 1 pass 走査して `{enc_id: {organism_snomed, ...}}` を build、D1 + D2 で再利用
- 先例: `clinosim/audit/axes/clinical.py:_panel_eligible_organisms` — `load_hai_antibiogram()` keys から panel-eligible set を derive(no-panel は hard-coded list でなく antibiogram 不在で auto-exclude)

### Validator ordering & reverse-staleness(PR3b-3 chain stage-2/3, 2026-06-29)

監査 module の `audit.py` が canonical-constants validator + reverse-coverage validator を定義する場合、以下 3 原則を守ること:

1. **All validators MUST run BEFORE `register_audit_module`**: validator が失敗したときに stale spec が registry に入らないことを保証する。先例: `clinosim/modules/antibiotic/audit.py` の module 末尾で `_validate_narrow_rate_bands` + `_validate_nhsn_resistance_bands` + `_validate_narrow_ladder_at_import` が全て `register_audit_module(...)` 呼び出しの前に invoked。
2. **Forward-coverage + reverse-coverage の対称性**: band 集合が "every (dim1, dim2) in canonical YAML が covered or explicitly exempt" を要求する場合(reverse)、同じ集合に "every canonical HAI_TYPE has at least one band"(forward)も要求する。両方 missing → 新 dimension 追加時の silent-no-op risk。先例 `_validate_narrow_rate_bands`(forward)+ `_validate_nhsn_resistance_bands`(reverse + forward via band)。
3. **Reverse-coverage の staleness check**: exempt list を持つ validator は「exempt 中の entry が現 YAML データに本当に存在するか」も check。dropping an organism from YAML が stale exempt を残す silent risk を防ぐ。先例 `_validate_nhsn_resistance_bands` の `_NHSN_REVERSE_COVERAGE_EXEMPT` staleness ループ。

regression test pattern:`inspect.getsource()` で source 内 `_validate_*()` 呼び出し position が `register_audit_module(` よりも小さいことを assert(`tests/integration/test_antibiotic_audit.py:test_validators_run_before_register_audit_module` precedent)。

### Cross-module canonical URI constants(PR3b-5, 2026-06-29)

FHIR builder と audit reader が共有する canonical URI(system / identifier
URI 等)を hard-coded literal で書かないこと。**writer 側 module(`clinosim/modules/output/fhir_r4/<domain>/*.py`)に module-level 定数として定義 + reader 側がそれを import する pattern**を踏襲。rename 時に reader 側で ImportError が triggered され、silent-no-op skip を防御する(同パターン:`MB_ORG_ID_PREFIX` PR #113 / `ABX_ORDER_ID_PREFIX` PR #114 / `HAI_EVENT_ID_SYSTEM` PR3b-5)。

定数命名規約:
- ID prefix:`<BUILDER_PREFIX>_<RESOURCE>_ID_PREFIX = "..."`(例 `MB_ORG_ID_PREFIX`)
- system URI(canonical):`<DOMAIN>_<CONCEPT>_SYSTEM = "..."`(例 `HAI_EVENT_ID_SYSTEM`)
- 内部 URI には **urn-form** を使用:`urn:clinosim:identifier:<purpose>`(identifier system 用、例 `HAI_EVENT_ID_SYSTEM = "urn:clinosim:identifier:hai-event-id"`)または `urn:clinosim:<resource>:<concept>`(その他 resource 用、例 `fhir_r4/demographics/practitioner.py` の `"urn:clinosim:staff"`)。pr117-adv-1 で http-form と urn-form が両方混在していた状態を urn-form に統一(JP Core / US Core / HL7 IG に登録ない内部 concept のみ urn-form を許容)

contract test pattern:`assert clinical_axis.CONSTANT is mb_builder.CONSTANT`(同一 object identity 確認、import path 一致を pin)。先例 `tests/unit/audit/test_clinical_axis_per_organism.py:test_hai_event_id_system_canonical_constant_shared`。

### データ専用モジュール (variant)

`modules/sdoh/` のように、**reference データ + loader のみ** を持ち、generation / assignment logic を持たないモジュール variant も認められます (PR2 2026-06-24 で確立)。`clinosim/codes/` が同パターンの先例です。

判定基準:
- データは存在するが、generation / assignment は別の場所 (patient activator / FHIR output builder / 他モジュール enricher) で行われる
- 複数の consumer から参照される共通参照データを集約したい
- 将来同テーマのデータ拡張余地が高い

レイアウト:

```
clinosim/modules/<name>/
  __init__.py            <- public API (loader 関数を export)
  engine.py              <- @lru_cache 付き loader のみ (assignment 関数なし OK)
  reference_data/*.yaml  <- データ駆動の定義
  README.md              <- 他モジュールと同型
```

enricher.py は **不要** (post_records enricher の登録なし)。`ENRICHER_SEED_OFFSETS` への登録も **不要** (RNG draw なし)。

### canonical な「pure-function engine」(MOD-13 が手本)

`observation/engine.py` の cross-module import は **1 つだけ** (`order.stop_marker.is_stop_marker`、README に宣言済み) で、physiology 値・RNG・sex / country など呼び出しごとの文脈をすべて関数引数で受け取ります。新規 engine はこれを手本にしてください。

```python
# 良い例: 文脈は引数で受ける。clinosim.modules.* を import しない
def generate_lab_result(lab_name: str, true_value: float,
                        rng: np.random.Generator) -> float | str:
    ...
```

### 型は `clinosim/types/` に置く (engine 内に定義しない)

**共有 runtime 型はモジュール内に定義してはいけません** (AGENTS.md: "All types defined in `clinosim/types/`")。

- `@dataclass` → runtime 型 (例: `clinosim/types/patient.py`, `encounter.py`, `output.py`)
- Pydantic `BaseModel` → YAML-loaded config 型 (AD-18, 例: `clinosim/types/config.py`)

> **既知の負債:** `HospitalState` (facility/hospital_state.py) と `DiseaseProtocol` (disease/protocol.py) はまだ module 内に残っています。**新規型はこの轍を踏まず最初から `clinosim/types/<name>.py` に定義し、その file の `__all__` に公開名を列挙** してください。loader 関数 (`load_disease_protocol` 等) は module 側に残し、型を types から import します。

### YAML は Pydantic で validate する

`disease/protocol.py` が正しい手本です。`DiseaseProtocol(BaseModel)` を `load_disease_protocol()` で `model_validate()` します。

`encounter/protocol.py` も 47 の encounter condition YAML に対して同じパターンに従います (`EncounterConditionProtocol`、validation 失敗は該当ファイル名付きで re-raise)。**新規 YAML protocol は必ず Pydantic でラップ** し、`ConfigDict(extra="forbid")` で YAML の全キーを宣言してください (開いたマップは型付きの `dict[str, X]` フィールドにし、`extra="allow"` は使わない)。bare `except` 禁止。

### `__init__.py` で public API を明示する

module の public API は、その module の先頭 `_` を持たない submodule (`engine.py`, `protocol.py` など) の先頭 `_` を持たない名前で、**module README の `## Public API` に列挙** します。他の module はそれらを submodule から、または `__init__.py` が re-export していればそこから import します。`__init__.py` は使いやすい一部だけを re-export してよく (空のままでもよい)、全面 re-export は必須ではありません (import cycle を避けている遅延 import が eager になるため)。`_` で始まる名前・submodule は module 内部専用です。リポジトリ外のコードは `clinosim.api` だけを使います (唯一の安定した公開面。`tests/unit/api/test_public_api_surface.py`)。

強制しているのは private 名の規則だけです。ある package が別 package の `_` 始まりの module / 名前を import すると `python -m tests.unit.module_boundaries` が失敗します ([モジュール境界](design-guides/implementation-rules.ja.md#21-モジュール境界)の規則 3)。`engine.py` が import してよいのは `## Dependencies` に宣言した module の public API だけ、というのはレビュー規則で、宣言そのものは `tests/unit/docs/test_module_dependencies_declared.py` が検査します。

### README に `## Dependencies` を書く

許可された依存先 (`clinosim/types/`, `clinosim/codes/`, `clinosim/locale/`, README に列挙した他モジュール) を `## Dependencies` (英語見出し、`identity/README.md` に合わせる) で明記します。コードが import する module は、モジュールレベルでも関数内でも、使う名前とともに backtick で (例: `clinosim.modules.order`) すべて載せます。`tests/unit/docs/test_module_dependencies_declared.py` が、英語版・日本語版の README のどちらかに載っていなければ失敗します。他の module を import しない module はその旨 (例: 「他の `clinosim.modules.*` は import しない」) を書きます。edge の一覧は `python -m tests.unit.module_edges` で出せます。

---

## データ生成の作法

### 決定論コントラクト (AD-16 / AD-17)

- **CIF が唯一の simulation 出力** (AD-17)。venue simulator は `return CIFPatientRecord(...)` で record を **返す** だけ。共有コレクションへ直接書いたり output adapter を呼んだりしない (DET-7 が手本: `inpatient.py::_simulate_patient` と ED / 外来の同等関数が return-based)。
- **`random.random()` / stdlib `random` 禁止** (AD-16, DET-8)。必ず引数で渡された `np.random.Generator` を使う。module-level の可変 global state も禁止。
  - **違反例 (DET-4):** `_generate_vitals._prev_diet` のように関数オブジェクト属性へ状態を溜めると、`FORCED-0001` 等の決定論 ID を共有する複数テスト呼び出しで stale 状態を読みます。状態は呼び出しスコープの local 変数に閉じること。

### PR 検証ガイド: byte-diff vs 3-axis DQR

**真の goal**: CIF データを **FHIR R4 + JP Core 準拠** の正確な出力に変換すること + 臨床的整合性 + JP localization 品質。

PR の性質によって適切な検証手段が異なります:

| PR の性質 | 検証手段 | 何を保証するか |
| --- | --- | --- |
| **Pure mechanical refactor** (例: 内部構造整理、helper 共通化、registry 中央化、ファイル分割) | **byte-diff** — master と branch で同 seed/設定で生成した全 NDJSON が sha256 IDENTICAL | refactor 前後で **出力が一切変わっていない** = no-regression gate |
| **新機能 / リアリティ改善** (例: 新 analyte 追加、scenario flag 追加、medication coupling 追加、新疾患追加) | **`clinosim audit run`** — 4 軸 (structural / clinical / jp_language / silent_no_op) を一括検証。Module 著者は `clinosim/modules/<name>/audit.py` に `ModuleAuditSpec` を register する。レポートは `docs/reviews/<date>-<topic>-audit.md` に保存 | **FHIR R4 / JP Core 適合性 + 臨床整合性 + JP language 品質 + silent-no-op gate** (PR-90 class of bug 再発防止) = goal achievement gate |
| **Pure docs update** (例: README 更新、新 doc 作成) | regression check (テスト緑) + manual link review | code 変更がないこと |
| **混合** (refactor + 小さな behavior change) | byte-diff で意図的変化のみあることを確認 + DQR で goal 維持を確認 | 両方 |

**byte-diff は手段、3-axis DQR が真の goal テスト**:

- refactor PR で byte-diff を使うのは「behavior 変えていない」を mechanical に確認する shortcut。output が変わると refactor の主張が嘘になるため。
- 新機能 PR では byte-diff は **完全一致でなくて OK** (意図的に変わる)。3-axis DQR が真のゴール — FHIR/JP Core 規格適合性、臨床的妥当性 (warfarin patient の INR 2-3 等)、JP localization 品質 (display 文字列、JLAC10 ja の権威出典準拠) — を verify する。
- 例: Phase 2a (D-dimer / causes_vte) は新機能なので、9 NDJSON は byte-identical で残り 2 つ (Observation / DR) が意図的に変化。3-axis DQR で PE/DVT/CI 患者の D-dimer が VTE-positive 帯にあるか + JLAC10 2B140 ja JCCLS 公式日本語名であるか等を verify。

#### byte-diff の実施手順

commit 済みの `scripts/engine-fingerprint.sh <label>` が固定の US + JP p=500 cohort (CIF + FHIR R4) を生成し、`TOTAL` 行付きの sha256 一覧を `$OUT_ROOT/<label>/FINGERPRINT.txt` に書き出す (既定 `OUT_ROOT=/tmp/engine-fingerprint`):

```bash
git switch master && scripts/engine-fingerprint.sh master
git switch <branch> && scripts/engine-fingerprint.sh branch
diff /tmp/engine-fingerprint/master/FINGERPRINT.txt \
     /tmp/engine-fingerprint/branch/FINGERPRINT.txt   # 空 = byte-identical
```

より大きい / 設定の異なる cohort では同じ比較を手で行う (JP は `--country JP` で繰り返す):

```bash
clinosim simulate -p 2000 -s 42 --country US --format cif fhir-r4 -o /tmp/<topic>-master/us   # master 上で
clinosim simulate -p 2000 -s 42 --country US --format cif fhir-r4 -o /tmp/<topic>-branch/us   # branch 上で
for d in master branch; do
  (cd /tmp/<topic>-$d/us && find . -name '*.ndjson' | sort | xargs shasum -a 256) > /tmp/<topic>-$d.sha256
done
diff /tmp/<topic>-master.sha256 /tmp/<topic>-branch.sha256   # 空 = byte-identical
```

全 NDJSON が IDENTICAL であること (refactor PR の gate)。`TOTAL` hash か diff 出力を PR description に貼る。

#### 3-axis DQR の実施手順

元の 3-axis DQR は `clinosim audit run` (AD-60) に組み込まれ、silent_no_op 軸が追加されている:

1. 大規模 cohort で生成して cohort-emergent 現象を捕捉 (US p≥10000 + JP p≥5000)。例: `clinosim simulate -p 10000 -s 42 --country US --format cif fhir-r4 -o /tmp/<topic>-us`
2. `clinosim audit run -d /tmp/<topic>-us --report docs/reviews/<date>-<topic>-audit.md` を実行 (JP も同様)。各軸の内容:
   - **構造**: module の `structural_obs_codes` について `referenceRange` + `interpretation` 100% coverage、display≠code、id 重複 0
   - **臨床**: module の `clinical_acceptance` 帯 (例: DKA HCO3 / ACS Troponin / VTE D-dimer / AF chronic INR therapeutic)
   - **JP language**: US 出力への日本語混入 0、JP 出力に英語のみの text なし
   - **silent_no_op**: canonical-constants cross-check + lift-firing proof
3. 全 axes PASS を確認し、レポートを PR と一緒に commit。JP display 文字列の権威出典 (JCCLS-JSLM / MHLW 等) 準拠は引き続き手動で確認する。

### physiology state から導出する

可能な限り、lab/vital は患者の physiology state (true value) から導出します。生成 chain は次に funnel させてください:

```
order → canonical_lab_name → generate_lab_result(canon, true_value, rng) → determine_flag(canon, observed, sex=, country=)
```

疾患・薬剤が特定 lab を lift する場合は `derive_lab_values` の scenario flag(`causes_X`)/ medication flag(`on_warfarin` 等)を使います — flag の一覧・追加手順・J5-pattern 防止の設計は [`SCENARIO_FLAGS.md`](../SCENARIO_FLAGS.ja.md) を参照。

> **注意:** `determine_flag()` には必ず `country=` を渡すこと — locale の reference range (`locale/<country>/reference_range_lab.yaml`) は関数内で読み込まれ、FHIR `Observation.interpretation` と同じ出典になる。fallback baseline lab 値は `observation/engine.py` の単一定数 `BASELINE_LAB_NORMALS` から取り、venue ごとに別定義しない。

### sub-seed 導出ルール (コピーすべき正確なパターン)

決定性が意味するのは 1 つだけで、同じオプション (seed、人口、日付、国、各種ノブ) なら、どのマシンでも同じデータになることです (AD-74、`docs/design-guides/determinism-and-rng-spec.ja.md`)。新しい乱数は、すでにスコープにある生成器 (コホート・人・滞在のいずれかの stream) から引き、生成器は `clinosim.determinism.default_rng` で作ります。機能ごとの seed 関数、`rng_isolated` フラグ、stream の長さを揃えるために引いて捨てる乱数を新たに加えてはいけません。他の患者のデータが変わる変更は許されます。その場合、どの出力がなぜ動いたかを PR に書きます。

残る導出は **enricher の sub-stream** だけです (AD-16。AD-59 の「per-order 隔離」という根拠は AD-74 で置き換わった)。stay の後に動いて 1 つの対象を補う enricher は、master seed から、その対象をキーにして生成器を作るため、共有のカーソルを必要としません。derive 式は `clinosim/seeding.py:derive_sub_seed(master, module_offset, key)` に集約されています。

```python
from clinosim import determinism
from clinosim.seeding import ENRICHER_SEED_OFFSETS, derive_sub_seed

# 患者/encounter ごとに fresh な Generator を作る
rng = determinism.default_rng(
    derive_sub_seed(ctx.master_seed, ENRICHER_SEED_OFFSETS["my_module"], patient_id)
)
```

`key` には patient_id / household_id / encounter_id など **per-entity な一意キー** を必ず混ぜます (DET-3: identity module は integer-only の sub-seed で per-patient keying を欠く既知の不整合)。

**新モジュールのオフセット登録**: モジュール作成時、sub-seed の数値オフセットを **`clinosim/seeding.py:ENRICHER_SEED_OFFSETS`** に登録します。convention は **16-bit hex ASCII (2 文字)** — モジュール名から覚えやすい 2 文字を選ぶ:

```python
ENRICHER_SEED_OFFSETS = {
    "identity":       540_054,    # 例外: legacy decimal (grandfathered)
    "microbiology":   770_077,    # 例外: legacy decimal (grandfathered)
    "immunization":   0x494D,     # "IM"
    "code_status":    0x4353,     # "CS"
    "family_history": 0x4648,     # "FH"
    "care_level":     0x434C,     # "CL"
    "nursing":        0x4E55,     # "NU"
    "device":         0x4445,     # "DE"
    "hai":            0x4841,     # "HA"
    # ... (全リストは clinosim/seeding.py)
}
```

モジュール側はローカル定数を持たず、registry から import します。dict 末尾の `assert len(set(...values())) == len(...)` が重複オフセットを import 時に検出します(誤って既存モジュールの RNG ストリームを汚染するのを構造的に防ぐ)。

### CIF への書き込み: Base か extensions か (decision tree)

判定フロー:

1. **すべての EHR で必須のデータか?**
   - YES → 質問 2 へ
   - NO  → `extensions["module_name"]` (opt-in module data)
2. **将来削除しないコアフィールドか?**
   - YES → 質問 3 へ
   - NO  → `extensions`
3. **複数モジュール / FHIR builder が参照するか?**
   - YES → `CIFPatientRecord` typed field
   - NO  → `extensions`

決定 matrix:

| 軸 | typed field | extensions |
| --- | --- | --- |
| Always-on Base data | ✓ | |
| Opt-in module data | | ✓ |
| 共通 core EHR field | ✓ | |
| Theme-specific | | ✓ |
| 例 | `immunizations` / `family_history` / `code_status` / `care_level` | `nursing` extensions (always-on だが specialized) |
| Persistence | `asdict` で完全シリアライズ | dict、explicit シリアライズ |

**例外明文化 (TYP-4)**: always-on の Base enricher で typed field を使ってよい (例 `nursing_risk_assessments`)。**新規 opt-in module は必ず `extensions[<module>]` を使う**。

> **PR2 教訓 (data-only variant)**: `modules/sdoh/` のような data-only module variant は **データを CIF に書かない** — patient activator が `PatientProfile.smoking_status` 等の既存 field を更新するため、本質的に Base data。新モジュールで CIF 書き込みが不要なら、この判定フローはスキップ。

```python
# opt-in module enricher 内
rec.extensions["my_module"] = [asdict(r) for r in my_records]

# always-on Base enricher 内 (例外: TYP-4)
rec.my_typed_field = [asdict(r) for r in my_records]
```

---

## 拡張点の使い方

**以下の 3 つの registry はいずれも core dispatch を編集せず、登録だけで拡張** します。core を直接編集してはいけません。stay の内部には (AD-72) さらに 2 つの拡張点があり、どちらも `clinosim/modules/clinical_course/` にある単なる list で、関数 1 つと entry 1 つを足せば拡張でき、`clinosim/simulator/` は編集しません: complication action handler (`complication_handlers/__init__.py` の `COMPLICATION_ACTION_HANDLERS`。各要素は `ComplicationActionHandler(kind, order, applies, run)` で `order` 順に走る) と、退院基準 (`discharge_criteria.py` の `DISCHARGE_CRITERIA`。各要素は `DischargeCriterion(name, blocks_release, keeps_at_ceiling)`)。[`recipes/complication.ja.md`](recipes/complication.ja.md) と [`architecture/adr-history.ja.md`](architecture/adr-history.ja.md) の AD-72 を参照。それ以外の stay 内の各 step は、所有 module の固定順の呼び出しのままです。

### A. FHIR リソースを追加する (`register_bundle_builder`, AD-56)

`_build_bundle()` を編集しない。builder は `(ctx: BundleContext) -> list[dict]` の pure 関数で raw resource を返します (Bundle entry でラップしない — `_build_bundle()` が builder の返す resource を一律ラップする)。built-in builder は `clinosim/modules/output/fhir_r4/builder.py` の `_BUNDLE_BUILDERS` に列挙 (リスト順 = emit 順)、`register_bundle_builder()` は外部 builder をその後ろに追加する。

<!-- recipe-test: bundle-builder -->
```python
from clinosim.api import BundleContext, register_bundle_builder

def _bb_my_resource(ctx: BundleContext) -> list[dict]:
    # 保証される ctx field: record, country, patient_id, patient_sex, primary_enc_id。
    # それ以外は export の内部配線で、MINOR リリースで変わりうる。
    if ctx.country != "JP":          # 国 gate は builder 内で行う
        return []
    return [{"resourceType": "Basic", "id": f"my-resource-{ctx.primary_enc_id}", "code": {"text": "my resource"}}]

register_bundle_builder(_bb_my_resource)
```

- リポジトリ外の plug-in は `BundleContext` と `register_bundle_builder` を `clinosim.api` から import し、clinosim の他のものは import しない。以下の built-in builder は in-tree のパスを使う。
- 命名は `_bb_*` prefix で統一 (EXT-6)。`_BUNDLE_BUILDERS` は import 時に assert、`register_bundle_builder()` も prefix を検査する。
- `Resource.id` は型内で globally unique に。encounter-scoped id (`lab-{encounter_id}-...`) を使う (FA-7)。
- **double-wrap 注意 (FA-3):** builder は raw resource dict を返す。builder 内で Bundle `entry` ラッパを作らない。

**Canonical example — `_bb_service_requests` (PR1, 2026-06-29, `fhir_r4/labs/service_request.py`):**

```python
# clinosim/modules/output/fhir_r4/labs/service_request.py (簡略化)
from clinosim.modules.output.fhir_r4.lib.common import BundleContext

def _bb_service_requests(ctx: BundleContext) -> list[dict]:
    """Emit ServiceRequest resources for LAB + IMAGING orders."""
    orders = ctx.record.get("orders", []) or []
    resources: list[dict] = []
    lab_orders = [o for o in orders if _o(o, "order_type") in (OrderType.LAB, "lab")]
    if lab_orders:   # panel 単位: panel instance ごと 1 SR + 単独 order ごと 1 SR
        resources.extend(_build_lab_service_requests(lab_orders, ctx, ...))
    imaging_orders = [o for o in orders if _o(o, "order_type") in (OrderType.IMAGING, "imaging")]
    if imaging_orders:   # 1 Order = 1 SR
        resources.extend(_build_imaging_service_requests(imaging_orders, ctx, ...))
    return resources

# built-in: fhir_r4/builder.py の _BUNDLE_BUILDERS に列挙
```

Key patterns illustrated:
- `ctx.record` is the `CIFPatientRecord` (dict in production JSON path, dataclass in tests).
  Always access fields via `_o(order, "field_name", default)` (`get_attr_or_key` wrapper, see
  `clinosim/modules/_shared.py`) to support both paths — unit tests may pass dataclass
  instances while the production path deserializes to dict.
- Panel grouping logic lives in `clinosim/modules/order/panel_grouping.py` (`load_panel_definitions` / `classify_lab_specs`).
  Never inline a panel-detection if/elif in the builder. [AD-61]
- Both dict-path and dataclass-path MUST be covered by tests: a subprocess integration smoke
  test exercises the production dict path (see `tests/integration/test_servicerequest_chain.py`).

See [`clinosim/modules/output/fhir_r4/labs/service_request.py`](../clinosim/modules/output/fhir_r4/labs/service_request.py) for the full implementation.

### B. 出力フォーマットを追加する (`register_output_adapter`, AD-58)

CLI の `--format` dispatch を編集しない。`OutputAdapter` Protocol (`OutputContext`、`register_output_adapter` とともに `clinosim.api` から import できる) を満たすクラスを `adapters_builtin.py` パターンで登録します。adapter は **CIF + `clinosim.codes` + `clinosim.locale` のみ** に依存できます。

<!-- recipe-test: output-adapter -->
```python
# Protocol: format_id: str / description: str / subdir: str
#   def convert(self, cif_dir: str, out_dir: str, ctx: OutputContext) -> None
import json
from pathlib import Path

from clinosim.api import OutputAdapter, OutputContext, register_output_adapter

class MyFormatAdapter:
    format_id = "my-format"
    description = "My export format"
    subdir = "my_format"

    def convert(self, cif_dir: str, out_dir: str, ctx: OutputContext) -> None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        # cif_dir 配下の CIF ファイルをここで読む。ctx.country を渡す
        (out / "my_format.json").write_text(json.dumps({"country": ctx.country}), encoding="utf-8")

adapter: OutputAdapter = MyFormatAdapter()
register_output_adapter(adapter)
```

builtin は `_ensure_builtins()` が `adapters_builtin` を import して self-register します。新規 builtin はそこに `register_output_adapter(...)` を追加してください。

> **注意:** `ctx.country` を必ず converter まで渡す (builtin の CSV / FHIR adapter と同様)。

### C. post-pass を追加する (Enricher, AD-56)

`run_beta` にインライン化しない。リポジトリ外の plug-in は `Enricher` を `register_enricher` で登録する (すべて `clinosim.api` から import)。built-in は代わりに `register_builtin_enrichers()` (`clinosim/simulator/enrichers.py`) で登録します。

<!-- recipe-test: enricher -->
```python
import numpy as np

from clinosim.api import POST_RECORDS, Enricher, EnricherContext, derive_sub_seed, register_enricher

def run_my_pass(ctx: EnricherContext) -> None:
    for rec in ctx.records:
        # 自前 sub-stream: derive_sub_seed(master_seed, module_offset=0, key)。key に enricher 名を入れる。
        # メイン simulation stream には触れない。
        seed = derive_sub_seed(ctx.master_seed, 0, f"my_module:{rec.patient.patient_id}")
        rng = np.random.default_rng(seed)
        rec.extensions["my_module"] = {"draw": float(rng.random())}

register_enricher(Enricher(
    name="my_module",
    stage=POST_RECORDS,                 # or POST_POPULATION / POST_ENCOUNTER
    run=run_my_pass,
    order=300,                          # 昇順実行。order は固定 = 決定論
    enabled=lambda c: c.module_enabled("my_module", default=True),   # c は SimulatorConfig
))
```

enricher が従う契約:

- `EnricherContext` の field: `config` (`SimulatorConfig`)、`master_seed`、`records` (`CIFPatientRecord` のリスト) は MINOR リリース間で保証される。`population` (`POST_POPULATION` のみ。使ってよいのは `persons` と `get_person` だけ) と `roster` は内部詳細で保証されない。
- RNG (AD-16): enricher は `ctx.master_seed` から自前の sub-stream を導出し、メイン simulation stream には触れない。in-tree の enricher は `ENRICHER_SEED_OFFSETS` (`clinosim/seeding.py`) の offset を使うが、この表はリポジトリ外の plug-in からは拡張できない。plug-in は `derive_sub_seed(ctx.master_seed, 0, f"<enricher 名>:<安定した id>")` を呼ぶ。in-tree の stream と衝突するのは SHA-256 が偶然一致する場合のみ。式は固定なので plug-in の stream はリリースをまたいで再現できる。
- `enabled` は `SimulatorConfig` を受け取り bool を返す callable。built-in は `c.module_enabled("name", default=...)` を使う。

- stage は `POST_POPULATION` (population 生成後/simulation 前、`ctx.population` を mutate)、`POST_ENCOUNTER` (encounter simulator 内で各 encounter の daily loop 直後、`ctx.records` はその 1 件の partial record のみ)、または `POST_RECORDS` (全 record 生成後、`ctx.records` を読み/extend)。
- registry は name をキーとする (後勝ち、警告あり)。stage 内は `(order, name)` 順で実行 = 決定論を支配します。

---

## 何のデータ/コードを使うか

### codes と locale の分離

- **`clinosim/codes/`** = 国際標準コードシステム (locale 非依存, EN-first)。`icd-10-cm.yaml`, `icd-10.yaml`, `loinc.yaml`, `rxnorm.yaml`, `yj.yaml`, `cpt.yaml`, `k-codes.yaml`, `cvx.yaml` 等。
- **`clinosim/locale/`** = 国/文化依存データのみ (氏名, 住所, reference range, `code_mapping_*`)。terminology は codes/ へ移行済み (CODES-2)。**locale に display text を置かない。**

### display は `display()` で解決する (AD-30)

CIF は **コードのみ** 保持。display は出力時に解決します。

```python
from clinosim.codes import display
name = display("icd-10-cm", "I50.9", lang) or "<明示的な fallback>"  # 見つからなければ None
```

`display()` は要求言語、次に英語のテキストを返し、コードが未登録なら `None` を返す。code 自身を返すことはなく、fallback は呼び出し側が選ぶ (code-mapping spec §4.1、§6.2、§9)。`lookup()` は見つからないと `""` を返し、新規コードでは使わない。

> **アンチパターン:** 手書きの display dict (code → name) を新設しない。code を display としてそのまま出さない。名称は出力時に `display(system, code, lang)` と明示的な fallback で解決する ([`code-mapping-and-localization-spec.ja.md`](design-guides/code-mapping-and-localization-spec.ja.md) §4.1、§9 を参照)。

### URI は `get_system_uri()` で解決する

```python
from clinosim.codes import get_system_uri
uri = get_system_uri("snomed-ct")  # FHIR system URI を文字列リテラルで書かない
```

> **アンチパターン (URI-1, CODES-4, FA-2):** SNOMED/LOINC/UCUM/HL7 URI を生文字列で埋め込まない。新規キーは `codes/loader.py` の `_BUILTIN_URIS` に正準 HL7 URI を登録してから `get_system_uri()` を使う。

### 国→コード体系の選択は `system_key_for()`(2026-07-02)

「JP は JLAC10 / ICD-10 (WHO) / YJ / K-codes、それ以外は LOINC / ICD-10-CM / RxNorm / CPT」という国→code system 選択は、必ず `clinosim.codes.system_key_for(kind, country)` を使います(single source of truth):

```python
from clinosim.codes import system_key_for

system = system_key_for("lab", country)        # JP → "jlac10", 他 → "loinc"
system = system_key_for("diagnosis", country)  # JP → "icd-10", 他 → "icd-10-cm"
system = system_key_for("drug", country)       # JP → "yj",     他 → "rxnorm"
system = system_key_for("procedure", country)  # JP → "k-codes", 他 → "cpt"
```

- `kind` は `"lab"` / `"diagnosis"` / `"drug"` / `"procedure"` の 4 種。未知の kind は `KeyError` で fail-loud(silent fallback しない)。
- `country` は case-insensitive(内部で JP 判定を正規化)。

> **アンチパターン:** `"jlac10" if country == "JP" else "loinc"` のような inline 分岐を builder / simulator の call site に書かない。共通ロジック統一前は同じ選択が複数箇所に inline され、新 code system 追加時に一部 call site だけ更新漏れする J5-pattern risk があった。

### internal-name → 標準コードは `code_mapping`

内部テスト名 (`"WBC"`) → 標準コードは `locale/<country>/code_mapping_*.yaml` で解決します (`load_code_mapping()`)。YAML を直 `yaml.safe_load` せず canonical loader を通すこと (LOC-1)。

### locale の shared データも canonical loader を通す(2026-07-02 拡充)

`clinosim/locale/loader.py` には shared locale データの cached loader が揃っています。**canonical loader が存在する YAML を module 内 / FHIR builder 内で raw `yaml.safe_load` するのは禁止**(共通ロジック統一 2026-07-02 で `fhir_r4/lib/common.py` (localization helpers) と `patient/activator.py` の inline 読み込みを全て loader 経由に移行済):

- `load_med_terms_ja()` — JP 薬剤用語テーブル(categories + terms、YAML 順序保持 = 置換 order-sensitive)
- `load_narrative_display_dict()` — 英→日 薬剤名 mapping(key は lowercase 正規化済)
- `load_department_display()` — 診療科 display テーブル(`{key: {en, ja}}`)
- `load_chronic_medications()` — 慢性疾患→常用薬(patient activator が消費)

いずれも `@lru_cache(maxsize=1)` — 戻り値は共有 instance なので mutate 禁止(上記「`@lru_cache` の `maxsize` 規約」の必須ルール参照)。新しい shared locale YAML を追加する場合も同様に `locale/loader.py` に cached loader を定義し、consumer はそれを import します。

### 権威出典 / English-first / コード coverage

- **権威出典のみ:** CMS (ICD-10-CM), NLM (RxNorm, ICD-10-CM API `clinicaltables.nlm.nih.gov/api/icd10cm`), WHO (ICD-10, `icd.who.int/browse10`), Regenstrief (LOINC), AMA (CPT), JCCLS/JSLM (JLAC10), MHLW (YJ, K codes)。**コードを fabricate しない** (CODES-7: RxNorm CUI 18631 を 2 薬で共有した fabricated display が実例)。
- **English-first:** `codes/data/*.yaml` の全エントリに `en` 必須、他言語 (`ja` 等) は任意 (CODES-1)。
- **emittable な診断コードは全て登録:** disease の `icd_codes` (primary + variants)、encounter の `icd10_code`、`builtin_differentials.yaml` の `differentials[*].icd` + `diagnosis_progression`、および慢性疾患コード全般 (locale の `chronic_prevalence` / `comorbidity_correlations`、longitudinal onset event の `emits_icd`、disease の `sequela_code` / `implied_chronic_codes`、unknown condition / HAI のルール表)。US billable は `icd-10-cm.yaml`、非 billable は `locale/us/code_mapping_diagnosis.yaml` で billable leaf へ。JP は WHO 3-4 桁を `icd-10.yaml` に (CM 粒度は `locale/jp/code_mapping_diagnosis.yaml` で WHO 親へ畳む)。追加後は必ず:

```bash
pytest tests/unit/codes/test_diagnosis_code_coverage.py
```

> RxNorm・YJ・CPT・K コードには `tests/unit/codes/` に専用のテストがあります: `test_rxnorm_codes_name_their_drug.py` (出荷する全 RxCUI が有効で、その薬剤名を指すことを RxNav snapshot で検査)、`test_jp_yj_codes_3013.py` と `test_jp_yj_class_codes_name_their_drug.py` (YJ コードを MHLW 薬価基準収載品目リストと YJ master snapshot で検査)、`test_procedure_codes_registered_2340.py` (emit される全 CPT / K コードが登録済みであること)。drug / procedure コードを追加したら `pytest tests/unit/codes` を実行してください。CVX ワクチンコードにはこのような coverage test がありません: mapping → `codes/data/cvx.yaml` の存在を手動で確認してください。

新しい薬剤・検査の触るファイル一覧と、飛ばしたときに落ちるテストは recipe [薬剤の追加](recipes/drug.ja.md) と [検査の追加](recipes/lab.ja.md) にあります。

---

## 追加時チェックリスト

順番に実行:

1. **対象モジュールの `README.md` を読む** (Dependencies と既存 API を把握)。
2. **共有型を `clinosim/types/<name>.py` に定義** し、その file の `__all__` に列挙 (engine 内に定義しない)。`@dataclass` = runtime, Pydantic = config (AD-18)。
3. **データ駆動なら `reference_data/*.yaml` + Pydantic 検証** (`model_validate`)。bare `except` 禁止。
4. **決定論 sub-seed** を式どおりに導出 (per-entity key を混ぜる)。`random.random()` / global state 禁止。
5. **適切な registry で登録:** FHIR → `register_bundle_builder`、出力形式 → `register_output_adapter`、post-pass → `register_enricher`。core dispatch / `_build_bundle` / `run_beta` / CLI `--format` を編集しない。
6. **コード coverage:** 新規/変更コードを権威出典で照合 → `codes/data/<system>.yaml` (`en` 必須) または `code_mapping_*` に登録 → `pytest tests/unit/codes/test_diagnosis_code_coverage.py`。
7. **README / types を更新** (API・データ構造が変わったら)。`README.md` の依存グラフで downstream 影響を確認。
8. **`pytest -x -q`** (unit 必須、commit 前)。出力に影響しうるなら `pytest -m e2e` で golden を確認。
9. **生成された CIF + FHIR を臨床的整合性で監査** (lab/vital が physiology と整合、診断コードが正しく解決、JP 出力に英語が混入しないか、URI/reference 整合)。

---

## Regen scope matrix: ローカル反復サイクル (AD-65, 2026-07-02)

two-pass CIF 生成アーキテクチャ(`clinosim simulate` → Stage 1 structural + 自動 Stage 2 template narrative)と dev 用機能(`test-disease --format`、`narrate` verb)により、変更の種類ごとに高速な反復ができます。この matrix で変更に応じた最速の workflow を選んでください。structural / narrative CIF の two-pass 分離の canonical spec は [`clinosim/modules/output/SPEC.md`](../clinosim/modules/output/SPEC.md) § "Stage 2: Narrative Generation" です。

### 変更の種類と反復時間

| 変更対象 | 最速の regen コマンド | 目安時間 | 備考 |
| --- | --- | --- | --- |
| **Simulator engine / enricher** (population, disease, encounter logic) | `clinosim simulate -p N -o /tmp/cX` | 5-50 分 | 全 cohort → CIF 出力。N に比例。 |
| **Template narrative generator** (TemplateNarrativeGenerator, bug A パターン) | `clinosim narrate --cif-dir /tmp/cX/cif --version-id template` → `clinosim export-fhir --cif-dir /tmp/cX/cif` | ~30 秒 + 5 分 | 既存の structural CIF を再利用。Stage 2 のみ。 |
| **FHIR builder** (bug C パターン) | `clinosim export-fhir --cif-dir /tmp/cX/cif` | ~5 分 | 既存 CIF を再利用。Stage 3 のみ。 |
| **Locale display / code 解決** | `clinosim export-fhir --cif-dir /tmp/cX/cif` | ~5 分 | CIF 変更なし、Stage 3 のみ。 |
| **1 疾患シナリオ** (bug B パターン: 1 疾患内の structural CIF バグ) | `clinosim test-disease <disease_id> -n 5 --format all -o /tmp/verify` | ~10 秒 | structural CIF + Stage 2 narrative + Stage 3 FHIR、5 患者。 |
| **1 encounter condition** (bug B パターン: 1 つの ED/外来 condition 内の structural CIF バグ) | `clinosim test-encounter <condition_id> --format all -o /tmp/verify` | ~5 秒 | 同じ 3 stage、~3 患者。 |

### Case 1: Template narrative generator のバグ (AD-65 Tier 1 #3)

**症状:** US cohort の H&P Progress Note の HPI section に日本語文字が含まれる (bug A パターン)。

**Workflow:**

1. `test-disease` で **診断** (structural CIF のみ):
   ```bash
   clinosim test-disease acute_mi -n 1 --format cif -o /tmp/test
   # Verify structural CIF has correct encounter/patient data
   ```

2. コードを **修正**: `clinosim/modules/document/narrative/renderers/section_builders/` 配下から、その section の builder (`@section("<name>")` で登録された free function) を探す (例: `hpi.py::build_hpi`、`chief_complaint.py`、`assessment_and_plan.py`)。`template_generator.py` は thin façade で section ごとの delegator は持たず、本体は per-section builder ファイルにある ([`post-c-refactor-split.md`](architecture/post-c-refactor-split.ja.md) §2)。
   - 該当 `renderers/section_builders/<section>.py` 内の `build_<section>(generator, ctx)` 自由関数を特定
   - `_pick_localized(tmpl, key, lang)` 呼び出しが US 言語で `en` field に振り分けているか確認
   - Disease YAML の `narrative.physical_exam_findings` ブロックが埋まっているか確認

3. 高速な Stage 2 regen で **修正を検証** (高コストな全 cohort 生成は省く):
   ```bash
   # Reuse structural CIF from step 1
   clinosim narrate --cif-dir /tmp/test/cif --version-id template
   clinosim export-fhir --cif-dir /tmp/test/cif
   # Check output Composition resource's text field has zero Japanese
   ```

4. **完全な検証** (確信が持てたら):
   ```bash
   clinosim simulate -p 500 --country US --format cif fhir-r4 -o /tmp/us500
   clinosim audit run -d /tmp/us500
   # Gate: "us_admission_hp_zero_ja_chars" = 0
   ```

**合計反復時間:** 修正 1 回あたり ~35 秒 (`test-disease` 10 秒 + `narrate`+`export-fhir` 25 秒)。

---

### Case 2: Structural/author のバグ (encounter/order/enricher logic)

**症状:** 看護記録の author が primary nurse ではなく医師になっている (bug B パターン)。

**Workflow:**

1. unit test で **診断**:
   ```bash
   pytest tests/unit/modules/document/test_document_author_selection.py -xvs
   # Verify _pick_document_author(spec, encounter) returns correct id
   ```

2. コードを **修正**: `clinosim/modules/document/engine.py`
   - `document_enricher()` 内の文書ごとの stub 構築箇所を特定
   - ハードコードされた `attending_id = encounter.attending_physician_id` を置き換え
   - 代わりに helper `_pick_document_author(spec, encounter)` を呼ぶ

3. `test-disease --format all` で **修正を検証** (structural + narrative + FHIR を含む):
   ```bash
   clinosim test-disease acute_mi -n 3 --format all -o /tmp/verify
   # Check FHIR Composition.author field
   # Check CIF Composition.subject.type has nursing LOINC + author is nurse_id
   ```

4. production cohort で **統合テスト**:
   ```bash
   clinosim simulate -p 500 --country US --format cif fhir-r4 -o /tmp/us500
   clinosim audit run -d /tmp/us500
   # Gate: "nursing_doc_author_is_nurse_ratio" = 1.0
   ```

**合計反復時間:** 修正 1 回あたり ~8 秒 (`test-disease` 3 秒、統合 5 秒)。

---

### Case 3: FHIR builder のバグ

**症状:** Composition resource に必須 section が欠けている、または reference 整合性が壊れている。

**Workflow:**

1. builder の unit test で **診断**:
   ```bash
   pytest tests/unit/output/test_fhir_composition.py -xvs -k "section"
   # Unit test on builder logic
   ```

2. コードを **修正**: `clinosim/modules/output/fhir_r4/documents/composition.py`
   - `_bb_compositions()` が `doc.narrative.sections` (AD-65 以降の構造) を読んでいるか確認
   - reference 整合性を検証: すべての `reference` URI が manifest 内の resource に解決されること

3. **簡易 structural チェック** (FHIR builder は structural CIF を変更しない):
   ```bash
   # Reuse existing /tmp/us500 CIF from case 2
   clinosim export-fhir --cif-dir /tmp/us500/cif
   # Inspect Composition.ndjson for correct section[] content
   ```

4. **検証**:
   ```bash
   pytest tests/unit/output/test_fhir_composition.py -xvs
   clinosim eval -d /tmp/us500 --only-axes structural   # includes the reference-integrity check
   ```

**合計反復時間:** 修正 1 回あたり ~5 分 (すべて Stage 3 のみ、CIF の再生成なし)。

---

### 決定論と再現性

- **Seed の固定:** structural + narrative の生成はすべて決定論的 seed (既定 42) を使う。`--seed N` で同一 cohort を実行間で正確に再現できる。
- **Narrative version pointer:** `cif/narratives/current_version.txt` が active な narrative version を追跡する。export は既定で `current` を使い、`--narrative-version <id>` で指定もできる。
- **後方互換:** narrative dir のない旧 CIF → `export-fhir` は空の narrative を emit して warning を出す。`test-disease --format cif` は structural CIF のみを書く (narrative なし、`simulate` の Stage 1 出力と一致)。

---

## よくある落とし穴

**Do**
- engine は pure function、文脈は引数で渡す (`observation/engine.py` が手本)。
- 型は `clinosim/types/`、display は `display()`、URI は `get_system_uri()`。
- 国判定は `is_jp()`、display 言語は `lang_for()`、国→code system 選択は `system_key_for()`(hand-rolled な `country == "JP"` 変種を書かない)。国による分岐はプロファイルが必須とする構造を出すかどうかだけを決め、値は locale の YAML / コード表から引く。
- cached loader の戻り値は read-only 扱い(共有 instance — mutate 禁止)。
- venue simulator は `CIFPatientRecord` を **return**、opt-in は `extensions[<module>]` に書く。
- sub-seed に per-entity key を混ぜ、各 entity ごとに fresh な `default_rng` を作る。
- YAML は Pydantic で validate、canonical loader (`locale/loader.py`, `codes/loader.py`) を通す。

**Don't**
- ❌ CIF に display text を保存しない (codes のみ。AD-30)。
- ❌ FHIR system URI / 診断 display を生文字列でハードコードしない (URI-1, MOD-11, DUP-1/2/3, FA-2/4/8)。
- ❌ `random.random()` / stdlib `random` / module-level 可変 global を使わない (AD-16; DET-4 の `_prev_diet` が反面教師)。
- ❌ core dispatch (`_build_bundle`, `run_beta`, CLI `--format`) を編集しない — registry で拡張する。
- ❌ 共有型を engine 内に定義しない。public な名前を README の `## Public API` から漏らさない。
- ❌ private 関数 (`_sample_occupation` 等) を他モジュールから import しない (MOD-7/TYP-5) — locale の public utility に昇格させる。
- ❌ コードを fabricate しない / `except Exception: pass` で YAML エラーを握り潰さない (CODES-7)。
- ❌ output adapter で `ctx.country` を捨てない。`determine_flag()` 呼び出しで `country=` を渡し忘れない。
- ❌ venue ごとに baseline 値や lookup table を別定義して乖離させない (DUP-1)。

## 新しい patient profile fixture の追加 (AD-66)

完全な workflow は `tests/fixtures/patient_profiles/README.md` を参照。
要約:

1. 既存の profile YAML を template としてコピー
2. `profile_id` (ファイル名の stem と一致必須)、`disease_id`、`country`、`severity`、`archetype`、`patient_overrides` を編集
3. `clinosim regenerate-goldens --profile <new_profile_id>` を実行して golden を bootstrap
4. `<new_profile_id>/template/` 配下の document 別ファイルを手動でレビュー
5. `pytest -m regression -k <new_profile_id> -q` を実行して検証
6. YAML + golden を一緒に commit (AD-66 rule 1)

**AD-66 policy** (canonical な文言は `AGENTS.md` を参照):
- Profile YAML の変更時は golden を必ず再生成し、両方を一緒に commit する
- 意図的な template 変更後に golden に想定外の `git diff` が出たら regression を疑う

## Axis 規約: `audit/axes/` + `eval/axes/`

audit と eval の pipeline は、軸ごとの check runner を `axes/` sub-package に 1 軸 1 module で置きます。runner は各 engine 内の明示的なテーブルに wire されています — auto-discovery はないので、新しい axis ファイルはそこにも登録する必要があります:

```
clinosim/audit/axes/         # audit axes (registered in clinosim/audit/engine.py)
├── __init__.py
├── clinical.py              # one axis per file
├── jp_language.py
├── silent_no_op.py
└── structural.py

clinosim/eval/axes/          # eval axes (registered in clinosim/eval/engine.py::EvalEngine)
├── __init__.py
├── clinical.py
├── jp_clins_lab_compliance.py
├── jp_core_compliance.py
├── locale.py
├── structural.py
└── us_core_compliance.py
```

### 規約

- **1 軸 1 ファイル。** 各 axis は対応する `axes/` ディレクトリ配下に専用の `.py` を持つ。
- **public な `run(...)` entry point。** `eval/axes/*.py` は `run(cohort, country) -> list[EvalCheck]` を公開し、`EvalEngine.__init__` が module を import して axis id を `module.run` に対応付ける。`audit/axes/*.py` は `run(spec, cohort) -> AxisResult` を公開し (`spec` は `ModuleAuditSpec`、cohort-level の axis では `None`)、audit engine は `_BUILTIN_AXES` に加えて `_PER_MODULE_RUNNERS` または `_COHORT_RUNNERS` にそれを列挙する。
- **README のミラー。** 各 `axes/` ディレクトリには現在の axis を 1 行サマリ付きで列挙した `README.md` + `README.ja.md` を置く。新しい axis を追加したら最新に保つこと。

### 新しい axis の追加

```bash
# 1. Add the axis file
touch clinosim/eval/axes/my_new_axis.py

# 2. Implement `run(cohort, country) -> list[EvalCheck]`

# 3. Register it in the axes dict in clinosim/eval/engine.py::EvalEngine

# 4. Add a one-line entry to clinosim/eval/axes/README.md +
#    README.ja.md

# 5. Run the pipeline
clinosim eval --cohort-dir ./out
```

audit 側も同様で、`audit/axes/`、`AxisResult`、`clinosim/audit/engine.py` 内の runner テーブルを使います。

英語版: [`CONTRIBUTING-modules.md`](CONTRIBUTING-modules.md)。
