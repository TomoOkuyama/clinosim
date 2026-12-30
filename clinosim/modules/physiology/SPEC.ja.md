# physiology — 生理状態変数と状態空間

> 英語版 [`SPEC.md`](SPEC.md) の日本語版です。内容は英語版と同じです。リーダー表は英語版のテストが解析するため、英語版が正本です。

## 目的
患者の臨床状態を表す隠れた生理状態変数を定義し、その時間変化を管理し、状態変数から観測値 (検査結果、バイタルサイン) への写像を与える。これは現実性の中核エンジンであり、すべての臨床観測は独立に生成されるのではなく、この状態から導かれる。

このページはコードが実際に行うことを記述する。公開 API とファイル一覧は [`README.ja.md`](README.ja.md) にあり、定数はすべて `_coupling_coefficients.py`、`_state_coupling_thresholds.py`、`_lab_derivation_thresholds.py`、`_vital_signs_thresholds.py`、`reference_data/` にある。

## 入力
- `PatientPhysiologicalProfile` (`patient` モジュールの臓器予備能)、および患者の慢性疾患と `severity_score`、病期: ベースライン状態を作る。
- `clinical_course` からの `StateChangeDirective` (変数ごとの日次の変化量) と、疾患発症の影響 (疾患 YAML の `initial_state_impact`)。
- シナリオと薬剤のフラグ (`scenario_flags_from_protocol`、`medication_flags_from_context`)。

## 出力
- `PhysiologicalState` (`clinosim/types/clinical.py`): すべての状態変数のスナップショット。
- `derive_lab_values(...)` は真の検査値の素の dict を返す (`observation` モジュールが使う)。`derive_vital_signs(...)` と `derive_observed_vitals(...)` はバイタルサインの素の dict を返す。

## 依存
- `patient` (プロファイル、ベースラインのバイタル)、`clinical_course` (日次の変化を駆動)、`observation` (小児の基準範囲、薬剤効果の割合)、`longitudinal` (HbA1c と LDL の潜在値)。

---

## 内部設計

### 状態変数

