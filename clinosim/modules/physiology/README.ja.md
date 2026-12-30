# `clinosim.modules.physiology` — 生理 state engine + lab / vital 導出

## 概要

clinosim の隠れ生理 state モデルを所有する — 下流の lab 値、vital
sign、薬物応答が導出元とする軸。患者の
`PatientPhysiologicalProfile` + `ChronicCondition` list から
`initialize_state` が `PhysiologicalState` を構築し、
`apply_state_delta` + `apply_coupling_rules` が state を進行させ、
`derive_lab_values` + `derive_vital_signs` +
`derive_observed_vitals` が或る瞬間の具体的 lab / vital 測定値に
projection する。simulator 外部から見える臨床値はすべてこの state
の projection である「リアリズム core」。

[`clinical_course`](../clinical_course/README.ja.md) は「翌日 state を
どう動かすか」を決定するのに対し、`physiology` は「その state が
現時点の患者 lab / vital にとって何を意味するか」を定義し、
clinical_course が要求する day-scale delta を適用する。

## Scope

- **In scope**: 患者予備能 + 慢性疾患から per-condition 重症度
  scale coupling (CKD、HF、肝硬変、心房細動、asthma、COPD、IHD 等)
  を伴う `PhysiologicalState` 初期化、`apply_state_delta` +
  `apply_coupling_rules` による in-place state 更新、新規入院時の
  `apply_disease_onset` shift、HbA1c 解決 (`hba1c_latent_at` が
  longitudinal latent を読み、`hba1c_from_glycemic_control` は
  protocol override / fallback path)、scenario / medication 起点の
  lab 上昇を単一 edit point で扱うための 2 flag helper
  `scenario_flags_from_protocol(protocol)` /
  `medication_flags_from_context(patient, medication_orders,
  admission_date, current_day)` (AD-57 J5 sibling pattern)、
  44 analyte をカバーする `derive_lab_values(**flags, …)`、
  `derive_vital_signs` (決定論 baseline + physiology delta)、
  `derive_observed_vitals` (同じ vital に測定 noise を付与。体温の日内変動は `derive_vital_signs` に含まれる)、
  cross-module reflection 用 `canonical_state_vars()`、
  `statin_response.py` の statin / ezetimibe による LDL 低下を反映した
  lipid panel (`lipid_panel` / `patient_lipid_panel`)、eGFR 推算式
  `egfr.estimated_gfr(creatinine, age, sex, height_cm, country)`
  (Issue #3019。`locale/<cc>/egfr_equation.yaml`: JP は JSN / Uemura 2014、
  US は CKD-EPI 2021 / bedside Schwartz、どの式も対象外の低年齢では eGFR なし)。
  `observation.true_labs.relate_egfr_to_creatinine` は、全受診経路と
  服薬モニタリング enricher の eGFR を、同時に採血したクレアチニンに
  この式を適用した値として報告する。
- **Out of scope**: 時間軸 trajectory 選択
  ([`clinical_course`](../clinical_course/README.ja.md))、CIF に着地
  する観測値 ([`observation`](../observation/README.ja.md))、疾患定義
  ([`disease`](../disease/README.ja.md))、ordering 規則
  ([`order`](../order/README.ja.md))、FHIR emission
  ([`output`](../output/README.ja.md))。

## Public API

`__init__.py` は空。呼び出し側は `clinosim.modules.physiology.engine`
から直接 import:

