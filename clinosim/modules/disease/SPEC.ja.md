# disease — 疾患定義とイベントのスケジューリング

> 疾患 YAML のスキーマは、`protocol.py` の `DiseaseProtocol` Pydantic モデル (`extra="forbid"`) である。実装済みの API・ファイル・呼び出し元は [`README.ja.md`](README.ja.md) にある。意図しているがコードがまだモデル化していない振る舞いは、YAML の `planned:` ブロックに保持し、ここでは規定しない。

## 目的
疾患ごとの定義を構造化した YAML データとして管理する。重症度の分布と修飾、臨床経過のアーキタイプ、入院時とモニタリングのオーダー、薬剤ブロック、合併症の規則、目標在院日数、転帰のベンチマーク、ナラティブの文。プロトコルは simulator (encounter・daily loop・退院)、`order`・`diagnosis`・`clinical_course`・`observation`・`document` が使う。

## 入力
- `reference_data/<disease_id>.yaml` の疾患 YAML。読み込み時に `DiseaseProtocol` (`protocol.py`) と `protocol_blocks.py` の入れ子のブロックモデルで検証する
- 重症度の修飾 (`severity.py`) のための人物の記録

## 出力
- `DiseaseProtocol`: 検証済みのプロトコル (`load_disease_protocol`)
- 重症度のカテゴリと連続的な重症度スコア (`severity.sample_severity`)
- `known_disease_ids()` と `disease_yaml_path()` (`__init__.py`)

## 依存
- `clinical_course` (読み込み時に検査する、経過アーキタイプ・アーキタイプ修飾・合併症の語彙)
- `codes` と `locale` (国のキー、参照 ID)

---

## 内部設計

### フォルダ構成

```
modules/disease/
├── SPEC.md
├── README.md / README.ja.md
├── __init__.py                          ← known_disease_ids / disease_yaml_path
├── reference_ids.py                     ← 参照ファイルのアクセサ
├── protocol_blocks.py                   ← 入れ子のプロトコルブロックの型つきモデル (validate_blocks)
├── traits.py                            ← DiseaseTraits (`traits:` ブロック) + traits_of
├── laterality.py, authored_steps.py, discharge_holds.py
├── protocol.py                          ← DiseaseProtocol Pydantic モデル (extra="forbid") + ローダー + import 時の検証
├── severity.py                          ← 重症度のカテゴリ / スコア範囲 / サンプラー / 修飾の語彙
├── acuity.py                            ← 重症度の層ごとの正準の疾患集合
├── localization.py                      ← 国 → YAML のキー、主訴、診療科、目標在院日数
└── reference_data/
    └── <disease_id>.yaml                ← 疾患ごとに 1 つ、平らな 36 ファイル (例: bacterial_pneumonia.yaml,
                                            heart_failure_exacerbation.yaml, hip_fracture.yaml)
```

別のスキーマ YAML はなく、スキーマは `protocol.py` の `DiseaseProtocol` Pydantic モデルである。`pregnancy_complications/`・`neonatal/`・`complications/` のサブディレクトリはない。後述の妊娠と新生児のプロトコルの表は、疾患 YAML として実装されていない設計上の目標である (周産期の分娩・新生児・流産の encounter は、代わりに `clinosim/locale/shared/perinatal.yaml` が駆動する)。

### YAML プロトコルのスキーマ

疾患 YAML の正本は `protocol.py` の `DiseaseProtocol` Pydantic モデルである (`extra="forbid"`: 未知のトップレベルのキーは読み込みで失敗する)。ローダーは検証の前に `metadata:` のヘッダブロックを取り除く。必須のキーは `disease_id`・`icd_codes`・`severity` で、ほかのブロックはすべて任意である。

疾患 YAML は発生率を持たない。population モジュールは、疾患の発生率・季節曲線・危険度の乗数を `locale/<cc>/demographics.yaml` (`disease_incidence`・`seasonal_modifiers`・`disease_risk_multipliers`) からだけ読む。疾患 YAML がかつて持っていた `incidence` ブロックは読まれず、ロケールの値からずれていたため、Issue #4483 で削除した。そこでは、ロケール側に対応物のない項目 (`vaccine_protection`・`time_of_day_pattern`・確率的な `prerequisite`) を `planned.incidence` へ移した。

