# `clinosim.modules.observation` — lab 結果、看護 flowsheet、microbiology

## 概要

観測される臨床データの emission 層で 3 関連責務を持つ:

1. **Lab 値 engine** (`engine.py`) — 検査 canonical 命名 + panel 展開
   (`lab_aliases.yaml`, `lab_panels.yaml`)、性別帯 reference range、
   physiologic clamp、noise / variability 注入、精度 rounding、
   reference-range flag 付与。`generate_lab_result` は各 simulator
   が lab `OrderResult` を組み立てる前に呼ぶ共通の値生成ステップ
   (variability + rounding、qualitative test は categorical draw)。
   H / L / critical flag は `determine_flag` が付与 (`panic_thresholds` の上限値以上、
   または下限値未満は critical。K 6.5 mmol/L 以上など、#3334)。`reference_range_lab.yaml`
   の `therapeutic_ranges` に載っている薬 (ワルファリン服用中の INR) を服用中の
   患者は、その治療域で判定する (`therapeutic_range`、#2205)。中止マーカーで
   中止された薬は、中止後の washout の間は作用中のままとし
   (`medication_effect_washout.yaml`、ワルファリンは FDA 添付文書により 5 日)、
   その間に作用は直線的に減衰する (`medication_effect_share`、#4178)。
   入院時に (疾患プロトコルまたは腎機能のため) 保留した常用薬も入院日から同じ規則に従う: その中止
   マーカーは患者が入院前に服用していたコースを終わらせる (#4270)。その washout の
   間、薬は値に作用し続けるが投与はされていない: 中止日の翌日からは治療域ではなく
   一般の基準範囲で判定する (`medications_being_given`、#4280)。入院中に開始した薬は
   作用発現期間 (`medication_effect_onset.yaml`、ワルファリンは FDA 添付文書により
   4 日) をかけて全量の作用まで上がり、オーダー日の翌日から作用中として治療域で
   判定する。中止や再開は、その時点の作用の水準から変化させる (#4274)。行は患者が
   抗凝固療法を受けている適応を持つことができ、その適応にだけ適用する (日本の
   静脈血栓塞栓症 1.5-2.5 と心房細動の行)。適応は入院の疾患プロトコル、無ければ
   患者の慢性疾患から決まり (`anticoagulation_indication`、
   `anticoagulation_indications.yaml`、#4372)、無ければ適応を持たない行を使う。
2. **看護 flowsheet 観測** (`nursing.py` + `nursing_enricher.py`)
   — vital + ADL データからの NEWS2 / GCS / Braden 褥瘡 / Morse
   転倒リスクスコア計算と、`simulator/enrichers.py` に `name="nursing"`
   で登録される POST_RECORDS `enrich_nursing` enricher。
   ([`clinosim.modules.nursing`](../nursing/README.ja.md) が所有する
   `nursing_assignment` — primary_nurse_id 割当 — とは別。)
3. **Microbiology culture + 感受性** (`microbiology.py`) — 決定論的
   culture organism サンプリング、antibiogram からの S/I/R
   susceptibility 生成。(HAI 由来 culture の
   `MicrobiologyResult.hai_event_id` backref は本モジュールではなく
   [`clinosim.modules.hai`](../hai/README.ja.md) が設定。)

companion threshold file (`fluid_balance.py`, `oxygenation.py`,
`pre_analytical.py`, `vitals_thresholds.py`,
`_nursing_score_thresholds.py`, `_variability_defaults.py`) が
previously-inline scalar を全て lift し、単一 edit が全経路に伝播する。

## Scope

- **In scope**: `canonical_lab_name` + `lab_panel_components` (lab
  alias 解決 + panel 展開の単一 edit point)、`generate_lab_result`
  (noise + clamp + rounding、qualitative test は categorical 結果)、
  `is_qualitative_test`、`apply_realistic_variability`, `clamp_to_physiologic_limits`,
  `round_to_precision`, `determine_flag`,
  `_generate_qualitative_result`, `_reference_ranges_by_sex`、
  `get_lab_unit`、`compute_news2` / `compute_gcs` / `compute_braden`
  / `compute_morse_fall_risk` (看護スコア)、`enrich_nursing`
  POST_RECORDS enricher (各 vital record に GCS を、全項目がそろった測定セットに NEWS2 を埋め、
  日次 Braden/Morse を生成)、`has_microbiology(disease_id)` +
  `culture_draws(...)` / `culture_results(...)` + `antibiotic_loinc_lookup()`、
  臨床引用付きの threshold sub-module 群。
- **Out of scope**: lab 値を駆動する physiology state
  ([`physiology`](../physiology/README.ja.md))、order placement
  ([`order`](../order/README.ja.md))、vitals / imaging 導出
  ([`physiology`](../physiology/README.ja.md) +
  `simulator/vitals_pipeline.py`)、FHIR emission
  ([`output`](../output/README.ja.md))、microbiology の抗菌薬レジメン
  選定 ([`antibiotic`](../antibiotic/README.ja.md))。

## Public API

`__init__.py` は空。呼び出し側は submodule から直接 import:

```python
# Lab engine
from clinosim.modules.observation.engine import (
    canonical_lab_name,                  # (name) -> canonical str
    lab_panel_components,                # (name) -> list[str]
    get_lab_unit,                        # (lab_name) -> unit str
    reported_lab_value,                  # (lab_name, value, unit, country) -> 国の報告単位の (value, unit) (Issue #3011)
    reported_lab_results,                # (lab_results, country) -> 報告単位に換算した複製 (ナラティブ用)
    clamp_to_physiologic_limits,         # (lab_name, value) -> float
    apply_realistic_variability,         # (lab_name, true_value, rng, *, serial=False) -> float; serial=True は serial_biological_cv を使う (入院中の連続採血、CRP のみ、#3870)。log_scale_variation の項目 (BNP) は対数スケールでばらつく (#5337)
    round_to_precision,                  # (lab_name, value) -> float
    format_lab_value,                    # (lab_name, value, unit="") -> 報告桁数の文字列 (Issue #3230)
    panic_side,                          # (lab_name, value) -> "low" | "high" | None (パニック値の側)
    is_qualitative_test,                 # (lab_name) -> bool
    generate_lab_result,                 # (lab_name, true_value, rng, *, serial=False) -> float | str
    determine_flag,                      # (lab_name, value, sex="F", *, country, medications=None, age=None, indication=None) -> "L" | "H" | "critical" | None
    therapeutic_range,                   # (lab_name, country, *, medications, age, indication=None) -> (low, high, text) | None
    medication_name,                     # (med) -> drug name of a home medication / order
    medications_in_effect,               # (home_medications, medication_orders=None, admission_date=None, current_day=None) -> list
    load_medication_effect_washout_days,      # () -> {drug_id: 中止後も検査値に作用する日数} (Issue #4178)
    load_medication_effect_onset_days,        # () -> {drug_id: コース開始から検査値への作用が全量になるまでの日数} (Issue #4274)
    load_medication_effect_reversal_drugs,    # () -> {drug_id: オーダーの翌日からその作用をなくす薬} (Issue #4306)
    medication_effect_share,             # (drug_id, home_medications, medication_orders, admission_date, current_day) -> その日の作用の割合 0.0-1.0 (Issue #4178、#4274)
    medications_being_given,             # (作用中の一覧) -> そのうちまだ投与している項目 (washout 中の薬を除く)。治療域を決める (Issue #4280)
    load_anticoagulation_indications,         # () -> 照合順の [{id, diseases, chronic_conditions}] (Issue #4372)
    anticoagulation_indication,          # (diseases=(), chronic_conditions=()) -> 適応 id | None。入院のプロトコル、無ければ慢性疾患 (Issue #4372)
    record_anticoagulation_indication,   # (record) -> CIF レコードから同じ判断。最初の ground-truth 疾患と患者の慢性疾患 (Issue #4372)
    anticoagulation_indications_of,      # (chronic_conditions) -> 病名が持つ適応をすべて返す。入院プロトコルを持たない FHIR の読み手向け (`clinosim eval`、Issue #4768)
)

# 唯一の検査パネル定義 (lab_panels.yaml): 場所とスキーマ
from clinosim.modules.observation.lab_panels import (
    lab_panels_yaml_path,                # () -> lab_panels.yaml の Path (order のグルーピングと FHIR 出力も同じファイルを読む)
    load_lab_panels,                     # () -> {panel: 定義} (@lru_cache、検証済み。order.load_panel_definitions も同じ dict を返す)
    LabPanels,                           # ファイルの Pydantic model (パネル順、LOINC、英語表示、構成項目)
    PANEL_PRIORITY_ORDER,                # パネルのグルーピング優先順
)

# 看護 flowsheet
from clinosim.modules.observation.nursing import (
    compute_news2,                       # (vs: dict) -> int
    news2_urgent_response_threshold,     # () -> int (RCP 2017 urgent-response aggregate)
    compute_gcs,                         # (consciousness_level, perfusion_status, rng) -> int
    compute_braden,                      # (adl, consciousness_level, volume_status, rng) -> dict
    compute_morse_fall_risk,             # (age, adl, consciousness_level, has_iv, rng, has_secondary_diagnosis=False,
                                         #  fell_recently=None, forgets_limitations=False) -> (score, risk_level, item_scores)
    morse_forgets_limitations_from,      # (chronic_conditions, complications) -> 精神状態項目を採点する最初の日、なければ None (Issue #3307)
)
from clinosim.modules.observation.nursing_enricher import enrich_nursing

# 小児基準範囲
from clinosim.modules.observation.pediatric_ranges import (
    age_in_completed_months,             # (birth, when) -> int | None
    pediatric_vital_range,               # (vital, age_months) -> PediatricVitalRange | None
    pediatric_vital_max,                 # (vital, age_months) -> float | None
    carry_vital_centile,                 # (vital, value, from_months, to_months) -> float | None (同じ centile、Issue #2988)
    pediatric_lab_range,                 # (lab_name, age_years, sex) -> (low, high, unit, band) | None
    pediatric_lab_center,                # (lab_name, age_years, sex) -> float | None
)

# バイタルの臨床所見: 閾値の 1 つの表 (Issue #4502)
from clinosim.modules.observation.findings import (
    has_finding,                         # (name, value, *, age_months=None) -> bool: 測定値が名前つきの所見 (fever, tachycardia, low_spo2 など) に当たるか
    finding_threshold,                   # (name, *, age_months=None) -> float: その年齢の閾値 (小児規則のある所見では年齢帯の端)
    exit_threshold,                      # (name) -> float: 経過の記述が所見を解除する成人の値
    clinical_finding,                    # (name) -> ClinicalFinding (vital, side, threshold, inclusive, child_edge, exit_margin)
    child_low_bound,                     # (band, edge) -> float: 小児の測定値を低値とする境界
)

# Microbiology
from clinosim.modules.observation.microbiology import (
    has_microbiology,                    # (disease_id) -> bool
    culture_draws,                       # (orders, encounter_id) -> list[(specimen, collected)]  (Issue #2640)
    culture_results,                     # (disease_id, draws, encounter_id, master_seed) -> list[MicrobiologyResult]
    antibiotic_loinc_lookup,             # () -> dict[antibiotic_key, LOINC code]
    specimen_transport_minutes,          # () -> int、採取から検査室受領まで (Issue #3039)
)

# AVPU 意識レベル (Issue #4003)
from clinosim.modules.observation.avpu import (
    avpu_from_state,                     # (state, disease_id, day, rng) -> "A" | "V" | "P" | "U"; draw の順序は関数のとおり
)

# 不整脈入院の心室レート (Issue #3274)
from clinosim.modules.observation.ventricular_rate import (
    presenting_ventricular_rate,         # (spec, severity, encounter_id) -> float (回/分)、レートコントロール前のレート
    first_rate_control_dose,             # (spec, mars) -> datetime | None、レートコントロール薬クラスの最初の投与
    VentricularRateCourse,               # build(spec, severity, archetype, encounter_id, first_dose); .at(when) -> 回/分
    ventricular_rate_course,             # (spec | None, severity, archetype, encounter_id, mars) -> VentricularRateCourse | None (Issue #4142)
    is_ventricular_rate_uncontrolled,       # (spec | None, course | None, end_of_day) -> bool、discharge_below_bpm 以上のレート
    ventricular_rate_blocks_release,     # (uncontrolled) -> bool — clinical_course.discharge_criteria の退院基準
    ventricular_rate_keeps_at_ceiling,   # (uncontrolled, los_ceiling, max_los) -> bool — max_los まで引き留める
)
# 検査の真値と報告する eGFR (Issue #4143。simulator/lab_pipeline.py から移設)
from clinosim.modules.observation.true_labs import (
    patient_true_labs,                   # (state, patient, at, flags, *, hour=None, sao2_pct=None) -> {検査: 真値}。全受診種別が使う唯一の導出、乱数を引かない
    relate_egfr_to_creatinine,           # (orders, patient, country) -> 取り消した結果。結果の出た eGFR を最も近いクレアチニンへの推算式の値にし、乳児の eGFR オーダーは取り消す
)
```

## 決定論

- サブ seed オフセット `0x4E55` (`"NU"`) は
  [`clinosim/seeding.py`](../../seeding.py) の
  `ENRICHER_SEED_OFFSETS["nursing"]` に登録済み。本モジュールの
  `enrich_nursing` (POST_RECORDS order=20、`name="nursing"` で登録)
  と [`clinosim.modules.nursing`](../nursing/README.ja.md) の
  primary-nurse enricher (POST_ENCOUNTER order=94、`name="nursing_assignment"`)
  で共有される。`enrich_nursing` は `patient_id`、primary-nurse enricher は
  `encounter_id` を key にするため、共有 offset は衝突しない。
- Microbiology サンプリングは **encounter 単位**の sub-seed
  `derive_sub_seed(master_seed, ENRICHER_SEED_OFFSETS["microbiology"]
  (770_077), encounter_id)` を使う。`culture_results` に新
  organism を追加しても無関係な患者 stream を shift しない。
- Lab 結果 variability は呼び出し側が渡す RNG から引く。lab pipeline
  では入院の乱数列、ED・外来の受診ではその受診の乱数列。
- `true_labs.py` (`patient_true_labs`, `relate_egfr_to_creatinine`) は乱数を引かない。発火カウンタ (`observation.true_labs.derived`, `observation.egfr.related`, `observation.egfr.cancelled`) は RNG 中立。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`, `set_attr_or_key`
  (看護 enricher)、`normalize_probabilities` (microbiology)。
- `clinosim.modules.observation.{fluid_balance,oxygenation,pre_analytical,vitals_thresholds,_nursing_score_thresholds,_variability_defaults}`
  — 上記 3 engine が使う全 clamp / noise / trigger 閾値
  (Issue #561 + #637 sweep)。
- `clinosim.modules.disease.protocol` — `RateBand`, `VentricularRateSpec`
  (`ventricular_rate.py`)。
- `clinosim.codes.drugs` — `drug_classes`、`clinosim.determinism` —
  `sha_normal` (`ventricular_rate.py`)。
- `clinosim.modules.physiology._vital_signs_thresholds` —
  `CONSCIOUSNESS_AVPU_*` (`avpu.py`。`_<topic>_thresholds` module は
  private 名を package 越しに import してよい例外)。
- `clinosim.locale.loader` — 性別帯 reference-range YAML
  (`reference_range_lab.yaml`) を読む `load_reference_ranges`。
- `clinosim.modules.clinical_course.complications` —
  `normalized_complications` (`nursing.py` での lazy import。Morse の
  forgets-limitations 項目)。
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`。
- `clinosim.types` — `MicrobiologyResult`, `SusceptibilityResult`、
  `clinosim.types.encounter` — `NursingRiskAssessment`。
- `yaml`, `numpy`。
- `clinosim.modules.order` — `is_stop_marker`。
- `clinosim.modules.order` — `medication_courses_in_time_order` と `stopped_drug` も (`engine.py`、作用中の薬の中止、Issue #4178)。`clinosim.types.encounter` — `Order`、`OrderStatus`、`OrderType`。
- `clinosim.modules.physiology` — 追加で `CONSCIOUSNESS_AVPU_NOISE_SD`, `CONSCIOUSNESS_AVPU_P_THRESHOLD`, `CONSCIOUSNESS_AVPU_U_THRESHOLD`, `CONSCIOUSNESS_AVPU_V_THRESHOLD`。
- `clinosim.modules.physiology` — 追加で `derive_lab_values`, `hba1c_latent_at` (`engine.py`) と `estimated_gfr` (`egfr.py`)。`true_labs.py` が使う。`clinosim.codes.valuesets` — `has_condition`、`clinosim.countries` — `country_code`、`clinosim.fired_counters` — `count`。
- `clinosim.modules.disease.traits` — `traits_of` (`avpu.py`、trait `neurological_hypoperfusion`、Issue #4499)。
- `clinosim.modules.physiology` — `true_labs.py` で `ldl_latent_at` (`engine.py`) も使う。その年の未治療 LDL latent (Issue #4550)。
- `clinosim.modules.physiology` — `true_labs.py` で `chronic_bnp_level` (`chronic_bnp.py`) も使う。慢性心不全の人の安定時の BNP (Issue #5327)。

## 定数と設定

- **Reference data** ([`reference_data/`](reference_data/)):
  - `lab_aliases.yaml` — canonical lab-name 解決
    (`canonical_lab_name`)。
  - `order_routing.yaml` — 単一の検査でないプロトコルの lab リスト要素 (バイタル、問診項目、画像検査、名前付きの組) の振り分け。`order_routing.lab_order_targets` が読む (Issue #2583)
  - `lab_panels.yaml` — panel → component lab list
    (`lab_panel_components`)。
  - `microbiology.yaml` — culture organism カタログ + susceptibility
    分布 + `antibiotic_loinc_lookup` source。load 時に
    Pydantic model `MicrobiologyConfig` が検証: antibiogram →
    `antibiotics` key、disease organism → `organisms` key、culture
    specimen → `specimens` key、organism / specimen SNOMED と
    specimen / antibiotic LOINC が非空文字列であること、antibiogram の
    [S, I, R] が 3 要素で合計が正であること。
  - `nursing_scores.yaml` — NEWS2 / GCS / Braden / Morse の
    authoritative 公表 instrument band (`_scores` が load し
    `compute_*` が消費)。`morse.forgets_limitations` は意識清明の患者で
    Morse の精神状態項目を採点する状態 (CDR 1-3 の認知症、発症日以降の
    院内せん妄) を定める (Issue #3307)。
  - `lab_constants.yaml` — lab ごとの単位 / CV / 精度 / limit /
    正常値 / panic 値。
  - `clinical_findings.yaml` — バイタルの臨床所見 (発熱、解熱前の発熱、
    低体温、頻脈、徐脈、頻呼吸、徐呼吸、低血圧、SpO2 低下、SpO2 の低下傾向、
    低酸素血症、重度の低酸素血症、強い疼痛) のバイタル・側・成人の閾値・
    閾値を含むか・小児の規則・解除マージン。`findings.py` が読み
    `ClinicalFindings` で検証する (Issue #4502)。経過記録、看護 shift 記録、
    ROS、外来 SOAP、バイタル生成は数値を書かず所見の名前を指定する。
  - `pediatric_reference_ranges.yaml` — 年齢帯別の小児 vital / lab
    範囲。`pediatric_ranges.py` が読み `PediatricReferenceRanges` で検証。
    `physiology` が小児 lab の scaling、小児 vital の上限、小児の baseline
    心拍数 / 呼吸数を各測定時の月齢へ持ち越すのに使う (Issue #2988)。
  - `medication_effect_washout.yaml` — 中止マーカーでコースが終わった薬が
    中止後も検査値に作用する日数 (ワルファリン 5 日: FDA 添付文書の
    「may persist for about 2 to 5 days」、出典はファイル内に引用)。
    `MedicationEffectWashout` で検証 (Issue #4178)。
  - `medication_effect_onset.yaml` — コース開始から薬の検査値への作用が全量に
    なるまでの日数。オーダー日から直線的に上がる (ワルファリン 4 日: FDA 添付文書の
    「peak anticoagulant effect may be delayed 72 to 96 hours」、出典はファイル内に
    引用)。`MedicationEffectOnset` で検証 (Issue #4274)。
  - `medication_effect_reversal.yaml` — 入院中のオーダーが、オーダー日の翌日から
    他の薬の検査値への作用をなくす薬 (ワルファリン: プロトロンビン複合体製剤または
    ビタミン K。KCENTRA とフィトナジオンの添付文書をファイル内に引用)。
    `MedicationEffectReversal` で検証 (Issue #4306)。
  - `anticoagulation_indications.yaml` — 患者が抗凝固療法を受けている適応
    (心房細動・静脈血栓塞栓症) と、その適応を示す入院の疾患プロトコル、慢性疾患の
    ICD-10 カテゴリ (照合順)。適応を持つ `therapeutic_ranges` の行を選ぶ。
    `AnticoagulationIndications` で検証 (Issue #4372)。
  - `lab_aliases.yaml`、`lab_constants.yaml`、`nursing_scores.yaml` は
    `_reference_models.py` の `LabAliases` / `LabConstants` /
    `NursingScores` model で検証される。
- **Threshold sub-module**:
  - [`fluid_balance.py`](fluid_balance.py) (Issue #561) — 日次
    intake / output balance 閾値: aggressive IV / maintenance /
    restrictive regimen の mean + SD、urine-output サンプリングの
    anuria floor。
  - [`fluid_balance_model.py`](fluid_balance_model.py) +
    `reference_data/fluid_balance.yaml` (Issue #3271) — 日次 intake /
    output 記録の生理学的連動: 水分制限 / 蘇生輸液の IV regimen、摂取量・
    腎機能・volume status・灌流・当日の loop 利尿薬に追従する尿量
    (腎不全では KDIGO の乏尿基準 0.5 mL/kg/h 未満に留まる)、不感蒸泄の
    推定値 (70 kg 成人で約 800 mL/日、「その他」排泄に計上)、日次 net
    balance の `volume_status` へのフィードバック。パラメータと出典
    (出典未確認のものは「modelling choice」) は YAML に記載。
  - [`iv_intake.py`](iv_intake.py) + `reference_data/iv_intake.yaml`
    (Issue #4888) — その日に記録された IV 投与から導く 1 日の IV 摂取量
    (`iv_intake_ml`: 持続投与は速度 × 流れた時間、量を書いた用量はその量、
    それ以外の IV 用量は溶解した袋・シリンジの量)。`reconcile_iv_intake` は
    完成した記録の各日の `intake_iv_ml` をこの量に合わせる (net balance も
    追従)。患者状態から引いた値は IV 用量の無い日の値にだけ残る。
  - [`oxygenation.py`](oxygenation.py) (Issue #561) — 酸素療法
    escalation の SpO₂ トリガー
    (`SPO2_HYPOXEMIA_TRIGGER = 92 %`、`SPO2_SEVERE_HYPOXEMIA = 88 %`)。
  - [`pre_analytical.py`](pre_analytical.py) (Issue #561) —
    specimen-rejection と K / LDH の hemolysis rate。
    `simulator/lab_pipeline.py` が消費。
  - [`hemolysis_redraw.py`](hemolysis_redraw.py) (Issue #3452) — 溶血フラグの
    正準集合 (`HEMOLYZED_FLAGS`) と再採血ルール
    (`reference_data/hemolysis_redraw.yaml`: 再採血対象項目、`delay_minutes`、
    `max_redraws`)。溶血した K は治療・hold の根拠にせず、daily loop が再採血
    orderを出し、治療は再採血値に従う。
  - [`vitals_thresholds.py`](vitals_thresholds.py) (Issue #561) —
    発熱時再検 cadence (`HIGH_FEVER_RECHECK_C = 38.5`、`FEBRILE_RECHECK_PROBABILITY`、
    `FEBRILE_RECHECK_WINDOW_MINUTES`)。
  - [`_nursing_score_thresholds.py`](_nursing_score_thresholds.py)
    — GCS と Braden の計算式の係数。スコアの範囲と項目の区切り値は
    `nursing_scores.yaml` にある。
  - [`_variability_defaults.py`](_variability_defaults.py) —
    lab 別 CV が無い analyte 用の fallback biological / analytical CV
    (`DEFAULT_BIOLOGICAL_CV`, `DEFAULT_ANALYTICAL_CV`) と、qualitative
    test の categorical 結果分布。

## ディレクトリ構造

```
clinosim/modules/observation/
  __init__.py                        空
  engine.py                          lab canonicalisation + result 生成
  lab_panels.py                      lab_panels.yaml のパス・スキーマ・パネル優先順
  nursing.py                         NEWS2 / GCS / Braden / Morse compute_* 関数
  nursing_enricher.py                POST_RECORDS enricher (enrich_nursing)
  microbiology.py                    culture + susceptibility + antibiogram
  order_routing.py                   プロトコルの lab リスト要素が出すオーダー (Issue #2583)
  fluid_balance.py                   IV regimen + urine-output 閾値 (Issue #561)
  fluid_balance_model.py             1 日の水分出納記録の生理学的な連動 (Issue #3271)
  iv_intake.py                       その日の IV 投与記録から導く 1 日の IV 摂取量 (Issue #4888)
  oxygenation.py                     SpO₂ escalation trigger (Issue #561)
  pre_analytical.py                  specimen error rate (Issue #561)
  hemolysis_redraw.py                溶血フラグ + 再採血の規則 (Issue #3452)
  vitals_thresholds.py               発熱時再検閾値 (Issue #561)
  findings.py                        clinical_findings.yaml の has_finding / finding_threshold / exit_threshold (Issue #4502)
  _nursing_score_thresholds.py       GCS / Braden の計算式の係数 (Issue #637)
  _variability_defaults.py           default CV + qualitative 分布 (Issue #637)
  pediatric_ranges.py                年齢帯別の小児 vital / lab 基準範囲
  avpu.py                            avpu_from_state: 生理状態から導く AVPU 意識レベル (Issue #4003)
  _loc_thresholds.py                 AVPU の灌流帯の閾値と確率 (Issue #637)
  ventricular_rate.py                不整脈入院の心室レート。例: レートコントロールで低下する RVR 伴う AF (Issue #3274)
  true_labs.py                       patient_true_labs + relate_egfr_to_creatinine: 検査の真値と報告する eGFR (Issue #4143)
  _reference_models.py               lab_aliases / lab_constants / nursing_scores の Pydantic model
  reference_data/
    lab_aliases.yaml                 canonical lab-name alias
    order_routing.yaml               lab リスト要素の画像 / 構成検査 / オーダーなしへの振り分け
    lab_constants.yaml               検査ごとの単位 / CV / 桁数 / 限界値 / 基準値 / パニック値 (Issue #2302)
    lab_panels.yaml                  panel → components
    fluid_balance.yaml               fluid_balance_model.py のパラメータ (腎 / ループ利尿 / 摂取 / feedback)
    iv_intake.yaml                   量を書いていない IV 用量の量、iv_intake.py が読む (Issue #4888)
    hemolysis_redraw.yaml            溶血フラグ・再採血する検査項目・再採血までの遅れ (hemolysis_redraw.py)
    medication_effect_washout.yaml   中止後も薬が検査値に作用する日数 (Issue #4178)
    medication_effect_onset.yaml     コース開始から検査値への作用が全量になるまでの日数 (Issue #4274)
    medication_effect_reversal.yaml  オーダーが他の薬の検査値への作用をなくす薬 (Issue #4306)
    anticoagulation_indications.yaml 治療域の行を選ぶ適応 (Issue #4372)
    microbiology.yaml                organism + susceptibility カタログ
    nursing_scores.yaml              NEWS2 / GCS / Braden / Morse band
    pediatric_reference_ranges.yaml  年齢帯別の小児 vital + lab 範囲
    clinical_findings.yaml           バイタルの所見: 閾値・側・閾値を含むか・小児規則・解除マージン (Issue #4502)
  SPEC.md                            拡張設計参考 (runtime data ではない)
```

**`audit.py` は存在しない** — 検証は load 時
(`MicrobiologyConfig` model) と下記 test で担保。

## Enricher 配線

[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
で登録:

- **`nursing`** — `stage=POST_RECORDS`, `order=20`, always-on。entry
  は `clinosim.modules.observation.nursing_enricher.enrich_nursing`。
  各 vital record に GCS を、完全な vital セット (`nursing_scores.yaml` の
  `news2.required_inputs` が全て記録されたもの。体温のみの再測定や HR/SpO2
  モニタ行は対象外、Issue #3644) に NEWS2 を埋め、日次 Braden + Morse を生成。

[`clinosim.modules.nursing`](../nursing/README.ja.md) が登録する
`nursing_assignment` enricher (POST_ENCOUNTER order=94) は別 enricher。
両者は `0x4E55` sub-seed offset を共有するが、異なる id (`patient_id` /
`encounter_id`) を key にし異なる stage で動くため衝突しない。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Enricher registry | [`clinosim/simulator/enrichers.py:228`](../../simulator/enrichers.py) | POST_RECORDS `nursing` 登録。 |
| Lab pipeline | [`clinosim/simulator/lab_pipeline.py`](../../simulator/lab_pipeline.py) | 発注 lab ごとに `generate_lab_result` を呼び出す。 |
| Vitals pipeline | [`clinosim/simulator/vitals_pipeline.py`](../../simulator/vitals_pipeline.py) | `fluid_balance.py` + `oxygenation.py` 閾値を消費。 |
| Inpatient / outpatient / emergency / daily_loop / unknown_condition | [`clinosim/simulator/*.py`](../../simulator/) | lab canonicalisation / 結果生成を消費。`inpatient.py` / `emergency.py` が培養オーダーごとに `culture_results` で結果を出す。 |
| Order module | [`clinosim/modules/order/panel_grouping.py`](../order/panel_grouping.py) | 同じ `lab_panels.yaml` を FHIR DiagnosticReport のグルーピング (LOINC・表示名・最小 component 数) に使う (Issue #2332)。 |
| HAI lab lift | [`clinosim/modules/hai/lab_lift.py`](../hai/lab_lift.py) | lift した WBC / CRP 値を `determine_flag` + `round_to_precision` で再 flag / 再 rounding。 |
| Monitoring enricher | [`clinosim/modules/monitoring/enricher.py`](../monitoring/enricher.py) | 注入 monitoring lab に `canonical_lab_name`, `generate_lab_result`, `get_lab_unit`, `determine_flag` を使用。 |
| Antibiotic module | [`clinosim/modules/antibiotic/__init__.py`](../antibiotic/__init__.py) | regimen coding のため `antibiotic_loinc_lookup` を消費。 |
| 退院基準 | [`clinical_course/discharge_criteria.py`](../clinical_course/discharge_criteria.py) | `DISCHARGE_CRITERIA` の心室レートの項目 (`ventricular_rate_blocks_release`、`ventricular_rate_keeps_at_ceiling`)。日次ループはフラグを `is_ventricular_rate_uncontrolled` で求める (Issue #4142)。 |

## テスト

```bash
pytest tests/unit -k "observation or nursing or microbiology" -q
```

Coverage cluster: 複数 test file が lab flag rule、看護スコア、
microbiology YAML validation、pre-analytical error rate を exercise。
`tests/unit -k` で上記モジュール名を検索すると個別 file が見つかる。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