```python
from clinosim.modules.physiology.engine import (
    # State
    initialize_state,                 # (profile, conditions, patient_id="") -> PhysiologicalState
    apply_state_delta,                # (state, var, delta) -> None (in place)
    apply_disease_onset,              # (state, severity, initial_impact, acid_base_type="metabolic") -> PhysiologicalState
    apply_coupling_rules,             # (state) -> None (in place)
    update,                           # (state, directive: StateChangeDirective, time_step: timedelta) -> PhysiologicalState
    state_at,                         # (pre, post, fraction) -> PhysiologicalState — 1 ステップのうち fraction の時点の状態。各変数を pre と post の間で線形に (Issue #4546)
    state_during_stay,                # (day_states, admission_datetime, when) -> PhysiologicalState — 入院日の境目の状態から求める、入院中のある時刻の状態 (Issue #4546)
    lab_state_lag,                    # (lab_name) -> timedelta — 結果が採血のどれだけ前の状態を読むか (CRP は 24 時間、他はなし。Issue #4546)
    canonical_state_vars,             # () -> frozenset[str]
    hba1c_from_glycemic_control,      # (glycemic_control) -> float (HbA1c %)
    glycemic_control_from_hba1c,      # (hba1c) -> float — 逆関数 (0-1 に制限)。糖尿病患者の基礎血糖は HbA1c latent でこれを読む (Issue #4547)
    hba1c_latent_at,                  # (patient, when) -> float | None (longitudinal HbA1c latent)
    clamp,                            # (value, lo, hi) -> float
    room_air_saturation,              # (state, baseline_spo2, *, pulmonary_inflammation=True) -> float
    po2_from_saturation,              # (saturation_pct) -> float

    # Flag helper (AD-57 canonical single edit point)
    scenario_flags_from_protocol,     # (protocol) -> {"causes_X": bool, ...}
    medication_flags_from_context,    # (patient, medication_orders, admission_date, current_day) -> {"on_warfarin": bool, "warfarin_effect": float, "ldl_reduction": float}。warfarin_effect はその日の作用の割合 (開始後は作用発現期間で上がり、中止後は washout で下がる、Issue #4178、#4274)

    # 導出
    derive_lab_values,                # (state, sex, age, has_diabetes=False, rng=None, hour=6, **flags,
                                      #  hba1c_latent=None, ldl_reduction=0.0, ldl_latent=None) -> dict[analyte, float]
    lipid_panel,                      # (sex, has_diabetes, has_dyslipidemia, ldl_reduction=0.0, ldl_latent=None) -> {"TC", "HDL", "TG", "LDL"}
    patient_lipid_panel,              # (patient, when=None) -> 在宅薬と LDL latent から求めた lipid_panel(...) (健診用)
    ldl_latent_at,                    # (patient, when) -> float | None (経年の未治療 LDL latent、Issue #4550)
    baseline_creatinine,              # (patient) -> float | None — 普段のクレアチニン: 慢性期の基礎状態の真のクレアチニン (Issue #4179)
    chronic_creatinine,               # (profile, conditions, sex, age) -> float — 同じクレアチニンを profile と問題リストから求める。CKD 病期からの腎予備能の算出が使う (Issue #5347)
    derive_vital_signs,               # (state, baseline: BaselineVitals, timestamp, *, age_months=None, pulmonary_inflammation=True, ventricular_rate=None) -> dict[str, float]
    derive_observed_vitals,           # (state, baseline: BaselineVitals, timestamp, rng, *, age_months=None, pulmonary_inflammation=True, ventricular_rate=None) -> dict[str, float]
    # protocol load 時の YAML 検証 (disease protocol が呼ぶ)
    validate_initial_state_impact,    # (disease_id, initial_state_impact) -> None — 疾患の `initial_state_impact` の state-variable キーの fail-loud check
    validate_complications_state_impact,  # (disease_id, complications) -> None — `complications[].state_impact` への同じ check
)
```

## 決定論

- `ENRICHER_SEED_OFFSETS` にサブ seed 未登録。physiology 関数は
  caller が渡す `rng` に対して純粋。encounter simulator
  (`daily_loop.py`, `inpatient.py`, `outpatient.py`, `emergency.py`,
  `unknown_condition.py`, `vitals_pipeline.py`) と `monitoring`
  enricher が呼び出し前に per-encounter / per-order のサブ RNG を
  導出する。
- **`PhysiologicalState` は `apply_state_delta` /
  `apply_coupling_rules` / `apply_disease_onset` / `update` によって
  in-place mutation される** (後 2 者は同じ instance を返す) —
  immutable ではない。決定論は決定論的 caller + 決定論的 `rng` から
  来るのであり、fresh instance を返す設計からではない。