以下は `reference_data/bacterial_pneumonia.yaml` を切り詰めた写しである (`…` は取り除いた項目)。

意図しているがまだモデル化していない振る舞いの記述データは、トップレベルの `planned:` ブロックの下の、モデル化されたときに置かれるパスに置く (例: `planned: {order_protocols: {trigger_orders: [...]}}`。Issue #4482、設定仕様 2 節)。モデルはそこにどんな内容も受け入れ (`DiseaseProtocol.planned`、`model_dump()` からは除く)、どの生成器のコードもそれを読まない (ガード: `tests/unit/docs/test_configuration_spec_guards.py::test_no_generator_reads_the_planned_block`)。`clinosim.datafiles.planned_keys` / `planned_keys_report` は、ファイルごとにその葉のドット区切りのパスを列挙する。`planned:` の外の未知のキーは、依然として読み込みで失敗する。

```yaml
metadata: {kind: protocol, name: bacterial_pneumonia, source: clinosim}

disease_id: bacterial_pneumonia
chief_complaint: {en: "Fever, cough, dyspnea", ja: "発熱・咳嗽・呼吸困難"}
department: pulmonology
encounter_type: medical          # "medical" | "surgical" | "trauma"
requires_surgery: false
readmission_eligible: true

icd_codes:
  primary: "J18.9"
  variants:
    - {code: "J13", probability: 0.25}
    - …

severity:
  distribution: {mild: 0.30, moderate: 0.55, severe: 0.15}
  modifiers:                       # 条件名は KNOWN_MODIFIER_CONDITIONS にあること
    - {condition: "age >= 75", mild_multiplier: 0.6, severe_multiplier: 1.8}
    - …

initial_state_impact:              # 発症時の状態の変化、重症度ごと (正準の状態変数のみ)
  moderate:
    oxygenation_impairment: 0.16
    inflammation_level: 0.50
    volume_status: -0.20
    …

order_protocols:
  admission_orders:
    labs:       [{test: CRP, urgency: stat}, …]
    imaging:    [{test: Chest_Xray_PA_Lateral, urgency: stat}]
    supportive: [{type: IV_fluid, drug_id: normal_saline, detail: "NS 80-125 mL/h"}, …]
                # supportive の `detail` は 1 つの具体的な指示。"A or B" の代替は書かない。
                # オーダーエンジンは A だけを残し、"<drug A> or <drug B> <dose>" (B は名前 1 つ + 用量)
                # のときだけ用量が A に引き継がれる (Issue #3427)。代わりに 1 つの処置を選ぶ。
  daily_monitoring:                # 読まれるのは labs だけ (オーダーエンジン)。ほかの規則は planned: の下
    labs:   [{test: CRP, frequency: daily}, …]

likelihood_ratios:                 # YAML によっては、これを `diagnostic:` の下に入れ子にする
  chest_xray_consolidation:
    bacterial_pneumonia: {positive_LR: 8.0, negative_LR: 0.3}
    …

expected_lab_distributions:        # 主な入院時の検査名。経過記録の検査経過がこれに従う
  admission: [CRP, WBC, PCT, Albumin, Creatinine, BUN, Glucose, Lactate]

drugs:                             # 役割ごとのブロック、次にロケールごと
  first_line:
    japan:
      - drug_id: ampicillin_sulbactam
        dose: "3g IV q6h"
        route: IV
        renal_adjustment: {eGFR_30_60: "1.5g IV q6h", eGFR_below_30: "1.5g IV q12h"}
        pregnancy_safe: true
    us: […]
  alternative_penicillin_allergy: {_indication_tag: antimicrobial_penicillin_class, japan: […], us: […]}
  escalation: {…}
  discharge_oral: {…}

target_los:
  japan: {mild: {mean: …}, moderate: {mean: 14, sd: 4, min: 8, max: 25}, severe: {…}}
  us:    {mild: {…}, moderate: {mean: 5, sd: 2, min: 3, max: 8}, severe: {…}}

imaging_orders:                    # ImagingOrderSpec
  - {modality: CR, body_site: chest, views: [PA], urgency: routine, clinical_indication: "…", day: 0}

outcome_benchmarks:                # 読まれるもの: 院内死亡率 (daily loop)、30 日再入院 (退院ゲート)
  japan: {in_hospital_mortality: 0.07, thirty_day_readmission: 0.17}
  us: {in_hospital_mortality: 0.05, thirty_day_readmission: 0.18}

course_archetypes:                 # アーキタイプ → 確率 + 日ごとの状態の変化
  smooth_recovery:
    probability: 0.61
    description: "Steady improvement from Day 1-2 after treatment initiation"
    trajectory:                    # 状態変数 → {日: 変化量}
      inflammation_level: {0: 0.05, 1: -0.02, 2: -0.08, 3: -0.08, 5: -0.06, 7: -0.06, 10: -0.04, 14: -0.02}
      …
    order_modifications: {}
    treatment_modifications: {}
    # 任意の `daily_trajectory` (日ごとに記述した SOAP の文) はリゾルバが対応するが、現在は未使用。
    # そこに汎用の文字列があると、日本語の経過記録で組み立てた S/A/P を上書きする (Issue #3400、
    # tests/unit/modules/disease/test_narrative_yaml.py がガード)
  dip_then_recovery:
    …
    order_modifications:           # day_N → add_labs / add_imaging (その日に発注。daily loop)
      day_2:
        add_labs: ["Lactate", "Blood_culture_repeat_x2", "ABG"]
        add_imaging: ["Chest_Xray_portable"]
    treatment_modifications:       # day_N → start / stop (+ stop_action) / complication_treatment
      day_1: {}                    # キーがすべて planned の日は残す (後述)
      day_2:
        start:                     # `all` (全国) と国のスロット (`japan`、`us`) の一方または両方をキーとする。
          all: [{drug_id: norepinephrine, dose: "0.05-0.1 ug/kg/min"}]   # `all` の項目が先 (Issue #3325)
                                   # それ以外の start のキーはプロトコルの検証で失敗する
        # `start` (またはエスカレーションのブロック) に挙げた昇圧薬は、その日には始まらない。記録された MAP が
        # 輸液にもかかわらず低いときに始まり (simulator/vasopressor_initiation.py、Issue #3332)、
        # 2 剤目は昇圧薬が動いている間も低血圧が続くときだけ始まる
      # day_N は代わりに、経過がモデル化する合併症の治療を指名してもよい (Issue #4302):
      #   complication_treatment: {complication: pulmonary_embolism, actions: [start_anticoagulation]}
      # 合併症のハンドラが実行する (処方・経口への切り替え・退院項目は合併症と同じ)。
      # すべての処置は clinical_course の complication_actions.yaml の `treatment_actions` のキー
  # ほかに: plateau_then_recovery, treatment_resistant, gradual_deterioration, sudden_deterioration

archetype_modifiers:
  - {condition: "immune_reactivity < 0.3", effect: {treatment_resistant: …, smooth_recovery: …}}

complications:
  - name: parapneumonic_effusion
    probability_per_day: 0.008
    onset_day_range: [2, 7]
    risk_factors: [{condition: severity_severe, multiplier: 3.0}, …]
    state_impact: {volume_status: 0.05, inflammation_level: 0.03}
    actions: [order_chest_xray, consider_thoracentesis]
    sustained_state:               # 任意: 原因が続く間保持する影響 (Issue #3827)
      coagulation_status: {level: 0.85, driver: inflammation_level, release_below: 0.30, full_days: 3}
    monitoring_labs: [DIC_panel]   # 任意: 合併症が有効な間、朝の検査とともに抽出する検査 (Issue #4175)
  - name: empyema                  # 子は親が有効な間だけ発生する
    parent_complication: parapneumonic_effusion
    probability_given_parent: 0.15
    …

narrative:                         # NarrativeSpec
  hpi_template:                    # HPI の発症 (Issue #3228)
    onset_type: subacute           # injury | acute | subacute | gradual | elective。onset_pattern が空のとき、
                                   # 汎用の発症の文 (narrative_phrases hpi.onset_by_type) を選ぶ
    onset_pattern: {mild: "…", moderate: "…", severe: "…"}   # 任意: 重症度ごとに記述した発症 (JA)
    trigger_options: ["上気道感染後に発症"]   # 文の句。最初のものが発症に続く。急性発症とは書かない (onset_type を使う)
  physical_exam_findings: {smooth_recovery: {day_0: …, day_3: …}}
  discharge_instructions: {follow_up: {en: "…", ja: "…"}, …}

implied_chronic_codes: ["J44"]

planned:                           # 意図しているがモデル化していない。どの生成器のコードも読まない (Issue #4483)
  incidence:
    vaccine_protection:
      pneumococcal: {effectiveness: 0.45, duration_days: 1825}
      …
  expected_lab_distributions:      # 入院時検査の較正目標と、退院時の値
    admission:
      CRP: {unit: mg/L, median: 80, iqr: [30, 150], range: [5, 400]}
      …
    discharge: {…}
  expected_vital_distributions: {admission: {…}}
  drug_interactions:               # 計画中の FHIR DetectedIssue リソースの種
    - {drug_a: Levofloxacin, drug_b: Warfarin, severity: major, effect: "…", action: "…"}
  outcome_benchmarks:              # どのコードもまだ比較しないベンチマークの目標
    japan: {median_los: 14, los_iqr: [10, 18], icu_transfer_rate: 0.07, …}
    us: {…}
  order_protocols:                 # どのコードもまだ評価しない規則 (Issue #4484)
    daily_monitoring:
      vitals: {stable: q4h, unstable: q1h}
      imaging: […]
    trigger_orders:
      spo2_below_90:
        condition: "SpO2 < 90% on supplemental O2"
        actions: [{type: lab, test: ABG}, …]
    discharge_criteria:            # 国ごとの自由記述
      japan: ["Afebrile (< 37.0C) for 48 hours", …]
      us: […]
  course_archetypes:
    treatment_resistant:
      triggers:                    # 日・状態の条件または自由記述・処置名
        - {day: 3, condition: "inflammation_level > 0.5", actions: [escalate_antibiotic, order_ct, …]}
    dip_then_recovery:             # どのコードも読まない日のステップのキー (Issue #4485)
      order_modifications:
        day_3: {add_consult: [infectious_disease]}
      treatment_modifications:
        day_1: {add_fluid: {detail: "Additional crystalloid 1000mL bolus"}}
        day_2: {action: icu_transfer}
  complications:                   # 合併症名をキーとする (Issue #4486、#4155)
    parapneumonic_effusion:
      detection: {test: chest_xray, finding: pleural_effusion}
      cascade: [empyema]
    empyema:
      onset_days_after_parent: [2, 5]
```

YAML によっては `presenting_symptoms` も `planned:` の下に持つ。

`order_protocols` が持つのは、オーダーエンジンが発注するものである。`admission_orders.labs`・`imaging`・`supportive` (`order.engine.place_admission_orders`) と `daily_monitoring.labs` (`order.engine.place_daily_lab_orders`)。trigger orders、自由記述の退院基準 (退院の判断は、国の `care_practice` の基準と `clinical_course/discharge_criteria.py` の名前つきの基準を使う)、そのほかのモニタリングと入院時の項目 (バイタルの頻度・毎日の画像・評価・体液バランス・手技・コンサルト・肺機能検査)、経過アーキタイプの `triggers` は、何も評価しない。これらは `planned.order_protocols` と `planned.course_archetypes.<name>.triggers` に保持する (Issue #4484)。それらの実装は、疾患ごとの、出典つきの、新しい臨床規則の集合である。

経過アーキタイプの日のステップが持つのは、daily loop が実行するものである。`order_modifications.day_N.add_labs` / `add_imaging` (`simulator.daily_loop._add_archetype_workup`) と `treatment_modifications.day_N.start`・`stop`・`stop_action`・`complication_treatment` (`_start_archetype_treatments`、`_stop_archetype_medications`)。そのほかの日のステップのキー (コンサルト・手技・`icu_transfer` などの処置・注記・輸液・輸血・調整・評価) は評価されず、`planned.course_archetypes.<name>.<section>.day_N` に保持する (Issue #4485)。日のキーは、そのブロックが空でも読まれる。最後の `treatment_modifications` または `order_modifications` の日は、すべてのアーキタイプの在院日数の下限を決め (`simulator/inpatient.py`、Issue #4551)、`treatment_modifications` の日は治療反応が始まる日を決め (`clinical_course.engine`)、`order_modifications` の日のキーは、日のステップの ±1 日のゆらぎを決める (`simulator/daily_loop.py`)。したがって、キーがすべて planned の日は `day_N: {}` として残す。空の日にこれらの効果を残すべきかは、挙動を変える別の問いである。

合併症ブロックは `detection` のキーを持たない。合併症を明らかにする検査とそれが示すものは、どのコードもモデル化しない臨床上の意図で (合併症が始まるときに検査を発注するものはない)、`planned.complications.<name>.detection` に保持する。`complications:` はリストなので、合併症の `name` をキーとする (Issue #4486)。ブロックがすでに `monitoring_labs` として引いている検出検査は繰り返さない。同様に `cascade` (ブロックが導きうる後続の合併症)・`onset_days_after_parent`・`note` はどのコードも読まず、`planned.complications.<name>` に保持する (Issue #4155)。子の合併症は、自身の `parent_complication` が指す合併症が有効な間だけ発生し (`clinical_course.engine.evaluate_complications`)、その発症の窓は自身の `onset_day_range` である。planned の `cascade` は、プロトコルが定義しない合併症を指名してもよい (意図であって、生きた参照ではない)。`ComplicationEntry` は `extra="forbid"` を保つため、これらのキーを生きたブロックに書くと読み込みで失敗する。

`implied_chronic_codes` は、入院が表に出す慢性疾患である。疾患の一部の患者だけが持つコードは `simulator/reference_data/implied_chronic_prevalence.yaml` (疾患 → ICD の基本コード → 割合、出典つき) に載せる。各患者は `(patient_id, disease_id, code)` のハッシュから一度だけ抽出し、載っていないコードは全患者が持つ。含意されたコードは、その encounter の問題リストと人物の記録に加えられ、その人物の後の encounter も保持する (Issue #3263)。前向きのループの後に `simulator/chronic_reconcile.py` が、その疾患を挙げなかった以前の encounter より前にある慢性疾患の発症を、その encounter の翌日へ動かし (それを挙げた最初の encounter が上限)、どの encounter も発症と矛盾しないようにする。

一部の YAML が使う、そのほかの任意の `DiseaseProtocol` のフィールド: `diagnostic` (`differential`・`likelihood_ratios`・`diagnosis_progression`・`diagnostic_difficulty`。`confirmation_threshold` は受け付けるが読まない)、`sequela_code`・`minimum_severity`・`external_cause` と `secondary_diagnosis` (入院ごとに抽出する重みつきの ICD-10 コード)、`state_based_discharge`、`admission_route` (`emergency` | `elective`)、`procedure`・`medication_holds`・`causes_myocardial_injury`・`causes_vte`、`acid_base_type`・`chronic_glycemic_control`・`ventricular_rate` (後述)・`antithrombotic_plan` (後述)・`acs_antithrombotic_plan` (急性冠症候群: 経口抗凝固薬を使う患者の入院中の抗血小板薬が drug_safety の `triple_therapy_after_acs` 計画に従う)。`display_name`・`category`・`reimbursement` (DPC / DRG)・`readmission` のブロックはない。再入院は `readmission_eligible` と simulator が駆動する。

各 `medication_holds` の項目は `{drugs: [...], reason: "...", applies_at_discharge: bool}` である。保留はその入院の持参薬を抑え、`applies_at_discharge: true` のときは退院処方を作るときにもう一度適用する (既定、省略時は入院時のみ。例: 急性心不全の経口から静注への利尿薬の変更)。退院時の保留は、最終的な退院処方に含まれない薬剤についてだけ、`safety_skip_log` (`discharge-medication-hold`、退院時刻つき) に記録する。退院時の保留は、患者の持参薬を含め、退院項目のあらゆる出所に適用する (Issue #4221)。`discharge_holds.py` はこの規則を一度だけ述べ (`discharge_hold_drug_keys`)、退院処方から外した持参薬を名指しする (`held_home_medications`)。simulator はそれらを、再開を外来で決める保留中の薬剤として患者の記録に残し、退院時の文書がそれを名指しする (Issue #4243)。退院時に適用される項目は `resume: {after_days, indication}` を持ってもよい (Issue #4288。項目とともに `MedicationHoldSpec` / `HoldResumeSpec` が検証する)。その項目の保留した持参薬は、入院初日から少なくとも `after_days` 日後の最初の外来で、`indication` グループの慢性疾患を持つ患者について再開する (`is_resumption_due`)。持つのは出血性脳卒中の抗凝固薬の項目だけ (49 日、心房細動。2022 AHA/ASA ICH ガイドライン 9.1.3、推奨 4)。Issue #4350: 規則は代わりに `resume: {when: renal_recovered}` (クレアチニンが患者の通常のクレアチニンの 1.5 倍未満になった受診で再開する (Issue #4433。生理プロファイルがなければ入院中の最低クレアチニン)。KDIGO 2012 の AKI の定義をもう満たさない。ただし退院時の腎機能の保留規則がまだその薬剤を保留していれば再開しない。clinosim のモデル上の選択で、ガイドラインは再開の基準を与えない) または `resume: {when: never}` (その薬剤は止めたまま) でもよい。急性腎障害の項目は、`renal_recovered` (メトホルミン・ACE 阻害薬・ARB) と `never` (NSAID) を持つ。

---

### 重症度

`severity.sample_severity(protocol, person, rng)` は `severity.distribution` からカテゴリを抽出する。`severity.modifiers` のうち、その `condition` が人物に成り立つものは、指名するカテゴリの重みに乗じる (`mild_multiplier`・`moderate_multiplier`・`severe_multiplier`)。カテゴリの重みは、既往の種別の修飾の期待乗数 (`clinical_course/reference_data/severity_modifier_expectation.yaml`) で割る。これは疾患の重症度の構成を記述どおりに保つためである。`minimum_severity` 未満のカテゴリの重みは 0 にする。重みを正規化してカテゴリを抽出し、次にそのカテゴリの範囲 (`SEVERITY_SCORE_RANGES`) の中で一様なスコアを抽出する。修飾の条件は重症度修飾のレジストリの名前 (`KNOWN_MODIFIER_CONDITIONS`) でなければならない。未知の名前は読み込みで失敗し、予約された名前は受け付けるが常に偽になる (clinical_course の SPEC を参照)。

### アーキタイプの選択と状態の軌跡

これらは `clinical_course` にあり、ここにはない (`sample_archetype`・`_apply_archetype_modifiers`・`get_daily_directive`・`_interpolate`。[clinical_course の SPEC](../clinical_course/SPEC.ja.md) を参照)。疾患 YAML は入力を与える。`course_archetypes` (確率と `trajectory`: 状態変数 → `{日: 変化量}`、鍵となる日の間を線形に補間し、変化量を現在の状態に加える) と `archetype_modifiers` (有効な修飾は、指名する各アーキタイプの確率に `effect` の変化量を加える。有病の割合が既知の条件では変化量を中心化し、疾患のアーキタイプの構成を記述どおりに保つ。その後、確率を正規化する)。

### population モジュールとの発生率のインターフェース

ロケールの人口統計が発生率の出所である。population モジュールの `generate_monthly_events` は、疾患ごとの年齢・性別別の発生率、季節の修飾、慢性疾患の危険度の乗数を `locale/<cc>/demographics.yaml` (`disease_incidence`・`seasonal_modifiers`・`disease_risk_multipliers`) から読む。disease モジュールは発生率を提供せず、`get_monthly_incidence` の関数もない。疾患に対するワクチンの防御はモデル化していない。ワクチンごとの記述された有効性と持続期間は、疾患 YAML の `planned.incidence.vaccine_protection` に保持する (Issue #4483)。

---

### モジュール間の影響の注記

### → encounter
疾患プロトコルの `order_protocols` は、encounter モジュールが各段階で何を発注するかを定義する。
- `admission_orders` (`labs`・`imaging`・`supportive`) → encounter が ADMISSION の状態に入るとき発注
- `daily_monitoring.labs` → 日々のサイクルの朝の検査
- trigger orders・退院基準・バイタルの頻度・そのほかのモニタリング項目は評価されず、`planned.order_protocols` にある (Issue #4484)

### → diagnosis
- `diagnostic.differential` → ベイズエンジンの初期の事前確率
- `diagnostic.likelihood_ratios` → diagnosis モジュールが使う LR 表
- `diagnostic.diagnosis_progression` → 診断コードが時間とともにどう進むか

### → clinical_course
- `trajectory` を持つ `course_archetypes` → `StateChangeDirective` の生成を駆動
- `archetype_modifiers` → 患者の生理プロファイルで修飾
- 経過アーキタイプの `triggers` は評価されず、`planned.course_archetypes` にある (Issue #4484)
- 経過アーキタイプの日のステップは、`add_labs` / `add_imaging` と `start` / `stop` / `stop_action` / `complication_treatment` だけが評価される。そのほかの日のステップのキーは `planned.course_archetypes.<name>.<section>.day_N` にあり、空にした日は `day_N: {}` として残す (それでも在院日数の下限・治療反応の開始・日のゆらぎを決める。Issue #4485)

### → order
- `drugs.first_line` / `drugs.alternative_*` → 第一選択薬と代替薬。ブロックが `select: one_of` を設定しない限り、第一選択のすべての項目を発注する。設定した場合、項目は優先順の代替となり、入院時の drug-safety ゲートを通った最初のものを与える (`order.engine.first_line_alternative_groups`、Issue #3274)。`duration_days` を持つ非経口の第一選択の項目は、その経口へのステップダウンを指名してもよい (`step_down`: 同じ国の `drugs.discharge_oral` の経口の項目で `duration_days` を持つものの `drug_id`。読み込み時に検証する)。経口薬はコースとともに発注され、コースの最終日の翌日の最初の予定投与から院内で与えられ、退院処方が残りの日数を継続する (`order.step_down`、Issue #4113、喘息の増悪の静注メチルプレドニゾロン)
- `drugs.escalation` → エスカレーション / デエスカレーションの薬剤
- `drugs.discharge_oral` → 退院時の経口への切り替え。項目の用量は常に明記し、プレースホルダにしない。`home_dose: resume` は患者の持参のその薬剤の処方 (用量・経路・頻度) を継続し、`start_dose` (`{dose, route, frequency}` または `{rule: basal_insulin}`) は持参のない患者に開始する。`dose` が空の項目は `start_dose` または `dose_text` を持たなければならない (読み込み時の検証。Issue #3461、#3462)

### → observation
- 状態の軌跡は状態変数がどう変わるかを定義する → observation モジュールがそれを検査値に変換する
- `ventricular_rate` (不整脈の呈示。Issue #3274) → 入院の心拍数は心室の応答に従う。重症度ごとの `presenting_bpm` を、`rate_control_classes` の薬剤の最初の投与まで保ち、その後、`hours_to_control` (経過アーキタイプごと) をかけて `controlled_bpm` まで線形に下げる。各レートは encounter をキーとするハッシュの抽出である (`modules/observation/ventricular_rate.py`)。バイタルはそれと生理から導いたレートのうち高いほうを記録する。レートが `discharge_below_bpm` 以上の間は退院させず、最大在院日数まで 1 日ずつ延長する
- `antithrombotic_plan` (虚血性脳卒中。Issue #3277) → 入院と退院処方の抗血栓療法 (`simulator/antithrombotic_plan.py`)。抗血小板薬と抗凝固薬の `drugs` ブロックを名指しし (`antiplatelet_block`・`anticoagulant_block`。項目は維持用量の `dose`、任意の `loading_dose`、短期の DAPT の 2 剤目の `dapt_addon: true` を持つ)、経口抗凝固薬の適応を示す慢性の ICD-10 の接頭辞 (`oac_indication_codes`。患者自身の慢性疾患とだけ照合する。プロトコルの `implied_chronic_codes` は `implied_chronic_prevalence.yaml` の疾患ごとの割合 (I48 は 22%) を通して届くため、心房細動のない脳卒中患者にはアスピリンが与えられ、抗凝固薬は与えられない)、軽症の脳卒中として扱う重症度 (`dapt_severities`) と `dapt_days`、国ごと (`by_country`) の入院中の開始日 (`antiplatelet_start_day`・`dapt_start_day`・重症度ごとの `anticoagulant_start_day`) を持つ。読み込み時に検証する (すべての国にブロックがあり、すべての重症度に抗凝固薬の開始日がある)。適応のない患者にはアスピリン (負荷量、次いで維持量)、軽症の脳卒中ではさらにクロピドグレルを与える。適応のある患者は、抗凝固薬が始まるまでアスピリン、その後は抗凝固薬だけ。持参の抗凝固薬のある患者には何も追加せず、出血性変化は動いている薬剤を止める。退院処方は抗凝固薬またはアスピリンを持ち (同じ適応で両方は持たない)、入院中の抗凝固薬は患者と encounter の ID のハッシュで決まり、維持量だけである
- 検査オーダーの頻度は、生成されるデータ点の数に影響する

### → population
- 発生率: 疾患 YAML にはなく、population モジュールのライフイベントエンジンがロケールの人口統計から読む (Issue #4483)
- `readmission_eligible` と `outcome_benchmarks.<country>.thirty_day_readmission` → 退院ゲート (`simulator/discharge_gate.py::_evaluate_readmission`) が、ベンチマークの率で 30 日再入院を抽出する。率は最終的な炎症・年齢・慢性疾患の数・見逃された診断で引き上げ、ベンチマークの倍数で頭打ちにする

---

### 妊娠と新生児の病態

妊娠や新生児の病態の疾患 YAML はない。分娩の encounter は `locale/shared/perinatal.yaml` が駆動する。その `complications` ブロックは、妊娠糖尿病 (O24.9、6%)・妊娠高血圧腎症 (O14.9、5%)・前期破水 (O42.9、5%)・切迫早産 (O60.1、10%、37 週未満)・分娩停止 (O64.9、4%、帝王切開のみ) を抽出し、最初の 3 つにバイタル・検査・オーダーを与える。`newborn_conditions` は新生児黄疸 (P59.9、ビリルビンの測定値から導く)・早産児 (P07.3、7%。その 35% に呼吸窮迫症候群 P22.0)・アトピー性皮膚炎 (L20.9、15%) を抽出する。`abortion` は、妊娠のうち流産で終わる割合を年齢別に与える。妊娠中の患者の外来の処方更新は、妊娠中に安全な薬剤に置き換える (`locale/shared/pregnancy_substitutions.yaml`、`simulator/outpatient.py`)。

未実装: 前置胎盤・子宮外妊娠・分娩後出血・妊娠悪阻・新生児敗血症・新生児薬物離脱症候群のプロトコル、妊娠に固有の生理の調整 (心拍数・血圧・生理的貧血)、population モジュールでの月ごとの妊娠合併症の確認。

## 設計メモ
- 新しい疾患の追加 = 新しい YAML のプロトコルファイルの作成。スキーマに従えば、コードの変更は要らない。
- `bacterial_pneumonia.yaml` が参照用の例で、ほかのすべての疾患 YAML は、疾患固有の内容を持つ同じスキーマに従う。
- 状態の軌跡の変化量は、現在の状態への加算で、絶対値ではない。これにより、患者の基準値 (慢性疾患から) が保たれる。
- まだモデル化していない臨床の判断点 (例: 「3 日目に改善なし -> 抗菌薬を変更」) は `planned:` の下に記述し、評価しない。データ駆動の治療変更は `treatment_modifications` の日だけである。
