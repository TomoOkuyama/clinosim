# `clinosim.modules.population` — 集患エリアサンプリング + 医療 life event

## 概要

初期集患エリア population (世帯 + 人物: demographics / 住所 / 電話 /
体格 / lifestyle / 慢性疾患) を生成し、その上で 年 scale の医療
calendar (月次 acute-disease event、慢性フォロー visit、screening、
[`clinosim.modules.pediatric`](../pediatric/README.ja.md) と merge した
小児 visit) を回す。本モジュールはシミュレーション pipeline の頭。
下流全モジュールが返却の `PopulationRegistry` を消費する。

## Scope

- **In scope**: 国別 age × sex サンプリングを伴う世帯 + 人物構築、
  慢性疾患 prevalence (`sex: M`/`F` の任意 filter 付)、
  `clinosim.locale` 経由の氏名 / 住所 / 電話 生成、体格
  (BMI、`HEIGHT_SHRINKAGE_AGE_THRESHOLD` 越えでの年齢別 shrinkage
  付き身長)、lifestyle 属性 (喫煙 / 飲酒 / care-seeking threshold)、
  per-person Rh factor の決定論的導出
  (`_derive_rh_factor` は person_id + country の SHA-256 hash、
  RNG 非消費)、季節 / lifestyle / 職業リスク乗数付きの月次 acute
  event サンプリング、年次 healthcare calendar 生成 (慢性フォロー、
  mammography / colonoscopy / diabetic retinopathy / flu ワクチン
  screening、小児 visit、15–49 歳女性の **妊娠ライフサイクル** —
  `shared/perinatal.yaml::lifecycle.annual_conception_rate` に対する
  年次受胎 Bernoulli の後、妊婦健診、分娩 + 産後 visit または中絶
  event を `_pregnancy.py::_pregnancy_lifecycle_events` が発火、
  **化学療法サイクル (chemo cycle)** LifeEvent オンコロジー
  マーカー患者について `clinosim/locale/shared/chemo_regimens.yaml`
  を読む `_chemo.py::_chemo_cycle_events` が regimen ごとの cycle
  interval で発火)、年次加齢ステップ (`aging.py::advance_population`)、
  前進型院外死亡 (`mortality.py`)、死亡記録 (`vital_status.py`)、
  新生児登録 / 遺伝 (`newborn.py`, `person_init.py`,
  `inheritance.py`, `single_gene_inheritance.py`)。
- **In scope (慢性 prevalence schema)**: `chronic_prevalence` は各
  code につき 2 形式を許容 — 単性別 code (`N40` BPH、`Z34` 妊娠、
  `C61` 前立腺等) 用の従来 `sex: M|F` + `bands` 形式と、C50 のような
  混性 code 用の `by_sex: {F: {bands}, M: {bands}}` 形式。後者では
  primary 性が通常通り sampling され、opposite-sex `augment_sex_bands`
  が同じ集団 stream から 2 回目のパスで抽選される。男性乳がん (~1 % of C50)
  が canonical な `by_sex` 消費者。両形式を同一 code で混在させては
  ならない。
- **Out of scope**: 姓名 / 住所 / 電話 raw data
  ([`clinosim/locale/<country>/`](../../locale/))、疾患プロトコル定義
  ([`clinosim.modules.disease`](../disease/README.ja.md))、患者の
  encounter 発生
  ([`clinosim.modules.patient.activator`](../patient/README.ja.md))、
  identity / 保険番号
  ([`clinosim.modules.identity`](../identity/README.ja.md))、encounter
  simulator 本体 ([`clinosim.simulator`](../../simulator/))、
  小児 visit emit (本モジュールは
  [`clinosim.modules.pediatric.calendar.generate_pediatric_events`](../pediatric/README.ja.md)
  に委譲)。

## Population のライフサイクル (実装)

シミュレーションは 1 本の前進ループで月単位に進む
(`clinosim/simulator/phases/_forward_loop.py`)。

