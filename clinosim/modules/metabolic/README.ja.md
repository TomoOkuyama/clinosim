# `clinosim.modules.metabolic` — BMI 由来・代謝関連慢性疾患

`PersonRecord.bmi` から E66 肥満 ICD コードを導出する POST_POPULATION enricher (軸 1、per-person の coding-rate コインで gate、Issue #1773 / #4776) + BMI + HTN + 脂質異常症 + DM の 4 要素 AND から **E88.81 代謝症候群** を導出する POST_POPULATION enricher (軸 2) + BMI + DM で重み付けた per-person Bernoulli で **K76.0 NAFLD** を割り当てる POST_POPULATION enricher (軸 3、F10 アルコール使用障害患者は除外、Issue #1756) + BMI × 性別 × 年齢で重み付けた per-person Bernoulli (中等症以上の OSA に較正) で **G47.30 OSA** を割り当てる POST_POPULATION enricher (軸 4、18 歳以上の成人のみ、Issue #1779) + E66.9 / E66.01 患者向けに Semaglutide / Tirzepatide / Liraglutide を `chronic_medications.yaml` 経由で皮下 (SC) 投与する **GLP-1 作動薬薬物療法** (軸 5) を提供する代謝クラスタ関連の慢性疾患エンリッチモジュール。これで META #1137 クラスタ 2 の全軸 (5 軸) が完了。

## 目的

2026-09-05 コホート監査で identify された完結性ギャップを埋める: `PersonRecord.bmi` は生成時にセットされ複数の急性イベントリスク乗数で既に消費されていたが、BMI から導かれる ICD-10 肥満分類 (E66) は `chronic_conditions` に全く emit されていなかった (0% emission 対 CDC NHANES 2017-20 の米国成人有病率 ~41%)。本モジュールは、Layer-1 属性の決定論的関数である ICD コードが共有 `demographics.yaml:chronic_prevalence` の Bernoulli 抽選 pass を経由しないよう BMI 駆動の疾患導出を分離し、クラスタ 2 の 4 enricher (+ GLP-1 薬物療法層) を単一の contributor 向け seam に集約する。

書き込み対象フィールド: `PersonRecord.chronic_conditions` に ICD-10 コードを append。encounters / labs / `current_medications` を直接触らない — 薬物層 (軸 5) は共有 `chronic_medications.yaml` パイプライン経由で activator を通して提供。

## スコープ

- **スコープ内**: E66 肥満 ICD 導出 (BMI → E66.3 / E66.9 / E66.01)、E88.81 代謝症候群 4 要素 AND、K76.0 NAFLD BMI + DM Bernoulli、G47.30 OSA BMI + 性別 + 年齢 Bernoulli、E66.9 / E66.01 患者の GLP-1 薬物療法 yaml エントリ、慢性疾患フォローアップ受診での脂質モニタリングとスタチン調整・エゼチミブ追加 (`statin_monitoring.py`)、糖尿病ケトアシドーシスの経静脈治療の終了 (`ketoacidosis_resolution.py`、Issue #4001) とそれに代わる皮下基礎インスリンのオーダー (`ketoacidosis_transition.py`、Issue #4186)。
- **スコープ外**: FHIR 直列化 ([`output`](../output/README.md))、コード表示解決 ([`codes`](../../codes/))、ロケールテキスト ([`locale`](../../locale/README.md))、POP_GENERATION 時 chronic_prevalence Bernoulli サンプル (`demographics.yaml`)、BMI 経年推移 (deferred)、K76.0 → ALT/AST ベースライン連動 (deferred, follow-up として追跡)、肥満外科紹介 encounter + 減量カウンセリング procedure コード (deferred, follow-up として追跡)、日次ループが DKA の入院を切り替える判断とオーダーの配置・点滴の終了 (`simulator/daily_loop.py` の `_transition_ketoacidosis_to_subcutaneous` が病日を判定し、`ketoacidosis_subcutaneous_orders` を呼んでそのオーダーを配置し、`stop_ketoacidosis_infusions` を呼ぶ)。

## 公開 API

```python
from clinosim.modules.metabolic import (
    e66_bmi_enricher,            # POST_POPULATION order=15; BMI → E66.*
    e88_81_syndrome_enricher,    # POST_POPULATION order=16; 4 要素 AND → E88.81
    k76_0_nafld_enricher,        # POST_POPULATION order=17; BMI + DM → K76.0
    g47_30_osa_enricher,         # POST_POPULATION order=18; BMI × 性別 → G47.30
)
```

4 enricher がモジュールの Python 側唯一の公開面。軸 5 は yaml エントリ (`locale/shared/chronic_medications.yaml` E66.9 / E66.01 ブロック) として ship され Python export を持たない。各 enricher は標準 `ctx` (`.population.persons` を持つ) を受け取り `PersonRecord.chronic_conditions` を in-place で変更する。

スタチンモニタリングとケトアシドーシス改善はサブモジュールから import する (`__init__.py` では re-export しない):

```python
from clinosim.modules.metabolic.statin_monitoring import (
    load_statin_monitoring_rules,     # 検証済み reference_data/statin_monitoring.yaml
    is_statin_monitoring_visit,  # スタチン服用中の脂質異常症患者の慢性疾患フォローアップ処方更新受診
    titrate_statin,              # 国の段階表でスタチンを 1 段階増量
    add_lipid_add_on,            # 最大スタチン療法中にエゼチミブを開始
    restore_titrated_statin,     # 増量した用量を後年のプロファイルへ引き継ぐ
    restore_lipid_add_on,        # 追加薬を後年のプロファイルへ引き継ぐ
    is_lipid_panel_due,             # 脂質パネル全体の実施間隔
    lipid_panel_labs,            # 受診に追加する脂質パネルの項目
    note_lipid_panel,            # 受診の LDL を台帳に記録
    annotate_titration,          # 更新したスタチン項目に増量の印を付ける
    ldl_target,                  # ノートが述べる LDL 目標 (目標値方式の国)
    ldl_risk_threshold,          # ノートが述べるリスクに基づく LDL 閾値 (US)
    is_on_maximal_statin,           # スタチンが国の最大量以上か
)
from clinosim.modules.metabolic.ketoacidosis_resolution import (
    load_ketoacidosis_resolution_rules,   # 検証済み reference_data/ketoacidosis_resolution.yaml
    is_ketoacidosis_resolved,           # 検査が改善基準を満たすか
    is_ketoacidosis_transition_due,     # インスリン持続静注中で、DKA 改善または日数上限に達したか
    ketoacidosis_transition_time,    # 切り替えの時刻: その日の改善を示した検査の結果時刻 (Issue #4913)
    ketoacidosis_resolution_time,    # 改善基準を初めて満たした検査結果の時刻
    basal_regimen_entry,             # プロトコルの皮下基礎インスリンの項目
    stop_ketoacidosis_infusions,     # 実行中のインスリン・生理食塩水・カリウムのオーダーを終了
)
from clinosim.modules.metabolic.ketoacidosis_transition import (
    ketoacidosis_subcutaneous_orders,  # 皮下基礎インスリンのオーダー: 在宅の用量、なければ体重換算の開始量
)
```

いずれも乱数を引かず、シミュレータのコードを import しない。閾値・段階表・基準は `reference_data/` にあり、`StatinMonitoringRules` と `KetoacidosisResolutionRules` (`extra="forbid"`) がロード時に検証する。

内部導出プリミティブ (`_derive_e66_code`, `_is_e66_icd_coded`, `_derive_metabolic_syndrome`, `_nafld_probability`, `_sample_nafld`, `_derive_nafld_assignment`, `_bmi_tier`, `_osa_probability`, `_sample_osa`, `_derive_osa_assignment`) は leading-underscore でテスト可能だが安定 API ではない — `clinosim/modules/metabolic/` 外からの呼び出しは enricher 経由にする。旧 `_has_code_with_prefix` モジュールローカルヘルパーは共有 `clinosim.codes.has_icd_prefix` に置換済。

## 決定論

- **軸 1**: E66 階層は BMI の純粋関数 (`_derive_e66_code`)。成人 (20 歳以上) が実際にコードを付与されるかは per-person Bernoulli (`_is_e66_icd_coded`、軸ごとの人物の生成器から一様乱数 1 つを引き `e66_coding_rate(bmi, country)` と比較するので他の乱数列はずれない)。率は `reference_data/e66_coding_rates.yaml` から読む (Issue #4776、出典は同ファイル): BMI 25-29.9 は 4 % (Baer 2013, Mocarski 2018)、BMI 30-34.9 / 35-39.9 / 40 以上は 44 % / 59.8 % / 73.9 % (Kuti 2026、ICD-10-CM の請求データ)。**この enricher が E66 コーディング規則の唯一の所有者**: population エンジンは E66 を付与せず、BMI は全員で測定され、肥満に依存する全規則 (OSA、NAFLD、E88.81、BMI 階層の急性イベント乗数、`obesity` 重症度修飾子、`population/mortality.py` の市中死亡の重み) は E66 Condition ではなく BMI を読む。JP は日本の出典が読めなかったため US の率を使う (YAML に明記)。JP の変換は E66.3 を E66.9 として書く。
- **軸 2**: BMI + chronic-condition set の純粋決定論的関数。RNG 消費ゼロ。E88.81 4 要素 AND を満たさない chronic-condition set を持つコホートについてバイト同一性を保持。
- **軸 3-4**: per-person Bernoulli (`_sample_nafld`、`_sample_osa`)。その人のその軸の生成器から一様乱数を 1 つ引き、BMI (+ DM / 性別) で重み付けた確率と比較する。軸 1・3・4 の生成器は `derive_sub_seed(ctx.master_seed, ENRICHER_SEED_OFFSETS["metabolic"], "<person_id>|<軸>")` (`_person_rng`) で、同じオプションなら同じコードになり、キャッシュ済みの人物が再実行でも同じ付与になり、同一人物の軸どうしも独立 (軸がキーに入る)。
- **軸 5**: chronic-medications activator パイプラインが提供し、共有 per-patient sub-RNG を使用。この draw は `ENRICHER_SEED_OFFSETS` エントリではなく `clinosim.seeding.chronic_medication_seed(patient_id)` (`patient/activator.py::derive_home_medications` から呼出) で患者ごとに seed され、本モジュールは独自の sub-seed を登録しない。

`ENRICHER_SEED_OFFSETS["metabolic"]` (`0x4D45`、`"ME"`) が本モジュールの唯一のエントリ。軸 2 は乱数を引かない。

## 依存関係

- `clinosim.types.population.PersonRecord` — `.bmi`, `.sex`, `.person_id` を読み `.chronic_conditions` を変更。
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`・`derive_sub_seed`、`clinosim.determinism.default_rng` — 軸 1 coding コインと軸 3 / 4 draw 用の人物ごとの生成器。
- `clinosim.codes.valuesets` — `has_icd_prefix` (chronic-condition リストの ICD prefix 照合)、`concept_group`、`iter_chronic_codes`。
- `clinosim.modules.population` — `LEGAL_ADULT_AGE` と WHO BMI 階層定数 (`BMI_OVERWEIGHT_THRESHOLD`, `BMI_OBESE_THRESHOLD`, `BMI_MORBID_OBESITY_THRESHOLD`、定義は `population/_population_thresholds.py`)。
- 下流で軸 5 は `clinosim.modules.patient.activator` が patient activation 時に yaml エントリを読む点に依存。
- `statin_monitoring.py`: `clinosim.modules.longitudinal.med_lookup.resolve_med_name` (追加薬の `chronic_medications.yaml` エントリ)、`clinosim.modules.drug_safety` (`allergy_skip_verdict`)、`clinosim.codes.drugs` と `clinosim.codes.valuesets` (スタチン分類、value set)、`clinosim.types.patient.HomeMedication`、`clinosim.datafiles.load_data_yaml`、`clinosim.fired_counters`。
- `ketoacidosis_resolution.py`: `clinosim.countries.country_slot` (プロトコルの国別ブロックのキー)、`clinosim.types.encounter` (`Order`, `OrderResult`, `OrderStatus`, `OrderType`)、`clinosim.datafiles.load_data_yaml`、`clinosim.fired_counters`。
- `clinosim.modules.order` — `stop_marker.is_stop_marker`、`stop_marker.stop_order`、`STOP_REASON_KETOACIDOSIS_RESOLVED`、`STOP_REASON_SUBCUTANEOUS_INSULIN_TRANSITION` (`ketoacidosis_resolution.py`)、`dose_text.StrengthVariant` と `dose_text.parse_strength` (`statin_monitoring.py`)、`protocol_medication_orders` と `resolve_entry_dose` (`ketoacidosis_transition.py`)。
- `ketoacidosis_transition.py`: `clinosim.countries.country_code`、`clinosim.locale.i18n.t` (オーダーの意図の文)、`clinosim.types.encounter.Order`。

モジュール間 import は上に挙げた `population`、`longitudinal`、`drug_safety`、`order` のみ。登録側 (`clinosim/simulator/enrichers.py`) が 4 enricher を import する。シミュレータはスタチンの規則 (`simulator/outpatient.py`、`simulator/_setup.py`) とケトアシドーシスの規則 (`simulator/daily_loop.py`) を、外来 SOAP ノートはスタチンの規則 (`document/narrative/renderers/section_builders/outpatient_soap.py`) を読む。
- `ketoacidosis_transition.py` (Issue #4402): `clinosim.fired_counters` (`ketoacidosis.basal_first_dose.at_transition`)。

## 定数と設定

閾値は決定論導出の不変条件を導出コードと近接させるため、yaml ではなく `engine.py` 内のモジュールレベル定数に保持:

- `_BMI_OVERWEIGHT_THRESHOLD` (25.0), `_BMI_OBESITY_THRESHOLD` (30.0), `_BMI_MORBID_THRESHOLD` (40.0) — WHO BMI 階層境界。`clinosim.modules.population` の `BMI_OVERWEIGHT_THRESHOLD` / `BMI_OBESE_THRESHOLD` / `BMI_MORBID_OBESITY_THRESHOLD` のローカル alias として import (single source of truth、軸 1-4 の `_bmi_tier` で共用)。
- `reference_data/e66_coding_rates.yaml` (`e66_coding.py` が読む、スキーマ `E66CodingRates`) — 軸 1 の国別・BMI 区分別 E66 コーディング率 (Issue #1773、#4776)。
- `_SYNDROME_BMI_THRESHOLD = 30.0`, `_HTN_PREFIXES`, `_DYSLIPIDEMIA_PREFIXES`, `_has_diabetes` (`concept_group` 経由の共有 `diabetes` value set), `_SYNDROME_CODE = "E88.81"` — 軸 2 AND 基準。
- `_NAFLD_CODE = "K76.0"`, `_NAFLD_OBESE_PREVALENCE = 0.60`, `_NAFLD_MORBID_PREVALENCE = 0.85`, `_NAFLD_DM_UPLIFT = 1.15`, `_NAFLD_SALT = "metabolic.nafld.v1"`, `_F10_PREFIXES = ("F10",)` — 軸 3 アンカー (Younossi 2016 肥満サブコホート) と F10 除外 gate (Issue #1756)。
- `_OSA_CODE = "G47.30"`, `_OSA_PREVALENCE_MALE`, `_OSA_PREVALENCE_FEMALE`, `_OSA_AGE_SPLIT`, `_OSA_AGE_FACTOR_MALE` / `_FEMALE` — 軸 4 アンカー (BMI 階層 × 性別テーブル × 年齢係数、Peppard 2013 AHI ≥ 15 に較正)。

軸 5 定数は `locale/shared/chronic_medications.yaml` の `E66.9:` / `E66.01:` ブロック (drug 名、用量、route、probability、`exclusive_classes: ["glp1_agonist"]`)。将来 NCEP ATP III 3-of-5 緩和を追加する際は軸 2 AND 基準を `reference_data/metabolic_syndrome_criteria.yaml` に外出し可能。

## ディレクトリ構成

```
clinosim/modules/metabolic/
├── __init__.py           # 公開 re-export (4 enricher)
├── engine.py             # 導出プリミティブ + 4 enricher wrapper
├── e66_coding.py         # E66 診断を記録する率 (国別・BMI 区分別)
├── statin_monitoring.py  # 脂質モニタリング、スタチン調整、エゼチミブ追加 (Issue #2877, #2942)
├── ketoacidosis_resolution.py  # DKA 経静脈治療の終了 (Issue #3450)
├── ketoacidosis_transition.py  # 移行時の皮下基礎インスリンのオーダー (Issue #4186)
├── reference_data/
│   ├── e66_coding_rates.yaml         # E66 記録率 (国別・BMI 区分別)
│   ├── statin_monitoring.yaml        # LDL 閾値、段階表、パネル実施間隔
│   └── ketoacidosis_resolution.yaml  # DKA の改善基準と点滴の終了
├── README.md             # (英語)
└── README.ja.md          # (本ファイル)
```

サブパッケージなし。enricher の定数はインライン、スタチンとケトアシドーシスの規則は `reference_data/`、軸 5 薬物療法は共有 chronic_medications yaml 経由。監査プラグインなし。

## Enricher 配線

`clinosim.simulator.enrichers.register_builtin_enrichers` で登録:

| Enricher | Stage | Order | 前提 |
|---|---|---|---|
| `e66_bmi_enricher` | `POST_POPULATION` | 15 | POP_GENERATION で BMI finalise |
| `e88_81_syndrome_enricher` | `POST_POPULATION` | 16 | chronic_prevalence sampler (HTN/DM/脂質) + E66 enricher |
| `k76_0_nafld_enricher` | `POST_POPULATION` | 17 | BMI + DM finalise |
| `g47_30_osa_enricher` | `POST_POPULATION` | 18 | BMI + 性別 + 年齢 finalise (18 歳未満は skip) |

4 enricher すべてが allergy / identity (order 10) の後に走る。全常時 on (ロケール/設定 gate なし) — 閾値自体が emit を gate する。

軸 5 は標準 medication activator が `chronic_medications.yaml` を読んで提供; 新規 enricher 登録なし。

## 出力面 (消費側)

- `PersonRecord.chronic_conditions` — append された ICD-10 コードは chronic conditions を読む下流消費者全てに流れる:
  - FHIR Condition 直列化 ([`output/fhir_r4/documents/composition.py`](../output/fhir_r4/documents/composition.py))
  - ナラティブ生成 ([`document/narrative/`](../document/narrative/))
  - `population/mortality.py` の地域死亡 comorbidity SMR (`population/aging.py::advance_population` から抽選) と `simulator/outpatient.py` のリスク検索
  - DR + consistency validator ([`validator/`](../validator/))
- `locale/shared/chronic_medications.yaml` E66.9 / E66.01 ブロック (軸 5) は `modules/patient/activator.py` → `HomeMedication.drug_name` → 下流処方経路で消費される。

## テスト

`tests/unit/modules/metabolic/`:

- `test_e66_bmi_enricher.py` (13) — 導出境界、enricher 動作 (#1773 coding-rate gate 含む)、混合コホート smoke、既存バリアント通過。
- `test_e88_81_syndrome_enricher.py` — 導出 AND 基準 8 + enricher 動作 5 + 混合コホート smoke 1 = 14 件。
- `test_k76_0_nafld_enricher.py` — 確率アンカー + DM-uplift 4 + SHA-draw 4 + 導出 wrapper 2 + enricher 動作 4 (500 人有病率帯 + RNG-neutral cross-seed 含む) = 14 件。
- `test_g47_30_osa_enricher.py` (16) — BMI-tier 境界、有病率アンカー (M / F / 比 / 不明性フォールバック)、SHA-draw (K76.0 との salt 分離含む)、導出 wrapper、enricher 動作 (性別勾配可視化 + RNG-neutral cross-seed 含む)。
- `test_k76_f10_contradiction_gate_1756.py` (6) — K76.0 / F10 相互排他 gate (Issue #1756)。
- `test_osa_age_gate_1779.py` (8) — 成人限定 OSA gate (Issue #1779)。
- `test_osa_prevalence_peppard.py` (4) — Peppard 2013 帯に対する期待有病率のパラメタライズ検査。
- `test_statin_monitoring_2877.py`、`test_statin_escalation_measured_ldl_2927.py`、`test_ezetimibe_measured_ldl_2942.py` — スタチン調整、LDL に基づく増量、エゼチミブ追加。
- `test_ketoacidosis_resolution_3450.py` — DKA の改善基準、点滴の終了、基礎インスリンの項目。
- `test_ketoacidosis_transition_4186.py` — 皮下基礎インスリンのオーダー (体重換算の開始量、体重を読まずに在宅の用量を継続、基礎インスリンの項目なし)。
- `test_metabolic_reference_yaml_models_4001.py`、`test_metabolic_module_owned_4001.py` — 参照 YAML のモデルが未知キーを拒否すること、移したコードがシミュレータなしで import できること。

合計 75 件 (collect 数)。全 1 秒未満で実行完了; local `_person` + `_Ctx` dataclass 以外の fixture なし。

E2E のバイト同一性確認には `scripts/engine-fingerprint.sh` を使う。
- `test_ketoacidosis_basal_first_dose_4402.py` — 切り替えの基礎インスリンの初回投与はオーダー時刻、点滴の終了前に行い、切り替えの日に退院する入院でも記録する (Issue #4402)。

## オーナーシップ

主監査ポイント: `engine.py` モジュール docstring 内の臨床アンカー (Younossi 2016, Peppard 2013)。モジュールが ~600 LOC を超えたら将来軸は sibling axis ファイルで ship すべき — 現 `engine.py` 単一構成は ~420 LOC でレビュー容易だが、軸が増える場合は per-axis split が必要 (E66 の記録率は既に `e66_coding.py` にある)。

将来作業:

- **K76.0 NAFLD → ALT/AST ベースライン連動** — 下流 PR で K76.0-chronic 患者に対し liver-enzyme emission を elevated range に振るよう修正、issue スコープの "lab-conditional" 半分を満たす。
- **肥満外科紹介 encounter + 減量カウンセリング procedure** — 軸 5 の GLP-1 薬物療法半分は本モジュールで ship、紹介 encounter + カウンセリング procedure コード emission は新 encounter yaml エントリが必要で chronic-med 追加では済まない。
- **BMI 推移** — 現 `PersonRecord.bmi` は sim window 中 static。BMI の年次推移の導入で BMI 経年ドリフト + E66 階層間 mid-sim 再分類が可能に。

## 関連

- `clinosim/modules/allergy/README.md` — POST_POPULATION enricher テンプレート参照。
- `.github/TEMPLATE_MODULE_README.md` — canonical 11 セクションスケルトン。