| 変数 | 範囲 | 説明 | 主な関連検査 |
|---|---|---|---|
| `inflammation_level` | 0.0–1.0 | 0 = 正常、1 = 重篤 | CRP, WBC, PCT, ESR, Albumin, Ferritin |
| `renal_function` | 0.0–1.0 | 1 = eGFR > 90、0 = 無尿 | Creatinine, BUN, eGFR, K, Ca, P, HCO3 |
| `cardiac_function` | 0.0–1.0 | 1 = EF > 60%、0 = ショック | BNP/NT-proBNP、トロポニン (急性時)、EF |
| `hepatic_function` | 0.0–1.0 | 1 = 正常、0 = 不全 | AST, ALT, ALP, GGT, T-Bil, Albumin, PT-INR |
| `anemia_level` | 0.0–1.0 | 0 = 正常、1 = 重度 | Hb, Hct, RBC, MCV, 網赤血球 |
| `coagulation_status` | 0.0–1.0 | 0 = 正常、1 = DIC | PT-INR, aPTT, フィブリノゲン, D-dimer, 血小板 |
| `volume_status` | -1.0–+1.0 | -1 = 脱水、+1 = 溢水 | BUN/Cr 比、尿比重、Na、Hct (血液濃縮) |
| `perfusion_status` | 0.0–1.0 | 1 = 正常、0 = ショック | 乳酸 (`perfusion_baseline` からの急性の低下)、base excess、尿量 |
| `ph_status` | -1.0–+1.0 | -1 = アシドーシス、+1 = アルカローシス | pH, pCO2, HCO3, base excess, アニオンギャップ |
| `sympathetic_activation` | 0.0–1.0 | 0 = なし、1 = 自律神経の最大の亢進 | HR, BP, RR, 体温 |
| `pain_level` | 0.0–1.0 | 0 = なし、1 = 最悪の痛み (NRS ≈ 10 × 値) | 疼痛スコア。0.4 を超えると HR / BP |
| `oxygenation_impairment` | 0.0–1.0 | 0 = ガス交換正常、1 = 重度の低酸素血症 | SpO2, pO2, RR, HR, pCO2 (過換気) |
| `consciousness_impairment` | 0.0–1.0 | 0 = 清明、1 = 反応なし | AVPU (→ GCS, NEWS2, Braden, Morse)、JCS の文言 |
| `respiratory_fraction` | 0.0–1.0 | `ph_status` を代謝性 (0) と呼吸性 (1) の軸に振り分ける | HCO3 と pCO2 |
| `glucose_status` | -1.0–+1.0 | 急性の血糖の駆動 (+ = 高血糖、例: DKA / HHS) | Glucose |
| `sodium_status` | -1.0–+1.0 | - = 低ナトリウム血症、+ = 高ナトリウム血症 | Na, Cl, Ca |
| `anion_gap_status` | -1.0–+1.0 | -1 = 非アニオンギャップ性の高クロール血症、+1 = 高アニオンギャップ性アシドーシス | Cl (アニオンギャップ) |
| `potassium_status` | -1.0–+1.0 | 急性のカリウム移動: + = 細胞外への流出 (インスリン欠乏)、- = インスリン・輸液・アシドーシス補正による細胞内移動と尿中排泄 (Issue #4783) | K |
| `respiratory_depression` | 0.0–1.0 | オピオイド・鎮静薬による低換気 (Issue #2154) | RR |

上の 19 変数が `engine.canonical_state_vars()` の返す正準の集合で、範囲は `reference_data/state_variable_ranges.yaml` にある。`PhysiologicalState` は `glycemic_control: float | None` (慢性の糖尿病の血糖管理。変化量で動く軸ではない) も持つ。

血糖の規則 (Issue #4547): 糖尿病患者のベースラインの空腹時血糖は `dm_best + (1 - control) * dm_span` (`chronic_glycemic_thresholds.yaml`、122 と 150 mg/dL) である。`control` は、設定されていればプロトコルが強制する `glycemic_control` (DKA / HHS)、なければ受診時の患者の HbA1c 潜在値から `glycemic_control_from_hba1c` で求めた値 (`hba1c_from_glycemic_control` の逆関数)、それもなければ `default_glycemic_control` である。この直線は、HbA1c 群ごとの ADAG の空腹時血糖 (Wei, Zheng and Nathan, Diabetes Care 2014;37:1048-51) に合わせたもので、HbA1c 6 % で約 122 mg/dL、HbA1c 1 % あたり 24.9 mg/dL である。

カリウムの規則 (Issue #4783): 血清 K は `4.0 + (1 - renal) * 2.2 + max(0, -ph) * 0.8 + potassium_status * 2.5` (`_lab_derivation_thresholds.py`) で、2.5〜8.0 mmol/L に clamp する。`potassium_status` は、腎機能にも pH にも担われないカリウムの部分である。疾患 YAML は糖尿病性ケトアシドーシスに正の発症時の値 (インスリン欠乏による流出。多くの患者は K が正常か高値で受診する) を与え、最初の 2 日間に負へ向かう経過 (インスリン、容量負荷、アシドーシスの補正、尿中排泄) を定め、その後 0 へ戻す。出典は ADA/EASD 2024 の高血糖緊急症のコンセンサス (Umpierrez et al., Diabetes Care 2024;47:1257-1275) で、「入院後 48 時間以内に、DKA、HHS、DKA/HHS 混合の治療中にカリウムは通常 1〜2 mmol/l 低下する」とあり、低カリウム血症 (<3.5 mmol/l) は DKA の入院の約 55 % で起きた。腎機能の項は加算なので、同じ移動でも腎不全では K が高いままになる。0 (他のすべての疾患) では導出は変わらない。

#### 症状軸 (Issue #2052 と後続)

4 つの症状軸は既定が 0 で、`state_variable_ranges.yaml` により範囲に clamp され、0 のときは何も寄与しない。

- **設定元**:
  - 疾患・受診の YAML の `initial_state_impact` (重症度別)
  - `course_archetypes[].trajectory` の変化量
  - 合併症の `state_impact`
  - `initialize_state` の慢性ベースライン (股関節・膝関節症 → `pain_level = 0.1 + 0.8 × severity`)
- **回復**: `natural_recovery_directive` が毎日下げる (`SYMPTOM_AXIS_DAILY_RECOVERY`: 疼痛と交感神経 0.12、酸素化 0.08、意識 0.05)。daily loop は、急性の影響の前に取った慢性ベースライン以上に保つ (`apply_symptom_floor`)。
- **バイタル** (`_vital_signs_thresholds.py`):
  - 交感神経 → 1.0 で HR +35、SBP +30、DBP +15、RR +6、体温 +0.8 °C
  - 疼痛は交感神経の駆動に `0.8 × max(0, pain − 0.4)` を加えるので、軽い・慢性の疼痛は HR / BP を上げない
  - 酸素化 → 1.0 で SpO2 −25、RR +14、HR +20
  - `room_air_saturation()` は SpO2 のバイタルと血液ガスの pO2 (Severinghaus の逆変換) で共有される。酸素化は、CO2 が貯留していなければ pCO2 も下げる (過換気)。`pulmonary_inflammation=False` (小児の上気道炎・中耳炎の受診、Issue #2987) は、炎症が SpO2 を下げないようにする
  - 採血時に酸素投与または人工呼吸器を使っている場合、血液ガスの pO2 は酸素投与下の飽和度に従う (`derive_lab_values(sao2_pct=...)`。daily loop が入院中の酸素投与の経過から `oxygen_saturation_for_lab` で設定する)。これにより、記録された SpO2 98% の隣の血液ガスが 55 mmHg を下回ることはない (Issue #3649)。酸素なし、および酸素開始前の入院日の検査は、room air の値である
- **観測**:
  - 疼痛スコア = max(ノイズの抽選, round(10 × pain_level)) (入院・ED)。外来は設定されていれば記録する。FHIR の LOINC は 72514-3
  - AVPU = 意識 + N(0, 0.12) を V ≥ 0.25、P ≥ 0.5、U ≥ 0.75 に対応させる (入院と ED。診療所の受診では評価しない)
  - 灌流による代替 (Issue #3519): 意識の駆動がないとき、灌流 (急性の読み、Issue #4539) < 0.4 (神経疾患では < 0.6) は入院日 (病日 0) だけ AVPU を下げる。難治性ショック (灌流 < 0.2) は何日目でも下げるので、代償された plateau は傾眠にならない
  - せん妄 (Issue #3519): `delirium_susceptibility` >= 0.3 の患者の AVPU が 2 日以上 Voice か Pain のままだと (`clinical_course/reference_data/delirium_derivation.yaml`)、`delirium` 合併症 (発症、期間、消失。ICD-10-CM / ICD-10 の F05 を副診断とする) を付ける。`clinical_course/delirium.py` 参照
- **判断**:
  - 交感神経 ≥ 0.25、酸素化 > ベースライン + 0.12、意識 ≥ ベースライン + 0.25、または灌流 (急性の読み、Issue #4539) < 0.5 のあいだは退院が安全でない。在院はプロトコルの上限まで延長し、その後 SNF へ退院する
  - 酸素は SpO2 92% (COPD は 88%) を下回ると開始し、記録される SpO2 を上げる
  - ED からの帰宅には、限度内での再評価が必要
  - 合併症のリスク因子は `<axis> <op> <value>` を受け付ける
  - 気道・ICU への escalation は意識 ≥ 0.62 または酸素化 ≥ 0.6

### `perfusion_status` の読み手 (Issues #4539, #4540, #4541)

`perfusion_status` はベースライン + オフセットの変数である。`initialize_state` は入院ごとに 3 つの値を記録する。

- `perfusion_baseline`: 患者の慢性の灌流 (心予備能、心不全 `I50`・虚血性心疾患 `I25`・心房細動 `I48` の慢性の心臓の結合、慢性の容量の状態)。`cardiac × 0.8 + 0.2 (+ 容量の項)`。
- `perfusion_healthy_reference`: 慢性の心疾患のない同年齢の患者の慢性の灌流。`perfusion_healthy_reference(profile)` で、同じ式を euvolemic で、その年齢の平均の心予備能 `PatientPhysiologicalProfile.cardiac_reserve_expected` (patient の `activator.expected_reserve`: 予備能の抽選 `Beta(30, 2)` の平均 `a / (a + b)` = 0.9375 から、40 歳を超えた分の年齢ペナルティ `0.005 × (age − 40)` を引き、下限 0.1) で評価する。慢性の心臓のコードがない患者のベースラインは、この基準の周りに抽選される (予備能の正常なばらつき)。ベースラインがばらつきより下に下がるのは、慢性の心臓のコードがあるときだけである。プロファイルに期待予備能がなければ、患者自身の予備能が基準になる (ばらつきによる不足は生じない)。
- 急性の不足 (`perfusion_acute_offset`、定められた変化量)。

`perfusion_status` のすべての読み手は、次の 4 つの量のどれかを読む。

| 読み | 関数 | 値 |
|---|---|---|
| `level` | 属性 | `perfusion_status` |
| `acute` | `perfusion_acute_reading` | `perfusion_status + max(0, perfusion_healthy_reference − perfusion_baseline)`: 健康な基準を下回る慢性の不足を足し戻すので、慢性の低下は二重に数えられない。ベースラインが健康なばらつきの範囲にある患者は level を読む。基準が記録されていなければ level と等しい |
| `own_baseline` | `perfusion_relative_to_baseline` | `perfusion_status + (1 − perfusion_baseline)`: 1 から、患者自身のベースラインを下回る低下を引いたもの (Issue #3962) |
| `lactate_deficit` | `lactate_perfusion_deficit` | `max(0, perfusion_baseline − perfusion_status) / perfusion_baseline`、0..1 (Issue #3962) |

読み手の 3 つの区分:

- **acute** (急性) の読み手は急性の病態で判断し、急性の低下 (`acute`) を読む。「慢性」とは、その年齢の健康な基準を下回る不足を指し、心疾患のない人の予備能の正常なばらつきではない。ショックの判定と乳酸は、患者自身のベースラインを下回る低下 (Issue #3962) を読み、そのまま維持する。それらの閾値はその読みで決められたためである。
- **chronic** (慢性) の読み手は機能を表し、level (`level`) を読む。慢性の低下はここに含まれるのが正しい。
- **coupling** (結合) の読み手 (結合と速度則) は、出典に基づいて規則ごとに決める。出典なしに level のままにしている規則は「needs source」と記す。

`state` の行は、状態そのものを作る・動かすためだけに値を読むもので、判断ではない。

| 読み手 | 読み | 区分 | 判断と理由 |
|---|---|---|---|
| `clinosim/modules/observation/avpu.py::avpu_from_state` | acute | acute | 灌流による意識レベル (Issue #4539) |
| `clinosim/simulator/vitals_pipeline.py::monitoring_tier` | acute | acute | バイタルの巡回頻度 (Issue #4539) |
| `clinosim/simulator/discharge_gate.py::is_unsafe_for_home` | acute | acute | 低灌流は自宅退院が不安全。SNF への退院と在院の延長 (Issue #4539) |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | acute | acute | 国別の退院基準 `min_perfusion` (Issue #4539) |
| `clinosim/modules/device/engine.py::_evaluate_indications` | acute | acute | 機器の適応 `hypoxia` (Issue #4539) |
| `clinosim/modules/physiology/engine.py::derive_vital_signs` | acute | acute | HR、SBP、DBP: 慢性の level は `BaselineVitals` に入っているので、不足を二重に数えない (Issue #4539) |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | acute | acute | 病日 0 以降の急性疾患による ADL 低下の急性度。酸素化は入院の慢性の下限を超えた分 (Issue #4541) |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | level | chronic | Barthel の灌流による減点 (Issue #4541) |
| `clinosim/modules/critical_care/escalation.py::is_in_shock` | own_baseline | acute | ショックと ICU への escalation (Issue #3962) |
| `clinosim/modules/physiology/engine.py::_add_perfusion_labs` | lactate_deficit | acute | 乳酸 (Issue #3962) |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | lactate_deficit | coupling | `ph_status` の乳酸の項。乳酸が読む不足と同じ。乳酸アシドーシスは乳酸の上昇と低い pH または重炭酸 (Issue #4540) |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | level | coupling | 0.5 未満での腎前性の腎機能低下。level のまま、needs source (Issue #4540) |
| `clinosim/modules/observation/fluid_balance_model.py::urine_mean_ml` | level | coupling | `perfusion_oliguria_below` 未満での乏尿。level のまま、needs source (Issue #4540) |
| `clinosim/simulator/discharge_gate.py::_evaluate_mortality` | level | coupling | `MORTALITY_LOW_PERFUSION_THRESHOLD` 未満での院内死亡の乗数。現在の状態に対する日次のハザード。level のまま、needs source (Issue #4540) |
| `clinosim/modules/clinical_course/complication_risk_conditions.py::STATE_ALIASES` | level | coupling | 合併症のリスク因子 `cardiogenic_shock` と `perfusion_status <op> <n>` (ハザード乗数)。level のまま、needs source |
| `clinosim/modules/device/engine.py::_peak_state_for_encounter` | level | state | 入院中の最悪の状態。`_evaluate_indications` のためにベースラインと基準を持ち越す |
| `clinosim/modules/clinical_course/terminal_course.py::terminal_state` | level | state | 死亡時に灌流を頭打ちにする |
| `clinosim/simulator/emergency.py::ed_treatment_response` | level | state | ED での治療反応 |

疾患アーキタイプの `triggers` (`condition: "perfusion_status < 0.3"`) は、シミュレータでは読まれない。ガードテスト `tests/unit/modules/physiology/test_perfusion_readers_4539.py` は、`clinosim/` の中の `perfusion_status` の読みと 3 つの読み関数の呼び出しをすべて探し、この表に (使っている読みとともに) ないものがあれば失敗する。

pH の結合 (Issue #4540) は 2 つの規則である。乳酸の項は、一致する乳酸と同じく level であり、`min(ph_status, lactic_acid × PH_COMBINED_ACID_SCALE)` という下限を、凝固の結合 (Issue #2237) と同じように現在の不足に追従させて設ける。不足が一定なら、2 回目の呼び出しは何も変えない。腎の酸貯留は速度則のままで、結合を呼ぶたびに加算される (日次の更新ごとと疾患発症時に 1 回)。障害した腎が排泄しない酸が日々蓄積するためで、この速度はモデル上の選択であり出典が要る。定数は変えておらず、その大きさは出典のないモデル上の選択である。

### 慢性ベースラインを持つ軸 (Issues #4542, #4543)

`renal_function` (Issue #4542)、`anemia_level` と `sodium_status` (Issue #4543) は、ベースライン + オフセットの変数である。`initialize_state` は clamp の後に、各患者の慢性の値を一度だけ記録する。

| 軸 | ベースライン | 慢性の寄与 | 回復の方向 |
|---|---|---|---|
| `renal_function` | `renal_baseline` | 腎予備能、CKD (`N18`) | 上 |
| `anemia_level` | `anemia_baseline` | 重症 CKD の貧血 (`CKD_SEVERE_ANEMIA_BUMP`) | 下 |
| `sodium_status` | `sodium_baseline` | 心不全と肝硬変 (`K74`) の希釈性低ナトリウム血症 | 0 へ (0 に向かう軸) |

`hepatic_function` はベースラインを持たない。Issue #4543 の測定では、肝機能が慢性の値を上回って終わった入院は、日本で 0 件、米国で 2 件で、誤差の範囲だったため除いた。`cardiac_function` はまだベースラインを持たない。日本のコホートでは、慢性の心不全・虚血性心疾患・心房細動のある 53 入院のうち 15 入院が、慢性の値を上回る心機能で終わった (心不全の経過が、発症時の不足より多くの回復を定めているため)。しかし、その回復を慢性の値で止めた測定では、日本の心不全の入院が在院上限へ向けて引き延ばされた (在院日数の中央値は、ベースラインのある 18 入院で 29 日、ない 21 入院で 18 日。SNF への退院は 9 件と 5 件)。慢性の心機能にある高齢患者は日本の退院基準 `min_perfusion` 0.8 に届かず (年齢の健康な灌流基準は 78 歳頃から 0.8 を下回る)、経過の利尿は、これらの入院の大半で退院時の容量を −0.7 未満に残す。この軸は、この 2 点が解決してから加える。属性は、すべての読み手が見る値のままである。急性のオフセットは、ベースラインからの距離であり、別には保存しない。したがって、属性を直接設定する書き手 (貧血の輸血、前回の退院から持ち越すオフセット、Issue #4544) は、オフセットも一緒に動かす。

規則 (`engine.py::apply_state_delta`、表 `CHRONIC_BASELINE_AXES`):

- 軸の回復方向の変化量は、急性のオフセットを縮め、回復の目標で止まる。その値を超えて動かすことはない。軸を悪化させる変化量は、そのまま適用する。`sodium_status` の回復方向は、現在の側から 0 へ向かう方向である。慢性の低ナトリウム血症は入院中に補正されない (ベースラインで正常へ向かう変化量は何も変えない)。より深い低ナトリウム血症や高ナトリウム血症はそのまま適用され、その回復はベースラインで止まる。
- 回復の目標はベースラインだが、結合が保持して自分で戻す部分は除く。回復がその部分を二度使うことがないようにするためである。`renal_baseline − prerenal_loss` (灌流の結合による腎前性の低下、Issue #3355) と `sodium_baseline + dehydration_sodium_shift` (脱水の移動、Issue #4545)。
- 日次の自然な貧血の回復 (`clinical_course.natural_recovery_directive`、骨髄の造血) と、炎症性貧血の結合による回復は `anemia_baseline` で止まる。輸血による上昇 (`simulator/inpatient.py`) は治療であり、制限されない。
- オフセットは、経過・合併症・処置・発症の定められた変化量、日次の自然な回復、上に挙げた結合によってのみ変わり、これらは従来どおり相殺される。他の変数を通して減衰することはない (灌流のオフセットは炎症とともに縮む点は変わらない、Issue #3962)。回復経過 (AKI、急性失血性貧血と CKD の貧血、心不全と肝硬変での低ナトリウム血症の補正) の出典を読むまでは、定められた合計と速度が回復の予算である。同じ回復をオフセットに適用し、ベースラインで止める。速度は変えていない。
- `initialize_state` が作らなかった状態にはベースラインがなく (`None`)、従来どおり回復する。

軸のすべての読み手は属性 (`level`) を読む。区分は `perfusion_status` と同じである。**acute** の判断はベースラインを下回る低下を読むべきである。**chronic** の読み手 (検査、薬剤の投与量、腎代替療法の適応) は、慢性の低下が含まれるべき機能そのものを読む。**coupling** の読み手は規則ごとに決め、出典がなければ level のままにする。`state` の行は状態を作る・動かす。`acute_pending` は、まだ level を読んでいる急性の判断を示す。変更すると入院が動くので後続の作業であり、その行に件数を書く。

| 読み手 | 軸 | 読み | 区分 | 判断と理由 |
|---|---|---|---|---|
| `clinosim/modules/physiology/engine.py::_add_renal_labs` | renal_function | level | chronic | Creatinine, BUN, eGFR, K, Na は機能を測る。ベースラインでは、Creatinine は自宅の値 (`baseline_creatinine`) |
| `clinosim/modules/physiology/engine.py::_add_electrolyte_labs` | renal_function | level | chronic | リン、マグネシウム、カルシウムは機能に従う |
| `clinosim/modules/physiology/engine.py::_add_cardiac_labs` | renal_function | level | coupling | トロポニンの腎クリアランスの項。level のまま、needs source |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | renal_function | level | coupling | `PH_RENAL_ACID_RENAL_THRESHOLD` 未満での腎の酸貯留 (速度則) と、それが書く腎前性の低下。level のまま、needs source |
| `clinosim/modules/physiology/engine.py::initialize_state` | renal_function | level | state | 慢性の値と `renal_baseline` を設定する |
| `clinosim/modules/observation/fluid_balance_model.py::intake_is_restricted` | renal_function | level | chronic | 腎の閾値未満での水分制限。慢性腎臓病の患者も制限される |
| `clinosim/modules/observation/fluid_balance_model.py::urine_mean_ml` | renal_function | level | coupling | 排泄能による尿量。level のまま、needs source |
| `clinosim/modules/renal/renal_replacement.py::is_renal_replacement_due` | renal_function | level | chronic | 透析は、適応があり機能が `renal_function_below` 未満のときに必要 |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | renal_function | level | acute_pending | 国別の基準 `min_renal` (米国 0.5、日本 0.6) は「急性の臓器障害なし」の確認だが、慢性の値がそれ以下の患者は決して満たさない。後続の作業 (Issue #4542 が入院を測定した。pull request 参照) |
| `clinosim/simulator/inpatient.py::_finalize_discharge` | renal_function | level | chronic | 退院処方の腎による保留は、退院時の機能を読む |
| `clinosim/simulator/vitals_pipeline.py::_barthel_expected` | renal_function | level | chronic | Barthel の腎による減点 |
| `clinosim/simulator/vitals_pipeline.py::_generate_daily_io` | renal_function | level | coupling | 基礎の尿量。level のまま、needs source |
| `clinosim/modules/clinical_course/complication_risk_conditions.py::STATE_ALIASES` | renal_function | level | coupling | 合併症のリスク因子 `renal_impairment` (0.6 未満)、ハザード乗数。level のまま、needs source |
| `clinosim/modules/physiology/engine.py::_add_blood_count_labs` | anemia_level | level | chronic | Hb と Hct は貧血 (慢性の部分を含む) を測る |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | anemia_level | level | coupling | 0.5 を超える炎症性貧血 (速度則) と、0.2 未満でのその回復 (`anemia_baseline` で止まる)。needs source |
| `clinosim/modules/physiology/engine.py::derive_vital_signs` | anemia_level | level | coupling | 貧血による心拍数の上昇 (`HR_ANEMIA_SCALE`)。慢性の貧血は `BaselineVitals` に入っていないので、level は二重に数えられない。needs source |
| `clinosim/simulator/discharge_gate.py::_check_discharge_ready` | anemia_level | level | chronic | 退院には、輸血の閾値を超える Hb (`discharge_gate.yaml` の `discharge.anemia_below`) が必要。これを下回る慢性の貧血も満たさない絶対的な安全の限度 |
| `clinosim/modules/validator/consistency.py::_check_discharge_hgb` | anemia_level | level | chronic | validator: Hb 7.0 g/dL 未満での生存退院はない |
| `clinosim/simulator/daily_loop.py::_give_transfusion` | anemia_level | level | state | 輸血による上昇 |
| `clinosim/modules/physiology/engine.py::initialize_state` | anemia_level | level | state | 慢性の値と `anemia_baseline` を設定する |
| `clinosim/modules/physiology/engine.py::_add_renal_labs` | sodium_status | level | chronic | Na はナトリウム (慢性の低ナトリウム血症を含む) を測る |
| `clinosim/modules/physiology/engine.py::_add_electrolyte_labs` | sodium_status | level | chronic | クロールとカルシウムはナトリウムに従う |
| `clinosim/modules/physiology/engine.py::apply_coupling_rules` | sodium_status | level | state | 保持して戻す脱水による移動 (Issue #4545) |
| `clinosim/modules/physiology/engine.py::initialize_state` | sodium_status | level | state | 慢性の値を clamp し、`sodium_baseline` を設定する |

ガードテスト `tests/unit/modules/physiology/test_chronic_baseline_readers_4542.py` は、`clinosim/` の中の `CHRONIC_BASELINE_AXES` の軸の読みをすべて探し、この表にないもの、またはこの表がコードにない読み手を挙げているときに失敗する。

### 後の受診へ持ち越す退院時の状態 (Issue #4544)

入院は、急性のオフセットを残して終わることがある。自宅の値より高いままの Creatinine や、低いままの Hemoglobin である。Issue #4544 より前は、次の受診は慢性の状態から再び始まり (未解決の AKI で退院した患者が 1 週間後の診療所で自宅の Creatinine を示した)、再入院には固定値が与えられていた (再入院するすべての患者に、`inflammation_level` 0.05 以上、`renal_function` 0.9 以下)。コードは両方を、前回の退院からの減衰したオフセットに置き換える (`discharge_carry.py`、`reference_data/discharge_carry.yaml`)。

- **生存退院時に記録する** (`discharge_state`。入院の書き戻し `simulator/helpers.py::_deactivate_to_layer1` が呼ぶ): `CHRONIC_BASELINE_AXES` の各軸について、最終状態のベースラインからのオフセットが悪化の方向にあるとき (腎機能は下、貧血は上、ナトリウムはベースラインと 0 の間以外)、そのうち入院が、入院時に持ち越したオフセットを超えて加えた部分。これは `HospitalizationSummary.discharge_state` と、受診の側では本人の `visit_ledger.discharge_states` (シミュレータの帳簿で、CIF には書かない) に保持される。死亡では何も記録しない。
- **慢性の状態から始まるすべての受診に持ち越す** (`carry_discharge_state`、`initialize_state` の直後): 入院 (`simulator/inpatient.py::_admission_state`。予定再入院に限らず、退院後のすべての入院)、原因不明の病態の入院、ED の受診、外来の受診、外来の記録に注入するモニタリング検査、予防接種の受診のバイタル。オフセットは、受診日以前で最後の退院のもので、退院からの日数 (整数) に対して `0.5 ** (days / half_life_days)` を掛け、`window_days` を過ぎれば 0 とする。値はベースライン + オフセット (clamp 済み) である。ベースラインは変わらないので、持ち越した部分の入院中の回復は、他と同じくベースラインで止まる。
- **上限**: ある軸の持ち越しの大きさは、その人の 1 回の入院が単独で加えた最大のオフセット以下である。再入院を重ねて持ち越したオフセットは、最悪の 1 回の入院を超えて積み重ならない (単体テスト `tests/unit/modules/physiology/test_discharge_carry_4544.py`)。
- **持ち越さないもの**: `inflammation_level` (慢性のベースラインがない。固定の再入院の下限は取り除かれ、再入院の炎症は自身の発症から来る)、およびベースラインのない軸。

| 軸 | `half_life_days` | `window_days` | 出典 |
|---|---|---|---|
| `renal_function` | 14 | 90 | window: ADQI 16 コンセンサスレポート (Nat Rev Nephrol 2017, doi:10.1038/nrneph.2017.2) の抄録。AKI は「7 日以内に起こる」低下、CKD は「>90 日の腎疾患の持続」。それより長く続く低下は慢性であり、ベースラインがモデル化する。half-life: モデル上の選択、needs source (Kellum et al. 2017, PMID 27635668 の抄録: AKI の 26.5 % は退院までに回復せず、9.7 % は 7 日目以降に回復した。したがって退院時に未解決の AKI は多いが、退院後の割合は示されていない) |
| `anemia_level` | 60 | 365 | window: Warner et al., JAMA Netw Open 2020;3(9):e2017843 (PMID 32970158) の抄録。重症疾患後の貧血の有病率は 3 か月で 56 %、6 か月で 52 %、12 か月で 45 %。half-life: モデル上の選択、needs source |
| `sodium_status` | 3 | 90 | モデル上の選択、needs source |

---

### 透析患者の Hemoglobin と化学療法による骨髄抑制 (Issues #4670, #4674, #4687, #4688)

- **腎疾患の貧血** (`ckd_anemia.py`、`reference_data/ckd_anemia.yaml`): `initialize_state` は、CKD の問題を持つ人の `anemia_level` を、その問題の病期の上昇量だけ引き上げる。維持透析中の人 (CKD G5 で `Z99.2` の問題があり、フラグ `on_maintenance_dialysis`) は、代わりに透析の上昇量を使う。血算の導出は、性別によらずこのような人を 1 つの登録の Hemoglobin、`maintenance_dialysis_hb_g_dl` (10.9 g/dL。USRDS と JSDT の平均の中間) に置く。抽選しない。
- **化学療法サイクルの骨髄抑制** (`chemo_myelosuppression.py`、`reference_data/chemo_myelosuppression.yaml`): レジメンのプロファイルがサイクルの各日の抑制の深さを与える。患者の感受性 (呼び出し側がコースごとに一度抽選する 2 つの標準正規スコア) が、それを好中球、血小板、その他の白血球数に掛ける係数に変える。`neutrophil_count.py` (`reference_data/neutrophil_fraction.yaml`) は、絶対好中球数のための、白血球数に占める好中球の割合を与える。どちらのモジュールも抽選しない。

---

### ベースライン状態の初期化

`initialize_state(profile, conditions, patient_id="")` は、急性の疾患の前の患者の慢性の状態を作る。

- `renal_function`、`cardiac_function`、`hepatic_function` は、プロファイルの `renal_reserve`、`cardiac_reserve`、`hepatic_reserve` で始まる。
- そのあと各慢性疾患が、その `severity_score` `s` で状態を調整する (係数は `_coupling_coefficients.py`)。乗算の項はすべて乗算で合成し、そのあと 3 つの臓器機能を下限 0.05 に clamp する。

| 疾患 (ICD の接頭辞) | 効果 |
|---|---|
| CKD (`N18`) | `renal_function *= 1 - 0.9 s`。`s > 0.5` のとき: `anemia_level` + `ckd_anemia.yaml` の病期の上昇量 (G4 と G5 は 0.15、維持透析は 0.32、病期のない問題は 0.15)、`ph_status -= 0.1 s` |
| 心不全 (`I50`) | `cardiac_function *= 1 - 0.4 s`。`s > 0.3` のとき: `volume_status += 0.3 s`。`sodium_status -= 0.30 s` |
| 肝硬変 (`K74`) | `hepatic_function *= 1 - 0.5 s`。`coagulation_status += 0.2 s`。`sodium_status -= 0.40 s` |
| 脂肪肝・アルコール使用 (`K76.0`, `F10`) | `hepatic_function *= 1 - 0.9 s` |
| COPD (`J44`) | `ph_status -= 0.05 s`。`respiratory_fraction = 1` |
| 喘息 (`J45`) | `ph_status -= 0.02 s`。`respiratory_fraction = 1` |
| 股関節・膝関節症 (`M16`, `M17`) | `pain_level += 0.1 + 0.8 s` |
| 虚血性心疾患 (`I25`) | `cardiac_function *= 1 - 0.2 s` |
| 心房細動 (`I48`) | `cardiac_function *= 1 - 0.1 s` |
| 甲状腺機能低下症 (`E03`)、糖尿病 | 状態の変化なし (糖尿病は HbA1c と血糖の規則を通して作用する) |

- `perfusion_status` は心機能から設定される (`cardiac * 0.8 + 0.2`)。`perfusion_baseline`、`perfusion_healthy_reference`、3 つのベースライン軸の慢性ベースラインが記録される (上の節参照)。`inflammation_level` は 0.03 (痕跡) で始まり、他のすべての変数は中立の値 (0。`renal_function`、`cardiac_function`、`hepatic_function` はプロファイルが設定する前は 1) で始まる。

そのあと疾患が、その効果を加える。`apply_disease_onset(state, severity, initial_impact, acid_base_type)` は、重症度に応じた疾患の `initial_state_impact` を適用し、シナリオの酸塩基の型から `respiratory_fraction` を設定し (`metabolic` 0、`mixed` 0.5、`respiratory` 1)、結合規則を呼ぶ。`update(state, directive, time_step)` は、directive の日次の変化量を (日の一部である) ステップで縮尺して適用し、炎症が下がった割合だけ急性の灌流のオフセットを縮め、結合規則を呼ぶ。`apply_state_delta` は、各変数を範囲 (`state_variable_ranges.yaml`) に clamp し、上記の慢性ベースラインの規則を適用する。

### 変数間の結合規則

`apply_coupling_rules(state)` は、発症と更新のたびに走る。順序が重要である (定数は `_state_coupling_thresholds.py`)。

1. **灌流** = `clamp(cardiac * 0.8 + 0.2 + volume_effect + perfusion_acute_offset, 0, 1)`。`volume_effect` は、`volume_status` が -0.5 を下回るとき `0.3 * volume_status`、`cardiac_function < 0.5` で +0.5 を上回るとき -0.1。
2. **腎前性の低下**: 腎機能の低下は、現在の灌流の不足に従う。`deficit_loss = max(0, 0.5 - perfusion) * 0.3`。低下は直ちに深まり、灌流が回復すると、保持された低下は呼び出しごとに差の 40 % ずつ減る (`prerenal_loss`)。不足が一定なら、呼び出しは何も変えない。
3. **pH**: `renal_function < 0.3` のとき、`ph_status` は呼び出しごとに `(0.3 - renal) * 0.5 * 0.1` ずつ下がる (腎の酸貯留、速度則)。乳酸の項は、`lactic_perfusion = 1 - lactate_perfusion_deficit` が 0.4 を下回るとき、`min(ph_status, -(0.4 - lactic_perfusion) * 0.6 * 0.1)` という下限を設ける。
4. **凝固** には 2 つの下限がある。炎症が 0.7 を超えるとき `(inflammation - 0.7) * 1.0` (DIC)、`hepatic_function < 0.4` のとき `(0.4 - hepatic) * 1.0`。
5. **貧血**: 炎症が 0.5 を超えると、`anemia_level` は呼び出しごとに `(inflammation - 0.5) * 0.005` 上がる。炎症が 0.2 未満で貧血が 0.05 を超えるときは、呼び出しごとに 0.005 下がり、`anemia_baseline` で止まる。
6. **脱水とナトリウム**: `volume_status` が -0.35 を下回ると、ナトリウムの移動は `(|volume| - 0.35) * 1.2` で、`dehydration_sodium_shift` に保持され、容量が回復すると再び取り除かれる。

### 状態から検査値へ (`derive_lab_values`)

`derive_lab_values(state, sex, age, ...)` は真の値を返す (ノイズなし。HbA1c の測定ノイズ 0.20 だけが、任意の `rng` を使う)。主な式と、`_lab_derivation_thresholds.py` の定数 (`infl` は炎症レベルで、CRP と WBC には任意の医療関連感染の上乗せを加える)。

| 検査 | 式 |
|---|---|
| CRP (mg/L) | `0.3 + 400 * infl^3` |
| WBC (/uL) | infl 0.8 未満では `7000 + 12000 * infl`、それ以上では `max(1500, 7000 + 9600 - (infl - 0.8) * 30000)`。そのあと日内変動の係数 (observation のページ参照) |
| PCT (ng/mL) | `0.03 * exp(7 * infl)` |
| Albumin (g/dL) | `max(1.0, 4.69375 - 2.0 * infl - 1.5 * (1 - hepatic))` |
| Creatinine (mg/dL) | `renal > 0.5` では `base / renal`、それ以外は `base / 0.5 + (0.5 - renal) * 6.5`。`base` は 0.80625 (男性)、0.5859375 (女性) |
| BUN (mg/dL) | `15 / max(renal, 0.1)`。`volume_status < -0.3` のとき `1 + 0.5 * |volume|` を掛ける |
| eGFR | Creatinine に対する国の式 (`egfr.py`。`observation.true_labs` で適用)。エンジン自身の値は仮の `120 * renal` |
| K (mmol/L) | `4.0 + (1 - renal) * 2.2 + max(0, -ph) * 0.8 + potassium_status * 2.5`、2.5〜8.0 |
| Na (mmol/L) | `140 + 14 * sodium_status - 3 * (1 - renal)`、120〜160 |
| BNP (pg/mL) | `15 * exp(2 * (1 - cardiac) + 5 * max(0, volume) * (1 - cardiac))`。慢性心不全の人は `chronic_heart_failure_bnp.yaml` の NYHA 分類別の値に、この式の 15 を超える分を加える (`chronic_bnp.py`、`observation.true_labs` が渡す) |
| AST, ALT (U/L), T-Bil (mg/dL) | `25 / 20 / 0.8` + `hep_injury` x `500 / 400 / 15`。`hep_injury = max(0, 0.7 - hepatic) / 0.7` |
| Hb (g/dL) | `base * (1 - 0.7 * anemia)`。base は 15 (男性) / 13 (女性)、下限 3。Hct = 3 x Hb |
| 乳酸 (mmol/L) | `1.0 + 12 * lactate_perfusion_deficit` |
| HCO3, pCO2, pH | `ph_status` の代謝性の割合に対する代謝性のゲイン 31。呼吸性の割合 (`respiratory_fraction`) に対する呼吸性のゲイン。代謝性の障害には Winter の式による代償 (80 %)、呼吸性の障害には腎による代償 (mmHg あたり 0.35)。pH は Henderson-Hasselbalch から |
| Glucose (mg/dL) | 非糖尿病のベースライン 95。糖尿病のベースライン `122 + (1 - control) * 150`。加えて、血糖状態の駆動 (上向き 1 単位あたり 500、下向き 55)、ストレス (50 * infl)、食後の上昇 |

その他の検査 (トロポニン I と CK-MB、肝酵素の ALP・GGT・TP・LDH、脂質、warfarin 時の PT-INR、凝固系、電解質、HbA1c、血小板、化学療法の骨髄抑制を含む分画) は同じモジュールで導出される。`engine.py` と閾値ファイルを参照。小児の Creatinine、Hb、WBC、ALP は、`observation/reference_data/pediatric_reference_ranges.yaml` の年齢別の小児の区間に縮尺される (`pediatric_lab_scale`)。

薬剤の効果は `medication_flags_from_context` から入る。`on_warfarin` と `warfarin_effect` (その日の効果の割合)、スタチンと ezetimibe による `ldl_reduction`。直接作用型経口抗凝固薬は、モデル上、INR を変えない。ワルファリンを使う患者の INR は、国・年齢・適応の治療域の中央を目標に生成する (`observation.true_labs`、Issue #5141)。

### 状態からバイタルサインへ (`derive_vital_signs`、`derive_observed_vitals`)

`derive_vital_signs(state, baseline, timestamp, ...)` は、患者の `BaselineVitals` から始めて、次を加える (定数は `_vital_signs_thresholds.py`。`perf` は急性の灌流の読み、`symp` は 0.4 を超える疼痛を含む交感神経の駆動)。

| バイタル | 項 |
|---|---|
| 体温 (C) | ベースライン + 炎症による上昇 `3.0 * infl` (infl 0.5 未満では `3.0 * infl^2 / 0.5`) + 日内変動 `-0.3 * cos((hour - 4) * pi / 12)` + `0.8 * symp`。35〜42 |
| 心拍数 | ベースライン + `10 * max(0, T - 37)` + `40 * (1 - perf)` + `15 * anemia` + `55 * max(0, -volume)` + `35 * symp` + `20 * oxygenation`。それと不整脈の心室レートの高い方。40〜180 |
| SBP | ベースライン + `15 * volume` - `40 * (1 - perf)` - `60 * max(0, infl - 0.7)` + `30 * symp`。60〜220 |
| DBP | ベースライン + `8 * volume` - `20 * (1 - perf)` - 分布性の低下の 0.6 倍 + `15 * symp`。30〜130 |
| 呼吸数 | ベースライン + `10 * max(0, -ph)` + `4 * infl` + volume 0.5 を超える分の `8 * (volume - 0.5)` + `6 * symp` + `14 * oxygenation` - 呼吸抑制。下限 8、上限は年齢依存 (成人 45) |
| SpO2 (%) | `room_air_saturation`: ベースライン - infl 0.3 を超える分の `10 * (infl - 0.3)` (肺外の炎症には適用しない) - volume 0.3 を超える分の `5 * (volume - 0.3)` - `25 * oxygenation`。60〜100 |

小児のベースラインの心拍数と呼吸数は、受診時の年齢 (`reference_age_months`) に従う。`derive_observed_vitals` は測定ノイズ (Gauss 分布、SD は体温 0.5、他のバイタル 2.0) を加えて各値を再び clamp する。入院・ED・外来のバイタルが共有する唯一の経路である。

### 時間の扱い

`state_at(pre, post, fraction)` は、2 つの状態のあいだですべての数値変数を線形に補間する。`state_during_stay(day_states, admission_datetime, when)` は、入院中のある時刻の状態を返す (病日 0 は入院から真夜中まで、以降の日は真夜中から真夜中まで。`day_states[k]` は `k` 日目の開始時の状態)。`lab_state_lag(lab_name)` は、CRP に 24 時間の遅れを与え (`CRP_STATE_LAG_HOURS`: 血清 CRP は約 6 時間で 5 mg/L を超えて上がり、約 48 時間でピークになり、半減期は約 19 時間。Pepys and Hirschfield, J Clin Invest 2003;111:1805-12)、他のすべての検査には与えない。daily loop は、1 日の検査をその採血時刻の状態から、各バイタルの測定をその時刻の状態から導く。

### モジュール間の注記
- **observation**: `derive_lab_values` (`true_labs.patient_true_labs` 経由) と `derive_observed_vitals` を呼び、observation のページに書かれた検査ノイズ、フラグ、検体の影響を加える。
- **clinical_course**: 疾患アーキタイプの経過、自然な回復、合併症、処置による `StateChangeDirective` の変化量で状態を駆動する。
- **patient**: 臓器予備能、`BaselineVitals`、慢性疾患を供給する。
- **simulator**: daily loop、退院の判定、バイタルの pipeline が状態を読み (上のリーダー表参照)、治療の効果を状態への変化量として適用する (輸液、輸血、昇圧薬、利尿薬、酸素は、このモジュールの介入関数ではなく、simulator と clinical-course のコードが扱う)。

## 未実装

このページの以前の設計は、コードに無いことをいくつか述べていた。

- 輸液ボーラス、輸血、昇圧薬、利尿薬、挿管の即時の効果を持つ `apply_intervention` 関数、`InterventionEffect` 型、`treatment` モジュール。このような効果は simulator が自分で適用する。
- `DerivedLabValues` と `DerivedVitalSigns` の型 (導出は素の dict を返す)、`apply_circadian_variation` (WBC と体温の日内変動の項だけがある)、WBC・PCT・ESR・Albumin・Creatinine・BNP・乳酸・トロポニンについて検査ごとの上昇・下降の遅れを持つ `get_effective_state_for_lab` (遅れがあるのは CRP だけ)。
- 1 つの変数に複数の慢性疾患があるときは、上の表のとおり乗算で合成する。`condition.category` の名前はなく (コードは ICD の接頭辞で照合する)、初期化時の妊娠によるオフセットはなく (`initialize_state` に妊娠の引数はない)、コルチゾール・鉄・テストステロンの日内リズムもない。
- 小児のベースラインバイタルの関数 (`get_baseline_vitals_pediatric`) と、年齢帯別の小児の検査値補正の関数。小児のベースラインバイタルは patient activator と `observation.pediatric_ranges` から来て、検査の縮尺は 4 つの検査についての `pediatric_lab_scale` である。
- 小児の疾患プロトコル、薬剤の投与量、受診の規則は、このモジュールではなく `disease`、`order`、`encounter` モジュールが所有する。