1. **初期集団** — `generate_population` が期間開始時点の世帯と人を作り、
   POST_POPULATION enricher が ID・アレルギー・代謝系コードを付ける。
   population エンジンは BMI を全員に測定するが E66 Condition は付けない:
   metabolic の `e66_bmi` enricher が BMI 区分ごとの文書化されたコーディング率で
   記録する (Issue #4776)。
2. **年境界** — `aging.advance_population`: 窓の開始日 (`window_start`)
   から 12 月 31 日までの期間 (実行の終了日に関わらず暦年の最後まで) の
   うち生存している期間について 1 人 1 回の前進型**院外死亡**判定
   (`mortality.py`: 生命表 qx × 併存疾患 SMR (肥満は E66 Condition ではなく測定 BMI から読む、Issue #4776) / 同じ年齢帯・性別の平均 SMR
   × ロケールの `community_death_share`)、加齢パス (脳卒中後遺症、
   アレルギー変化)、経年 stage / 発症ステップ。続いて前進ループがその年の
   受診予定を作りキューに積む。
3. **毎月** — ライフイベント、その月の ED 受診、キューに積まれた全イベント
   (入院、再入院、フォローアップ、受診予定、出産) を日付順に処理する。
4. **死亡** — 1 人 1 件で記録する (`PersonRecord.record_death`、
   `death_place` は `hospital` か `community`)。院内死亡は入院シミュレー
   タから記録し、死亡時刻 (`death_datetime`、死亡退院の退院日時) を保持して
   `Patient.deceasedDateTime` に出力する。院外死亡は受診なしでも起き、日付
   のみ分かるため `deceasedDateTime` はその日の 23:59:59 とする。以後の
   イベントはすべて `in_population_at(date)` で止まる。生存退院の入院中に
   死亡日が入ることはない。既知の院外死亡日まで続く入院は、その日の院内死亡
   として終わる (日次ループが `population_death_date` を受け取り、通常の死亡
   抽選は従来どおり行う)。死亡経過を持たない入院 (原因不明) では、死亡日を
   退院の 1〜30 日後へ移す (`vital_status.defer_death_past_stay`、専用の
   sub-seed、Issue #3633)。スナップショット (または期間末) より後の死亡は、
   院内・院外を問わず記録に含めない。入院は継続中のままで、患者の死亡日・
   死亡フラグ・死亡関連文書も出さない (Issue #3759)。
5. **出生** — 出産で新生児を登録し (`newborn.register_newborn`)、出生入院の
   退院翌日に集団へ加える (`PersonRecord.enrollment_start`)。その年の残りの
   受診予定を作り、以後は他の人と同じく加齢・疾患・受診・死亡の対象になる。

転入・転出は扱わない。

## Public API

```python
from clinosim.modules.population import (
    PersonRecord,                       # dataclass (types.population)
    HospitalizationSummary,             # dataclass (types.population)
    LifeEvent,                          # dataclass (types.population)
    generate_population,                # (size, country, rng, start_date=None, demo=None) -> PopulationRegistry
    generate_monthly_events,            # (registry, year, month, rng, country, demo=None,
                                        #  inpatient_departments=None) -> list[LifeEvent]
    generate_healthcare_calendar,       # (registry, year, country, rng) -> list[LifeEvent]
    BMI_OVERWEIGHT_THRESHOLD,           # float 定数 (_population_thresholds)
    BMI_OBESE_THRESHOLD,
    BMI_MORBID_OBESITY_THRESHOLD,
    FLU_VAX_MONTHS,                     # インフルエンザ予防接種の月 (_population_workflow_thresholds)
    is_flu_vaccination_candidate,       # (age, chronic_condition_count) -> bool
)
```

simulator が使う submodule の入口 (再 export なし、path で import):
`engine.generate_elective_bookings(registry, year, month, master_seed,
country, ...)` (1 か月分の予定入院。その月より前に予約する)、`aging.advance_population(registry, year, locale, *, window_start,
rng)`、
`mortality.sample_community_death` / `annual_death_probability`、
`vital_status.record_hospital_death` / `sync_profile_death_dates` /
`death_counts_by_place`、`newborn.register_newborn`、
`encounter_anthropometry.encounter_weight_kg(patient, encounter_id,
encounter_datetime, country)` / `encounter_anthropometrics(...)` —
1 encounter で計測された身長 / 体重 / BMI (小児は成長曲線パーセンタイル)。
FHIR 体格 Observation と ED の体重換算投与量が共有する唯一の導出 (Issue #2990)。
`growth_percentiles(...)` — 同じ成長モデル上での小児の各計測値のパーセンタイル (乳幼児健診の記録、Issue #3252)。

他 package が import する公開 submodule 名 (再 export なし、path で import、
Issue #4005): `person_identity.load_name_data(country)`、
`person_identity.sample_given_name(name_data, sex, rng)`、
`person_identity.generate_phone(addr_data, phone_type, rng)`、
`person_identity.DEVELOPMENTAL_STAGES` (就労年齢未満の小児の職業 slug)、
`pediatric_anthropometry.load_anthropometric_reference`、
`pediatric_anthropometry.pediatric_height_params` /
`pediatric_bmi_params` (成長曲線の accessor)、
`encounter_anthropometry.parse_encounter_datetime(raw)`。
受胎の妊娠転帰 `_pregnancy.resolve_pregnancy_outcome(mother_age, rng)` は
この module の内部で、母親のカレンダー stream から引き、妊娠ライフサイクル
scheduler だけが呼ぶ。

再 export されない内部 helper (把握しておく価値のあるもの):
`engine.py` の `Household` + `PopulationRegistry` dataclass、
慢性 prevalence 解析用の frozen `ChronicConditionSpec` (`_chronic.py`)、
Rh factor SHA-256 導出 `_derive_rh_factor(person_id, country)` (Issue #795
pattern、`_demographics.py`)、多数の `_sample_*` helper
(`_demographics.py` の `_sample_age_band`, `_sex_ratio_male_probability`,
`_sample_blood_type`、`person_identity.py` の `_sample_surname`,
`sample_given_name`, `_sample_occupation`)。

## Cohort skew vs sampled population

`demographics.yaml → age_distribution` は **合成 general population の入力
サンプリング target** であり、各国の Census (US Census Bureau 2020 / 総務省
統計局 2020 国勢調査) に一致させている。**emit される患者コホートの target
ではない**。

パイプラインは 2 段階で「受診しなかった人」を drop する:

1. **`care_seeking` 閾値**: person 単位 random draw (高齢ほど受診しやすい) —
   window 内で医療機関に触れなかった person を除外
2. **Encounter emission gate**: window 内で encounter 数 0 の person は
   Patient.ndjson から除外

複合効果として、emit される患者は高齢に偏る。JP p=1000 s=42 では 65+ 比率
実測 ~48% vs サンプリング母集団 30%。これは MHLW 患者調査 2020 (65+ ≈ 56%)
に近く、国勢調査 (65+ ≈ 30%) とは意図的に離れている。

**`age_distribution` を出力コホート合わせに書き換えないこと。** 一般人口
サンプリング contract は寿命 / comorbidity 相関 / 季節性発症リスク等の
demographics 条件付き計算が Census 形状の入力を前提としているため、下流で
壊れる。コホート skew を audit するなら 患者調査 (病院受診者統計) と比較
すべきで、国勢調査 (一般人口) ではない。

比較 metric は
[`scripts/audit_realworld_stats_jp.py`](../../../scripts/audit_realworld_stats_jp.py)
を参照。

## Marginal-preserving prevalence

各 locale の `demographics.yaml` の `chronic_prevalence[code][band]` は
**sampled synthetic population (パイプライン入力) における target
marginal prevalence** の意味を持つ。per-patient conditional probability
ではない。EMIT される患者コホート (下流 care-seeking + encounter emission
filter 後) は sampled population より sicker 側に skew する — これは意図
された挙動で、上の "Cohort skew vs sampled population" 節を参照。

engine は各 chronic code を次のように sampling する:

```
scaled_base = base_prev / E[compound multiplier over (age, sex)]
final_prev  = min(1, scaled_base * corr_mult(patient) * life_mult(patient))
```

`E[compound]` は当該 (age × sex) 集団で code に対する fresh draw が体験する
comorbidity correlation multiplier と lifestyle (BMI + smoking) multiplier
の population-average 積。BMI × smoking × prior-code sampling の独立性から
`E[corr_mult(patient) * life_mult(patient)] ≈ E[compound]` が成立するため、
population marginal は `base_prev` に収束し、multiplier は「どの患者が
その condition を得るか」の shape 決定にのみ働く。

marginal 保存の再スケールは慢性疾患 prevalence のみが対象。月次の急性イベント率
(`disease_incidence`) は BMI と喫煙の係数を再スケールせずに人ごとに掛けるため、
`physiology.bmi` や `lifestyle_distribution.smoking` を変えるとその入院数は
`E[multiplier]` に比例して動く。同じ変更で、該当 `age_rates` の成人帯を
`E_old[multiplier] / E_new[multiplier]` 倍する (Issue #4773 で肺炎・COPD 増悪・
心筋梗塞・脳卒中に適用)。

JP は独自の `lifestyle_distribution` を持つ (Issue #4880: 現在喫煙は男性 24.5 %・女性 6.5 %
= 令和6年国民健康・栄養調査、`heavy` 飲酒 = ICD-10 アルコール依存の生涯有病率 男性 1.9 %・
女性 0.2 % = Osaki ら 2016)。JP でモデル化している喫煙の係数は慢性の J44 のみで、上記の
再スケールにより J44 の有病率目標は変わらず、保有者だけが喫煙者に偏る。1 人あたりの乱数
消費回数は変わらないため RNG 系列はずれない。never/former と none/social の内訳は出典
が無く、従来の汎用比率のまま。

`_chronic.py` の helper 関数 (すべて pure、新規 tunable 定数なし。yaml 側の
`chronic_prevalence` / `comorbidity_correlations` /
`lifestyle_risk_multipliers` / `physiology.bmi` /
`lifestyle_distribution.smoking` からのみ導出):

- `_target_prev_at_age_legacy(spec, age)` — `age` を含む primary 性の band を
  返す (`augment_sex_bands` は無視)、無ければ 0。
- `_bmi_category_probabilities(demo, sex_key)` — `(mean, std)` の解析的
  Normal CDF を `overweight` / `obese` 閾値に当てる。
- `_smoking_status_probabilities(demo, sex_key, age)` — 宣言された属性を
  抽選するときの確率 (`attributes.category_probabilities`)。宣言の `min_age`
  未満は `{never:1.0}`。
- `_expected_lifestyle_multiplier(demo, code, sex_key, age)` —
  `E[bmi_mult] * E[smoking_mult]`。
- `_expected_comorbidity_multiplier(chronic_data, code, age, sex,
  comorbidity_cfg)` — `chronic_data` iteration 順の先行 code に対して
  `Π (1 + P_prior * (m_prior→code - 1))`。

これは以前の「Issue #739 で base_prev を multiplier 圧縮のために逆比例縮小
する」対症療法 workaround を置き換える。#739 の downscale はロケールの `demographics.yaml` から除去済み。

## 決定論

- **`ENRICHER_SEED_OFFSETS` にサブ seed 未登録**。本モジュールは
  pipeline の頭。CLI が master seed を供給し、下流の enricher
  各々が master に対して自身のサブ seed を導出する (AD-16)。
  `generate_population` は master `rng` を直接使う。前進ループは
  `generate_monthly_events` に月ごと (`generate_elective_bookings` は
  master seed から人・疾患・月ごとに自分で導出する)、`generate_healthcare_calendar`
  に年ごと (新生児の残り期間 calendar は人ごと) の RNG を
  `clinosim.seeding.derive_phase_rng` から渡す。
- **年次の加齢**: `aging.advance_population(registry, year, locale, *,
  window_start, rng)` (`window_start` は実行の初日で、読む日付はこれだけ。
  終了日は引数にない) はその年の life-event stream から人ごとに子の
  generator を spawn し (registry 内の位置で決まるので、末尾に新生児が
  加わっても先の人の子は動かない)、院外死亡判定・加齢パス・経年
  ステップをこの順にその generator から引く。実行中に登録される新生児の
  出生年の死亡抽選と受診閾値 (`person_init`) は、登録する分娩の
  generator (`register_newborn(..., rng=)`) から引く。血液型と単一遺伝子
  疾患の継承も同じ。
- **id から導く安定した field**: Rh 因子は `sha256(person_id + salt)`
  から計算する。人種・民族・単一遺伝子保因状態・60 歳未満 CKD は
  集団 stream から 1 回引いて人物に保存する。
- **残す per-patient seed**: `chemotherapy_regimen_seed(patient_id,
  cancer_code)` は `chemo_regimens.yaml` から regimen を選択し cycle-1
  開始日を決定する。calendar と activator の両方が導くので、患者と
  code の関数である。妊娠ライフサイクルとその転帰は人ごとのカレンダー
  stream から引く。新生児周産期条件 (P59.9 / P07.3 → P22.0 / L22 /
  L20.9) の sampling は
  [`clinosim/simulator/perinatal.py`](../../simulator/perinatal.py)
  が保持する per-patient seed 経由。
- 月次 event / calendar は決定論的 person / 疾患 / 順序で各自の `rng` を
  逐次消費する — YAML 編集で incidence を追加 / 並替えると下流 stream
  位置が shift しうる。これは想定挙動で、caller 境界で明示する。

## 依存

- `clinosim.modules._shared` — `is_jp`, `normalize_probabilities`
  (全 callsite で `fallback="raise"`)。
- `clinosim.modules.clinical_course.risk_factors` — `compile_risk_factors`、
  `RiskFactors`。`disease_incidence` の各疾患の `risk_factors` 一覧
  (判定点 `acute_incidence`)。
- `clinosim.modules.disease.protocol` — acute event dispatch 用の
  `load_disease_protocol`。
- `clinosim.modules.disease.severity` — 入院判断時の
  `sample_severity`。
- `clinosim.modules.population._household_thresholds` — 世帯サイズ
  分布、住所 / 電話桁範囲、apartment 確率、旧姓保持確率、
  血液型 default 分布。
- `clinosim.modules.population._population_thresholds` — BMI /
  身長 default + clamp、care-seeking threshold default、喫煙 /
  飲酒 fallback ラベル + probs、携帯電話最低年齢。
- `clinosim.modules.population._population_workflow_thresholds` —
  screening 確率 + 最低年齢 (mammography / colonoscopy /
  diabetic retinopathy / flu)、慢性 visit 月 cap、event 日 jitter
  範囲、unknown-condition rate parameter、mixed-conditions 確率、
  prior-hospitalization recurrence 乗数。
- `clinosim.locale.loader` — `load_demographics`, `load_names`,
  `load_addresses`, `load_naming_rules`, `load_chronic_followup`,
  `load_perinatal_config`, `load_chemo_regimens`,
  `load_actuarial_life_table`, `load_condition_mortality_smr`,
  `load_comorbidity_progression_multipliers`,
  `load_single_gene_diseases`。`clinosim.locale.loaders.clinical` —
  `load_ckd_under60_prevalence`。
- `clinosim.modules.longitudinal.engine` — `initial_snapshot`,
  `advance_one_year`。
- `clinosim.modules.allergy.engine`, `clinosim.modules.identity.assign`
  — アレルギー変化と新生児 identity。
- `clinosim.log` — `info` (カレンダーの `perinatal.yearly_stage_counts` event)。
- `clinosim.seeding` — `chemotherapy_regimen_seed`。`clinosim.fired_counters` — リファクタリング証明の
  経路カウンタ (観測のみ)。
- `clinosim.modules.pediatric.calendar` — `generate_healthcare_calendar`
  内で遅延 import される `generate_pediatric_events`。
- `clinosim.types.population` — `PersonRecord`,
  `HospitalizationSummary`, `LifeEvent`。
- `hashlib.sha256` — per-person の Rh 因子導出。
- `numpy` — `np.random.Generator`。
- `clinosim.modules.allergy` — 追加で `load_allergen_config`。
- `clinosim.modules.encounter` — `screening_schedule`（関数内の遅延 import）。
- `clinosim.modules.identity` — 追加で `assign_identity_for_person`, `is_identity_enabled`（関数内の遅延 import）。
- `clinosim.modules.immunization` — `is_flu_vaccine_licensed_on`, `seasonal_flu_coverage`。

## 定数と設定

- **Threshold 表** は 3 兄弟 `_*_thresholds.py` に存在
  (Issue #637 sweep)。以前 inline だった scalar を全て lift し
  用途 + 出典 docstring を付与:
  - `_household_thresholds.py`: 世帯 + 住所 + 電話 shape (US + JP)、
    命名規則、血液型 default 分布。
  - `_population_thresholds.py`: BMI / 身長 / care-seeking default、
    喫煙 + 飲酒 fallback 分布、`MOBILE_PHONE_MIN_AGE`、
    `HEIGHT_SHRINKAGE_AGE_THRESHOLD`。
  - `_population_workflow_thresholds.py`: 月次 event 日 jitter、
    慢性 visit + screening スケジュール、`LEGAL_ADULT_AGE`、
    unknown-condition サンプリング、`PRIOR_HOSPITALIZATION_RECURRENCE_MULTIPLIER`。
- **モジュール reference data**:
  [`reference_data/anthropometric_reference.yaml`](reference_data/anthropometric_reference.yaml)
  — 小児の身長 / BMI 成長曲線中央値 (US は CDC、JP は MHLW / MEXT)。
  `pediatric_anthropometry.load_anthropometric_reference` が load し
  `_AnthropometricReference` Pydantic model で検証。FHIR の体格
  Observation emit も同じ file を読む。
  [`reference_data/condition_mutex.yaml`](reference_data/condition_mutex.yaml)
  — 慢性 code の相互排他ルール (F31 は F32 / F33 を、F33 は F32 を除去; E11.9 の
  emit ルール)。import 時に `_ConditionMutexTable` で検証し、`condition_mutex.py` が適用する。
- **locale-driven data** (それ以外のデータ相当は全て
  `clinosim/locale/` 下):
  - `demographics.yaml` — 年齢分布、性比、慢性 prevalence (任意
    `sex` filter)、疾患 incidence、季節 modifier、疾患リスク乗数、
    lifestyle リスク乗数、unknown-condition pattern。
  - `names.yaml`, `addresses.yaml`, `naming_rules.yaml` — 人物 /
    世帯の姓名 + 住所 pool。
  - `chronic_followup.yaml` (locale-shared) — 疾患ごとの慢性 visit
    follow-up cadence。
  - `shared/actuarial_life_table.yaml` (locale / 性別 / 5 歳帯別 qx と
    locale 別 `community_death_share`)、
    `shared/condition_mortality_smr.yaml` (`smr_table`,
    `combine_method`) — 前進型院外死亡。
  - `shared/perinatal.yaml` (`lifecycle`)、`shared/chemo_regimens.yaml`
    — 妊娠ライフサイクルと化学療法サイクル。

## ディレクトリ構造

```
clinosim/modules/population/
  __init__.py                          Person/Life/Hospitalization + 3 generator + BMI 閾値 + インフルエンザ予防接種 helper を再 export
  engine.py                            registry 構築 + 月次 event + calendar
  aging.py                             advance_population — 年次死亡判定 + 加齢パス + 経年ステップ
  mortality.py                         前進型院外死亡 (生命表 qx × 相対 SMR × community share)
  vital_status.py                      院内死亡記録 + profile 死亡日同期 + 死亡数集計
  newborn.py                           register_newborn — 分娩から新生児 PersonRecord
  person_init.py                       新生児の biology / identity / care-seeking + 出生年の死亡判定
  inheritance.py                       新生児血液型 / Rh 遺伝 (RNG 非消費)
  single_gene_inheritance.py           単一遺伝子疾患 carrier status (初期集団 + 新生児)
  condition_mutex.py                   相互排他な慢性 code ルール; 合併症と並ぶ E11.9 の emit 解決 (Issue #3873)
  _chronic.py                          ChronicConditionSpec + marginal 保存 prevalence helper
  _demographics.py                     年齢 / 性別 / 人種 / 血液型 / care-seeking サンプリング
  person_identity.py                   氏名 / 職業 / 住所 / 電話 サンプリング (公開名は Public API 参照)
  attributes.py                        性別ごとの表で宣言された個人の属性 (喫煙状況、飲酒) を抽選 (Issue #5362)
  _pregnancy.py                        妊娠ライフサイクル scheduler + 受胎の妊娠転帰 (分娩 / 中絶)
  _chemo.py                            化学療法 regimen 選択 + cycle event
  _condition_visits.py                 固定の属性を持つ人の年次カレンダー受診 (現在喫煙者の禁煙外来、膝 OA の整形外科注射) (Issue #4679)
  condition_follow_up.py               protocol に `follow_up` があるカレンダー受診を実施した後の再診 (`condition_follow_up_event`、Issue #4692)
  _ckd_under60.py                      60 歳未満 CKD (N18) の付与
  pediatric_anthropometry.py           小児身長 / BMI 参照 lookup
  encounter_anthropometry.py           1 encounter で計測される身長 / 体重 / BMI
  _household_thresholds.py             世帯 / 住所 / 電話 / 命名 default
  _population_thresholds.py            体格 + lifestyle + care-seeking default
  _population_workflow_thresholds.py   screening / 慢性 visit / event 日 スケジュール
  reference_data/
    anthropometric_reference.yaml      小児成長曲線中央値 (_AnthropometricReference で検証)
    condition_mutex.yaml               相互排他な慢性 code ルール (_ConditionMutexTable で検証)
  SPEC.md                              モジュールの動作 (生成、年ごとの処理)。SPEC.ja.md は日本語版
```

**`enricher.py` / `audit.py` は存在しない** —
data source は locale YAML と `reference_data/anthropometric_reference.yaml`、pipeline 頭は
`register_builtin_enrichers` ではなく simulator が直接呼ぶ。

## Enricher 配線

該当なし — 本モジュールはシミュレーション pipeline の頭であり
enricher ではない。`register_builtin_enrichers` に登録なく、
`ENRICHER_SEED_OFFSETS` にも seed 未登録。simulator boot が
CLI master RNG で `generate_population` を呼び、前進ループが
`advance_population`、`generate_monthly_events`、
(`phases/_healthcare_calendar.py` 経由で) `generate_healthcare_calendar`
を派生 RNG で直接呼び出す。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Simulator boot | [`clinosim/simulator/engine.py`](../../simulator/engine.py) | `generate_population` を 1 回。ループ後に `sync_profile_death_dates` + `death_counts_by_place`。 |
| 前進ループ | [`clinosim/simulator/phases/_forward_loop.py`](../../simulator/phases/_forward_loop.py)、[`_healthcare_calendar.py`](../../simulator/phases/_healthcare_calendar.py) | 年境界ごとに `advance_population` + calendar、毎月 `generate_monthly_events`。 |
| 院内死亡 | [`clinosim/simulator/_dispatch.py`](../../simulator/_dispatch.py)、[`phases/_readmission.py`](../../simulator/phases/_readmission.py) | 死亡で終わる入院に `record_hospital_death`。 |
| 周産期 | [`clinosim/simulator/perinatal.py`](../../simulator/perinatal.py) | 分娩時に `register_newborn`、`enrollment_start` を出生入院の退院翌日に設定。 |
| Inpatient / discharge encounter | [`clinosim/simulator/{inpatient,discharge_gate,unknown_condition}.py`](../../simulator/) | `PersonRecord` + `HospitalizationSummary` の field (慢性疾患、既往入院、care-seeking threshold、lifestyle) を read。 |
| Enumeration / CLI single-encounter driver | [`clinosim/simulator/enumerate.py`](../../simulator/enumerate.py)、[`cli_test_encounter.py`](../../simulator/cli_test_encounter.py) | forced / smoke case 用に `PersonRecord` を直接構築 (`PopulationRegistry` は使わない)。 |
| 体格計測 / 体重換算投与量 | [`clinosim/modules/output/fhir_r4/labs/anthropometrics.py`](../output/fhir_r4/labs/anthropometrics.py)、[`clinosim/simulator/emergency.py`](../../simulator/emergency.py) | 体格 Observation は `encounter_anthropometrics`、小児 ED 投与量は `encounter_weight_kg` を使う。 |
| Pediatric 統合 | [`clinosim/modules/pediatric/calendar.py`](../pediatric/calendar.py) | `generate_healthcare_calendar` から (person, year) ごとに呼ばれて小児 visit を追加。 |

## テスト

```bash
pytest tests/unit -k population -q
pytest tests/integration -k population -q
```

個別ファイル:

- [`tests/unit/modules/population/test_population_types.py`](../../../tests/unit/modules/population/test_population_types.py)
  — dataclass shape。
- [`tests/unit/modules/population/test_population_demographics.py`](../../../tests/unit/modules/population/test_population_demographics.py)
  — demographic sampler 不変量。
- [`tests/unit/modules/population/test_population_engine_sampling.py`](../../../tests/unit/modules/population/test_population_engine_sampling.py)
  — 慢性 prevalence + baseline vitals サンプリング。
- [`tests/unit/modules/population/test_population_minor_smoking_alcohol_gate.py`](../../../tests/unit/modules/population/test_population_minor_smoking_alcohol_gate.py)
  — `LEGAL_ADULT_AGE` gate の喫煙 / 飲酒 サンプリング。
- [`tests/unit/modules/population/test_us_alcohol_use_disorder_share_4766.py`](../../../tests/unit/modules/population/test_us_alcohol_use_disorder_share_4766.py)
  — US の `heavy` 飲酒者の割合が NSDUH 2024 の性別アルコール使用障害有病率に一致する (Issue #4766)。
- [`tests/unit/modules/population/test_us_obesity_and_smoking_shares_4773.py`](../../../tests/unit/modules/population/test_us_obesity_and_smoking_shares_4773.py)
  — US の BMI 分布が NHANES 2021-2023 の肥満有病率に、`current` 喫煙の割合が NHIS 2022 の値に性別ごとに一致する (Issue #4773)。
- [`tests/unit/modules/population/test_population_occupation_age_gate.py`](../../../tests/unit/modules/population/test_population_occupation_age_gate.py)
  — 未成年の発達段階別職業ラベル (`_sample_occupation` の年齢区分)。
- [`tests/unit/simulator/test_cli_population_no_sentinel.py`](../../../tests/unit/simulator/test_cli_population_no_sentinel.py)
  — CLI が sentinel leak を出さない。
- [`tests/integration/test_population_severity_source.py`](../../../tests/integration/test_population_severity_source.py)
  — 重症度が `clinosim.modules.disease.severity` 経由で取得され、
  ここに hard-code されていない。
- [`tests/integration/test_bug_d_explicit_population.py`](../../../tests/integration/test_bug_d_explicit_population.py)
  — explicit-population regression guard。
- [`tests/unit/modules/population/test_death_record_2166.py`](../../../tests/unit/modules/population/test_death_record_2166.py)
  — `record_death` / `is_alive` / `vital_status` の死亡記録。
- [`tests/unit/modules/population/test_forward_mortality_2167.py`](../../../tests/unit/modules/population/test_forward_mortality_2167.py)
  — `advance_population` の前進型院外死亡判定。
- [`tests/unit/modules/immunization/test_newborn_enrollment_2168.py`](../../../tests/unit/modules/immunization/test_newborn_enrollment_2168.py)
  — 出生入院退院時の新生児 enroll。
- [`tests/integration/test_forward_loop_lifecycle_2169.py`](../../../tests/integration/test_forward_loop_lifecycle_2169.py)
  — 前進ループのライフサイクル不変量 (死亡後 encounter なし、
  新生児の集団参加)。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