- **乳酸は急性の灌流低下に追従する (Issue #3962)**:
  `initialize_state` が患者の慢性的な灌流を
  `PhysiologicalState.perfusion_baseline` に記録し、`Lactate` は
  `perfusion_status` がこの基準値を下回った分 (基準値に対する割合) から
  導出する。安定した慢性患者は基準の乳酸のままで、急性の低下で上昇し、
  低下が解消すると基準に戻り、灌流ゼロでは
  `LACTATE_BASELINE_MMOL_L + LACTATE_PERFUSION_SCALE` に達する。
  `initialize_state` を通さずに作った状態は既定の基準値 1.0 のままで、
  従来どおり `1 - perfusion_status` から導出する。
  疾患の発症・経過・合併症が書いた `perfusion_status` の delta は急性の
  低下として `perfusion_acute_offset` に保持され、`apply_coupling_rules` は
  心機能・volume 由来の灌流に上乗せする (上書きしない)。回復の (正の)
  delta は 0 に向けて縮め、`update` は炎症レベルが下がった割合だけ縮める
  ので、低下は感染とともに解消する。`perfusion_relative_to_baseline` は
  慢性の基準値からの低下として灌流を返し、daily loop の shock 判定
  (`critical_care.escalation.is_in_shock`) が使う。
- **`perfusion_status` の読み手 (Issues #4539, #4540, #4541)**: すべての
  読み手は SPEC の表「Readers of `perfusion_status`」のいずれかの区分に
  属する (guard test
  `tests/unit/modules/physiology/test_perfusion_readers_4539.py`)。急性の
  読み手 (AVPU、バイタル測定間隔、退院判定、device の `hypoxia` 適応、
  HR / SBP / DBP、ADL の acuity) は `perfusion_acute_reading` を読む:
  灌流に、基準値が `perfusion_healthy_reference` (同年齢で慢性心疾患の
  ない患者の慢性的な灌流、`PatientPhysiologicalProfile.cardiac_reserve_expected`
  から) を下回る分を加えた値。pH coupling の乳酸アシドーシス項は乳酸と
  同じ低下 `lactate_perfusion_deficit` を読み、呼ばれるたびに加算せず
  `ph_status` の下限として働く (腎性の酸の貯留は従来どおり蓄積する)。
- **カリウム shift 軸 (Issue #4783)**: `potassium_status` は腎機能と pH の項
  では表せない急性のカリウム移動を持つ (糖尿病性ケトアシドーシスの発症時は
  インスリン欠乏で K が細胞外へ出る。インスリン・輸液・アシドーシス補正で
  48 時間以内に 1-2 mmol/L 低下する。ADA/EASD 2024 コンセンサス)。発症時の値と
  経過は疾患 YAML が決め、K は `potassium_status * POTASSIUM_STATUS_SCALE` を
  加える。0 なら何も変わらない。
- **慢性の基準値と急性のずれ (Issue #4542)**: `initialize_state` は慢性の
  腎機能を `PhysiologicalState.renal_baseline` に記録する。`renal_function`
  は読み手が見る値のままで、基準値からの差が急性のずれである。
  `apply_state_delta` は回復の delta を基準値 (灌流 coupling が自ら戻す
  腎前性の低下分を除く) で止め、悪化は全量を加えるので、回復した CKD 患者は
  自宅のクレアチニン (`baseline_creatinine`) で終わり、それを下回らない。
  `anemia_level` と `sodium_status` も同じ規則に従う (Issue #4543。
  `anemia_baseline`、`sodium_baseline`): 自然回復と coupling による貧血の
  回復は CKD の慢性貧血で止まり、慢性の低ナトリウム血症は入院中に補正
  されない。`hepatic_function` (基準値を越えた例が測定されなかった) と
  `cardiac_function` (心不全の入院が日本の退院時灌流基準を満たせず延びた。
  SPEC 参照) はまだ基準値を持たない。対象の軸は `CHRONIC_BASELINE_AXES` にあり、その読み手と区分は SPEC の表
  「Axes with a chronic baseline」にある (guard test
  `tests/unit/modules/physiology/test_chronic_baseline_readers_4542.py`)。
- **退院時の状態を後の受診へ持ち越す (Issue #4544)**: `discharge_carry.py`
  は生存退院時にこれらの軸の急性のずれを記録し (`discharge_state`)、退院
  からの日数につき `half_life_days` ごとに半減させ、1 回の入院が加えた最大の
  ずれを上限として、後のすべての受診が始まる慢性状態に加える
  (`carry_discharge_state`、`reference_data/discharge_carry.yaml`)。再入院時の
  固定の炎症下限と腎機能上限はこれに置き換えた。
- **脱水によるナトリウムは水準である (Issue #4545)**: 脱水
  (`volume_status` が `HYPERNATREMIA_THRESHOLD` 未満) でナトリウムを
  濃縮する coupling は、その上昇分を
  `PhysiologicalState.dehydration_sodium_shift` に保持し、腎前性の低下と
  同じく現在の欠乏に追従する。呼ばれるたびに加算することはなくなり、
  補液で体液が戻ると上昇分も戻る。
- `derive_lab_values` は乱数を引かない。値に載る検査ノイズは lab
  pipeline が入院の RNG から引く。

## 依存

- `clinosim.modules.physiology._coupling_coefficients` — 慢性疾患
  ごとの全 coupling 係数 (`CKD_RENAL_COUPLING`,
  `HF_CARDIAC_COUPLING`, `CIRRHOSIS_HEPATIC_COUPLING`,
  `IHD_CARDIAC_COUPLING` 等)。
- `clinosim.modules.physiology._lab_derivation_thresholds` —
  `derive_lab_values` の 44 analyte を形作る全 scalar 定数
  (baseline と coupling scale)。
- `clinosim.modules.physiology._state_coupling_thresholds` —
  `apply_coupling_rules` が適用する coupling-rule 定数。
- `clinosim.modules.physiology._vital_signs_thresholds` — vital
  baseline coupling + noise SD 定数。
- `clinosim.modules.physiology.dehydration_thresholds` —
  dehydration 起点の BUN / hypernatremia lift を gate する
  `volume_status` 閾値 (Issue #561 canonical anchor)。
- `reference_data/chronic_glycemic_thresholds.yaml` (HbA1c /
  glucose / acid-base scalar) と `reference_data/state_variable_ranges.yaml`
  (state 変数ごとの min / max)。いずれも `@cache` で 1 回 load。
- `clinosim.modules.physiology.statin_response` — 患者の statin
  (強度別) と ezetimibe による LDL 低下率。
  `reference_data/statin_ldl_response.yaml` (`StatinLdlResponse` で
  検証) を読み、`clinosim.codes.drugs` と `clinosim.determinism` を使う。
- `clinosim.modules.observation.engine` — `medication_name`、
  `medications_in_effect` (薬剤 flag 判定)、
  `medication_effect_share` (その日のワルファリンの作用: 開始後の作用発現、中止後の washout、Issue #4178、#4274)。
  `clinosim.modules.observation.pediatric_ranges` — 小児の lab /
  vital scaling (遅延 import)。
- `clinosim.codes.drugs` (`is_same_drug`)、`clinosim.codes.valuesets`
  (`concept_group`, `has_condition`)。
- `clinosim.modules.longitudinal.engine` — `state_at`
  (`hba1c_latent_at` 内で遅延 import)。
- `clinosim.types.clinical` — `PhysiologicalState`,
  `StateChangeDirective`。
- `clinosim.types.patient` — `PatientPhysiologicalProfile`,
  `ChronicCondition`, `BaselineVitals`。
- `numpy` — `np.random.Generator`、`math` (exp / log coupling)。
- `clinosim.modules.observation` — 追加で `carry_vital_centile`, `pediatric_lab_center`, `pediatric_vital_max`（関数内の遅延 import）。
- `clinosim.modules.order.dose_text` — `parse_strength`、`StrengthVariant` (`statin_response.py`、スタチン用量のミリグラム強度、Issue #4507)。

## 定数と設定

- **Coupling 係数** ([`_coupling_coefficients.py`](_coupling_coefficients.py)、
  Issue #637): `initialize_state` が使う慢性疾患 → state 軸の
  全 multiplier。(condition, axis) ごとに引用付きで命名
  (`CKD_RENAL_COUPLING`, `HF_SEVERE_VOLUME_COUPLING`,
  `CIRRHOSIS_COAGULATION_COUPLING`, `AFIB_CARDIAC_COUPLING` 等、
  `severity_score` が閾値を超えたときのみ発火する `*_SEVERE_THRESHOLD`
  split 込)。
- **Lab 導出式** ([`_lab_derivation_thresholds.py`](_lab_derivation_thresholds.py)、
  ~1200 LOC): `derive_lab_values` の全 analyte
  (albumin, ALT, AST, aPTT, BNP, BUN, creatinine, Hb, HbA1c, INR,
  K, lactate, LDL, Na, PT, PLT, WBC …) について baseline /
  coupling scale / clamp 定数。
- **State-coupling 規則定数**
  ([`_state_coupling_thresholds.py`](_state_coupling_thresholds.py))
  — `apply_coupling_rules` が消費する定数 (19 変数の canonical state を臨床的に
  整合させるための軸間 clamp と shift)。
- **Vital 導出式** ([`_vital_signs_thresholds.py`](_vital_signs_thresholds.py))
  — `derive_vital_signs` / `derive_observed_vitals` の coupling +
  noise 定数 (HR, SBP, DBP, RR, SpO₂, 体温)。
- **症状軸** (`sympathetic_activation`, `pain_level`,
  `oxygenation_impairment`, `consciousness_impairment`、Issue #2052):
  vital への coupling と AVPU / pain score の尺度は
  [`_vital_signs_thresholds.py`](_vital_signs_thresholds.py)、OA の慢性疼痛
  baseline は [`_coupling_coefficients.py`](_coupling_coefficients.py)、
  血液ガス定数 (`LAB_REFERENCE_SAO2_PCT`、
  `PCO2_HYPOXIC_HYPERVENTILATION_MMHG`) は
  [`_lab_derivation_thresholds.py`](_lab_derivation_thresholds.py)。日次回復・
  慢性 floor・退院 / 酸素 / エスカレーション規則は [`SPEC.md`](SPEC.md) の
  "Symptom axes" にまとめている。
- **Dehydration 閾値** ([`dehydration_thresholds.py`](dehydration_thresholds.py)、
  Issue #561): モジュール全体で dehydration → BUN /
  hypernatremia 導出を gate する canonical `volume_status` 閾値。
- **YAML data** ([`reference_data/`](reference_data/)):
  `chronic_glycemic_thresholds.yaml` (HbA1c / glucose / acid-base
  scalar) と `state_variable_ranges.yaml` (delta 駆動 state 変数ごとの
  min / max。未記載の変数は `(0.0, 1.0)`)、`statin_ldl_response.yaml`
  (statin 強度ごとの LDL 低下率と ezetimibe 追加分。
  `statin_response.py` が読む)。
- validator `validate_complications_state_impact` +
  `validate_initial_state_impact` (`engine.py`、protocol load 時に
  `disease/protocol.py` から呼ばれる) が非 canonical state 変数を
  参照する YAML entry を捕捉する。

## ディレクトリ構造

```
clinosim/modules/physiology/
  __init__.py                        空
  engine.py                          initialize_state / apply_* / derive_* / flag helper
  _coupling_coefficients.py          慢性疾患ごとの coupling (Issue #637)
  _lab_derivation_thresholds.py      analyte 式定数 (Issue #637)
  _state_coupling_thresholds.py      apply_coupling_rules 定数 (Issue #637)
  _vital_signs_thresholds.py         derive_vital_signs 定数 (Issue #637)
  dehydration_thresholds.py          canonical volume_status 閾値 (Issue #561)
  statin_response.py                 statin / ezetimibe による LDL 低下 (Issue #2917, #2947)
  egfr.py                            estimated_gfr — 血清クレアチニン・年齢・性別 (小児は身長も) から国別の式で eGFR を求める (Issue #3019)
  ckd_anemia.py                      load_ckd_anemia_rules: CKD stage ごとの貧血の持ち上げ幅と、維持透析中の人のヘモグロビン目標 (Issue #4670, #4674)
  chronic_bnp.py                     chronic_bnp_level: 慢性心不全の人の安定時の BNP (NYHA 分類別) (Issue #5327)
  chemo_myelosuppression.py          化学療法サイクル日の骨髄抑制係数 (コースごとの患者感受性から) (Issue #4687)
  neutrophil_count.py                neutrophil_fraction: 白血球数に占める好中球の割合 (絶対好中球数用) (Issue #4688)
  reference_data/
    chronic_glycemic_thresholds.yaml HbA1c / glucose / acid-base scalar
    state_variable_ranges.yaml       state 変数ごとの min / max range
    statin_ldl_response.yaml         statin 強度別 + 追加薬の LDL 低下率 (StatinLdlResponse)
    ckd_anemia.yaml                  CKD stage 別・維持透析の貧血の持ち上げ幅 (ckd_anemia.py)
    chronic_heart_failure_bnp.yaml   NYHA 分類別の安定時の BNP (chronic_bnp.py)
    chemo_myelosuppression.yaml      サイクル日ごとの骨髄抑制の深さと患者感受性の分布 (chemo_myelosuppression.py)
    neutrophil_fraction.yaml         白血球数に占める好中球割合の基準値と炎症による上昇 (neutrophil_count.py)
  SPEC.md                            このエンジンの動作 (state 変数、coupling、導出式、reader 表)
```

**`enricher.py` / `audit.py` は存在しない** — physiology は
encounter simulator が直接呼び、`ModuleAuditSpec` も登録していない。

## Enricher 配線

該当なし — 本モジュールは encounter simulator が直接呼び、
`register_builtin_enrichers` には登録されない。`ENRICHER_SEED_OFFSETS`
にも seed 未登録。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | 入院時に `initialize_state`, `apply_disease_onset`, `apply_state_delta` を呼び出す。 |
| Emergency + outpatient | [`clinosim/simulator/{emergency,outpatient,unknown_condition}.py`](../../simulator/) | `initialize_state`、flag helper、`derive_lab_values` (+ `hba1c_latent_at`)。ED / 外来は `derive_observed_vitals` と `apply_disease_onset` も。 |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | 入院 day ごとに `update` (内部で `apply_coupling_rules`) + `apply_state_delta` で state を進行し、flag helper + `derive_lab_values` で日次 lab を採血時刻の状態から、バイタルサインを各測定時刻の状態から導出 (`state_during_stay`、`lab_state_lag`、Issue #4546)。 |
| Vitals pipeline | [`clinosim/simulator/vitals_pipeline.py`](../../simulator/vitals_pipeline.py) | `derive_observed_vitals` で vitals を emit。pain 定数を `_vital_signs_thresholds.py` から読む (AVPU 定数は `observation/avpu.py` が読む)。 |
| Medication pipeline | [`clinosim/simulator/medication_pipeline.py`](../../simulator/medication_pipeline.py) | `baseline_creatinine`。入院時の在宅薬の腎機能による保留と用量に使う普段のクレアチニン。薬剤の判断は `renal_function` も `renal_reserve` も読まない (Issue #4548)。 |
| Monitoring enricher | [`clinosim/modules/monitoring/enricher.py`](../monitoring/enricher.py) | 慢性薬 monitoring lab 用に flag helper + `derive_lab_values`。 |
| Health checkup | [`clinosim/modules/health_checkup/engine.py`](../health_checkup/engine.py) | `hba1c_latent_at`, `hba1c_from_glycemic_control`, `HBA1C_NONDM_BASE`。健診 LDL には `patient_lipid_panel`。 |
| HAI lab lift | [`clinosim/modules/hai/lab_lift.py`](../hai/lab_lift.py) | `_lab_derivation_thresholds.py` の `WBC_*` 定数を再利用。 |
| Clinical course | [`clinosim/modules/clinical_course/engine.py`](../clinical_course/engine.py) | `canonical_state_vars`。 |
| オーダー発行時の腎機能による用量 | [`clinosim/simulator/{daily_loop,unknown_condition}.py`](../../simulator/) | `baseline_creatinine`。初回投与までに入院中のクレアチニンの結果が無いとき、抗菌薬の腎機能による用量を決める普段のクレアチニン (Issue #4179)。 |
| Discharge rx | [`clinosim/simulator/discharge_rx.py`](../../simulator/discharge_rx.py) | 腎機能による保留では使わない。退院時のクレアチニンを `renal` モジュール経由で読む (Issue #4548)。 |
| Disease protocol 統合 | [`clinosim/modules/disease/protocol.py`](../disease/protocol.py) | load 時に `_validate_*_state_impact` validator を呼ぶ。 |
| 腎機能による薬剤の保留 | [`clinosim/modules/renal/renal_antibiotic_dose.py`](../renal/renal_antibiotic_dose.py) | `egfr.estimated_gfr`。添付文書が eGFR で示す薬に、クレアチニンの eGFR を求める (`estimated_gfr_of_creatinine`、Issue #4548)。 |
| 急性腎障害で保留した薬の再開 | [`clinosim/simulator/helpers.py`](../../simulator/helpers.py) | `baseline_creatinine`。急性腎障害のため退院時に保留した在宅薬を受診で再開するときの基準値 (`_note_baseline_creatinine`、Issue #4433)。 |

## テスト

```bash
pytest tests/unit -k "physiology or i10_stage_physiology" -q
```

個別ファイル:

- [`tests/unit/modules/physiology/test_physiology.py`](../../../tests/unit/modules/physiology/test_physiology.py)
  — state 初期化 + 導出不変量。
- [`tests/unit/modules/patient/test_i10_stage_physiology.py`](../../../tests/unit/modules/patient/test_i10_stage_physiology.py)
  — I10 (高血圧) stage → physiology coupling の regression。

**coverage gap**: `derive_lab_values` の 44 analyte 導出は現状
per-analyte 単体 test ではなく integration test で end-to-end に
カバーしている。新 analyte 追加時は `test_physiology.py` を拡張し、
その analyte の baseline / coupling / clamp 定数が想定方向に発火する
focused check (audit-module の lift-firing-proof に相当) を加える。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
