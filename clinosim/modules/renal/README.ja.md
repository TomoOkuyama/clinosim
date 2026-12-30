# `clinosim.modules.renal` — 腎機能に基づく診療判断 (抗菌薬の腎機能別用量区分・AKI 対応・腎代替療法)

## 概要

入院中に腎機能が左右する診療判断を所有する: 静注抗菌薬の腎機能別用量区分、
急性腎障害 (AKI) への対応、間欠的血液透析。腎臓内科・腎機能別投与の担当者が
一か所で読み、変更できるようにする。`physiology` は腎臓の*状態*
(`renal_function`, `dialysis_clearance`) を、`order` は用量の算術を持ち、
このモジュールはクレアチニンクリアランスやクレアチニンの経過がオーダー・
保留薬・退院・透析に何をもたらすかを決める (Issue #3994、設計
`docs/superpowers/specs/2026-11-28-modular-hooks-design.md` 3.2 節)。
乱数は一切使わない。

## Scope

- **In scope**:
  - `clearance.py` — 一つの Cockcroft-Gault の式 (`cockcroft_gault`、
    Issue #4136)。呼び出し側がそれぞれの係数と端の方針 (`guard`) を渡すので、
    抗菌薬・抗凝固薬の用量と VTE 予防の用量が値を変えずに同じ計算を使う。
  - `dose_tiers.py` — VTE 予防のクリアランス別用量の区間 (`creatinine_series`、
    `dose_periods`、Issue #4200)。記録のクレアチニン結果に対する純関数で、係数と
    CrCl の閾値は `prophylaxis/reference_data/prophylaxis_rules.yaml` に残り、呼び出し側が渡す。
  - `renal_antibiotic_dose.py` — 患者のある時点の Cockcroft-Gault
    クレアチニンクリアランス (`creatinine_clearance`。合併症で始める
    抗凝固薬と共用) と、抗菌薬オーダーの腎機能別用量区分 (オーダーごとに
    初回投与時に一度だけ決める: `apply_renal_dose`, `keeps_first_dose`)。
    区分は `reference_data/renal_antibiotic_dosing.yaml` (薬剤は、その国の
    添付文書でクリアランス別の表を確認できた国についてのみ載せる)。
  - `aki_response.py` — 入院中のクレアチニンへの KDIGO 2012 の AKI 定義の
    適用 (`aki_course`)、検査による AKI 発症日の確定
    (`date_aki_complications`)、AKI 中 (`holds_for_aki`) と乳酸高値中
    (`holds_for_lactate`, `lactate_course`) の保留薬、退院判定とその延長
    (`has_unresolved_discharge_findings`, `discharge_extension_days`)、
    narrative 用に記録 (CIF) へ同じ判定をかける `*_from_records`。規則は
    `reference_data/aki_response.yaml`。
  - `renal_replacement.py` — 内科的対応の後もカリウムまたは総 CO2 が続く
    AKI への間欠的血液透析 (`is_renal_replacement_due`, `start_session`,
    `decay_dialysis_clearance`)。規則は `reference_data/renal_replacement.yaml`。
- **Out of scope**: 腎臓の状態とその結合
  ([`physiology`](../physiology/README.ja.md))、オーダーの用量算術
  ([`order`](../order/README.ja.md))、MAR の保留チェーンと入院時の腎機能による
  保留 (その薬剤一覧 `renal_medication_rules.yaml` と読み込み関数は
  [`drug_safety`](../drug_safety/README.ja.md) のもの、Issue #4207)、高カリウム血症への
  対応 ([`drug_safety`](../drug_safety/README.ja.md))、VTE 予防が
  `cockcroft_gault` に渡す入力 (その年齢・体重・クレアチニン系列・用量期間は
  [`prophylaxis`](../prophylaxis/README.ja.md) に残る)。保留関数 `holds_for_aki`・`holds_for_lactate` と
  `lactate_course` は、それぞれの移動まで `aki_response.py` に残す。

## Public API

`__init__.py` は空。利用側は下線なしのサブモジュールを import する。

```python
from clinosim.modules.renal.clearance import (
    cockcroft_gault,               # (age_years, weight_kg, creatinine_mg_dl, sex, *, age_base, denominator, female_factor, guard) -> mL/min または None
)
from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalDoseContext,              # (results, country, home_creatinine=None) — 用量判断が読む入院中の結果、国、普段のクレアチニン
    RenalAntibioticDosing,         # reference_data/renal_antibiotic_dosing.yaml のモデル
    creatinine_clearance,          # (patient, encounter_id, admission_datetime, at, context) -> mL/min または None
    estimated_gfr_at,              # (patient, at, context) -> mL/min/1.73 m2 または None — creatinine_clearance が読むクレアチニンの eGFR (Issue #4548)
    estimated_gfr_of_creatinine,   # (patient, at, creatinine, country) -> mL/min/1.73 m2 または None — 国の推算式と満年齢による (Issue #4548)
    keeps_first_dose,              # (order, country) -> bool — 添付文書が初回用量を区分と別に定める
    apply_renal_dose,              # (order, patient, admission_datetime, at, context) -> None — オーダーをその場で書き換える
    OralBandDecision,            # (withhold, dose, adjusted) — 退院処方の項目への腎機能による判断 (Issue #4176)
    has_oral_band,            # (drug_id, country) -> bool — 経口の退院時区分がある薬剤か
    has_renal_review_rule,         # (order, country) -> bool — 毎日の腎機能による見直しがオーダーを読むか: 抗菌薬の規則、または経口の区分を持つ薬剤の経口オーダー (Issue #4422)
    oral_band_decision,          # (drug_id, country, dose, per_day, crcl, *, vte=False) -> OralBandDecision または None
    treats_venous_thromboembolism, # (patient, disease_id="") -> bool — 抗凝固薬が静脈血栓塞栓症を対象とし、vte_withhold_max_crcl を適用するかどうか (Issue #4285)
    OralRenalDose,                 # (decision, crcl) — 持参薬の入院時オーダーに対する経口区分の判断 (Issue #4319)
    oral_renal_dose_at_placement,  # (drug_id, dose, per_day, patient, encounter_id, admission_datetime, first_dose_at, context, disease_id="") -> OralRenalDose または None — 退院処方の項目と同じ区分を、オーダーを出す時点で判断する
    oral_withhold_reason,          # () -> str — 区分が入院時に持参薬の投与を見合わせるときに記録する理由
    apply_renal_dose_at_placement, # (order, patient, admission_datetime, first_dose_at, context) -> bool — オーダーを出す時点の判断。初回投与までに結果の出たクレアチニン、無ければ普段のクレアチニンから (Issue #4179)
    has_renal_dose_rule,           # (order, country) -> bool — その国でその薬剤に腎機能による用量 rule がある
    RenalDoseReview,               # (result_datetime, crcl, regimen) — オーダーの用法を変える後のクレアチニン (Issue #4316)
    review_renal_dose,             # (order, patient, admission_datetime, context, *, decided_at, disease_id="") -> RenalDoseReview または None — decided_at より後に結果の出た最新のクレアチニンによる実行中オーダーの見直し。書かれた用法から決める (Issue #4316)。経口の区分のオーダーは入院中の最新のクレアチニンで、投与見合わせを含めて見直す (Issue #4422)
    written_renal_regimen,         # (order) -> dict — 区分が書き換える前の書かれたとおりのオーダーの用法の項目 (Order.renal_written_regimen)
)
from clinosim.modules.renal.aki_response import (
    AkiResponseRules, LactateHoldRules,   # reference_data/aki_response.yaml のモデル
    load_aki_response_rules,            # () -> AkiResponseRules (キャッシュ)
    AkiCourse,                     # 結果ごとの AKI 経過: .is_active, .is_active_at(at), .is_worsening
    aki_course,                    # (results) -> AkiCourse — クレアチニン結果への KDIGO 2012
    date_aki_complications,        # (complications, results, admission_datetime) -> AKI の発症日を検査で確定した合併症
    holds_for_aki,                 # (drug) -> bool
    AkiHoldResume, aki_hold_resume_when,  # AKI 経過が退院時に保留した薬の再開規則 (Issue #4350)
    stay_baseline_creatinine,      # (results) -> float | None — 入院中のクレアチニンの最低値
    is_renal_recovered,               # (creatinine, baseline) -> bool — baseline の ratio 倍未満: AKI の定義を満たさない
    LactateCourse, lactate_course, holds_for_lactate,
    fever_persists,                # (vitals) -> bool
    has_unresolved_metabolic_findings, # (results) -> bool — 腎不全のカリウム・総 CO2
    has_unresolved_discharge_findings, # (course, vitals, results=(), dialysis_recent=False) -> bool
    discharge_extension_days,      # (course, vitals, results=(), dialysis_recent=False) -> int
    findings_unresolved_blocks_release,   # (unresolved) -> bool — 退院基準 (Issue #4142)
    findings_unresolved_keeps_at_ceiling, # (unresolved, los_ceiling, target_los, course, vitals, results=(), dialysis_recent=False) -> bool — target_los + discharge_extension_days まで引き留める
    is_aki_active_from_records,       # (records) -> bool — OrderResult または JSON dict に対して
    fever_persists_from_records,
    has_unresolved_discharge_findings_from_records,
    has_unresolved_metabolic_findings_from_records,
)
from clinosim.modules.renal.renal_replacement import (
    RenalReplacementRules,         # reference_data/renal_replacement.yaml のモデル
    load_renal_replacement_rules,       # () -> RenalReplacementRules (キャッシュ)
    is_indication_present,            # (results) -> bool
    is_renal_replacement_due,         # (day_results, state, *, day, first_indication_day) -> bool
    start_session,                 # (state) -> None — state.dialysis_clearance を設定
    decay_dialysis_clearance,      # (state) -> None — 直近の透析の効果が薄れる
    RenalReplacementStep,          # (first_indication_day, last_session_day, procedure) — その日の対応で変わったもの
    renal_replacement_step,        # (aki, day_results, state, *, day, first_indication_day, last_session_day, patient_id, encounter_id, country, day_start, performer_id) -> RenalReplacementStep
)
```

`renal_replacement_step` は入院日ごとの腎代替療法の対応 (Issue #4140)。
`_run_daily_loop` が高カリウム血症への対応と AKI の経過の後、乳酸の経過の前に
呼び、返された適応日・透析日・処置を入院に反映する。透析が必要な日は、同じ時点で
`state.dialysis_clearance` も設定する (`start_session`)。

## 決定論

該当なし — このモジュールは乱数を引かない。どの関数も入院中の結果・オーダー・
state だけで決まる純関数。seed offset は登録しない。

## 依存

- `clinosim.codes.drugs` — `drug_ref`, `all_drug_ids`, `drug_classes`,
  `drug_key`。
- `clinosim.countries` — `country_code`。
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`。
- `clinosim.fired_counters` — `count` (リファクタリング証明用のカウンタ)。
- `clinosim.locale.i18n` — `t` (用量調整の意図注記)、
  `clinosim.locale.loader` — `load_medication_hold_reasons` (規則モデルの
  保留理由)。
- `clinosim.types.clinical` — `PhysiologicalState`、
  `clinosim.types.encounter` — `Order`, `OrderResult`, `VitalSignRecord`。
- `clinosim.modules.drug_safety.hyperkalemia` — `load_hyperkalemia_rules` (遅延
  import: 透析適応と未解決所見判定のカリウム治療閾値)。
- `clinosim.modules.population.encounter_anthropometry` —
  `encounter_weight_kg` (遅延 import: クリアランスと体重あたり用量に使う、
  受診に記録された体重)。
- `clinosim.modules.observation.engine` — `canonical_lab_name` (`dose_tiers.py`、記録のクレアチニン結果)。
- `pydantic` — 規則モデル (`extra="forbid"`、frozen)。
- `clinosim.modules.procedure.engine` — `build_dialysis_session_procedure`
  (血液透析 1 回の Procedure、Issue #4140)、
  `clinosim.types.procedure` — `ProcedureRecord`。
- `clinosim.modules.order.dose_text` — `parse_strength`、`rewrite_dose`、`StrengthVariant` (`renal_antibiotic_dose.py`、腎用量帯が読み書きする記載強度、Issue #4507)。
- `clinosim.modules.physiology.egfr` — `estimated_gfr` (遅延 import。添付文書が eGFR で示す薬のためにクレアチニンの eGFR を求める、`renal_antibiotic_dose.estimated_gfr_of_creatinine`、Issue #4548)。`clinosim.age_bands` — `age_in_years`。

## 定数と設定

値はすべて `reference_data/` にあり、各ファイルは読み込み時に Pydantic モデルで
検証する。

- [`reference_data/renal_antibiotic_dosing.yaml`](reference_data/renal_antibiotic_dosing.yaml)
  — Cockcroft-Gault のパラメータと、薬剤・国ごとの、確認できた添付文書の
  クリアランス区分 (用量係数、1 日の絶対用量または 1 回 mg、間隔)
  (Issue #3638, #3961, #3971)。同じ表の別の用量の列は `columns` に書く
  (Issue #4063)。`oral_bands` は退院処方の項目の経口の区分を同じスキーマで
  持ち、添付文書が投与対象外とするクリアランスを `withhold_max_crcl` で示す
  (Issue #4176)。
- [`reference_data/aki_response.yaml`](reference_data/aki_response.yaml) — AKI の
  定義 (絶対上昇・比・回復の低下率)、AKI 中に保留する薬剤、乳酸による保留、
  発熱、退院判定の延長上限 (Issue #3281, #3538, #3539, #3637, #3642, #3830)。
- [`reference_data/renal_replacement.yaml`](reference_data/renal_replacement.yaml)
  — 血液透析の適応、1 回の効果とその戻り (Issue #3830、KDIGO 2012 5.1.1)。

## ディレクトリ構造

```
clinosim/modules/renal/
  __init__.py                    空 (サブモジュールを import する)
  clearance.py                   一つの Cockcroft-Gault の式 (係数と端の方針は呼び出し側から)
  dose_tiers.py                  VTE 予防のクレアチニン系列と用量の区間 (Issue #4200)
  renal_antibiotic_dose.py       Cockcroft-Gault クリアランスと抗菌薬の腎機能別用量区分
  aki_response.py                KDIGO の AKI 経過・保留薬・AKI 発症日・退院判定・乳酸経過
  renal_replacement.py           間欠的血液透析の適応・1 回の実施・効果の減衰
  reference_data/
    renal_antibiotic_dosing.yaml  薬剤・国ごとの抗菌薬腎機能別用量区分
    aki_response.yaml             AKI の定義・保留薬・乳酸による保留・退院判定
    renal_replacement.yaml        血液透析の適応・1 回の効果とその戻り
  SPEC.md                        設計リファレンス (実行時には読まない)
```

## Enricher 配線

該当なし — simulator が命令的に呼ぶモジュールで、
`register_builtin_enrichers` には登録しない。

## Output surface (consumers)

| Consumer | Where | Role |
|---|---|---|
| 入院日次ループ | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | 日々の結果の後の `aki_course`、透析の実施とその効果の減衰、退院判定と延長、合併症が始める抗凝固薬のための `creatinine_clearance`。 |
| MAR 生成 | [`clinosim/modules/order/mar.py`](../order/mar.py) | 予定投与の AKI・乳酸による保留 (腎機能による用量はオーダーを出す時点で決める、Issue #4179)。 |
| 退院処方 | [`clinosim/simulator/discharge_rx.py`](../../simulator/discharge_rx.py) | AKI 中・乳酸高値中に退院時に保留する薬剤。経口の退院時区分がある薬剤の項目に対する退院時の `creatinine_clearance` と `oral_band_decision` (Issue #4176)。 |
| 不明病名の経路 | [`clinosim/simulator/unknown_condition.py`](../../simulator/unknown_condition.py) | 支持療法のオーダーを出す時点で決めるための `RenalDoseContext` (普段のクレアチニンを含む) を作る (Issue #4179)。 |
| 抗菌薬 enricher (院内感染) | [`clinosim/modules/antibiotic/enricher.py`](../antibiotic/enricher.py) | HAI の empirical / narrowed order を書くときの `apply_renal_dose`・`keeps_first_dose` (Issue #4019)。 |
| VTE 予防 | [`clinosim/modules/prophylaxis/engine.py`](../prophylaxis/engine.py) | エノキサパリンの腎機能別用量のための `cockcroft_gault` (端を守らない方針、Issue #4136)と、その用量の区間のための `creatinine_series`・`dose_periods` (Issue #4200)。 |
| Narrative | [`clinosim/modules/document/narrative/`](../document/narrative/README.ja.md) | 退院指導と看護の退院行の `*_from_records` 判定。 |
| 退院基準 | [`clinical_course/discharge_criteria.py`](../clinical_course/discharge_criteria.py) | `DISCHARGE_CRITERIA` の未解決所見の項目 (`findings_unresolved_blocks_release`、`findings_unresolved_keeps_at_ceiling`、Issue #4142)。 |
| 日次ループでのオーダー発行 | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | 日次ループが抗菌薬のオーダーを出すときの `has_renal_dose_rule`・`apply_renal_dose_at_placement` (`_decide_dose_at_placement`、Issue #4179)。 |
| すべてのオーダー発行 | [`clinosim/modules/order/renal_placement.py`](../order/renal_placement.py) | 出すオーダーごとの `has_renal_dose_rule`・`apply_renal_dose_at_placement`・`keeps_first_dose` (`decide_renal_dose_at_placement`、Issue #4179)。 |
| 腎機能による用量の見直し | [`clinosim/modules/order/renal_placement.py`](../order/renal_placement.py) | 後のクレアチニンの結果が出たときの実行中オーダーごとの `review_renal_dose` (`renal_dose_changes`、呼び出しは `simulator/daily_loop.py::_review_renal_doses`、Issue #4316)。 |

## テスト

```bash
pytest tests/unit/modules/renal -q
```

このモジュールのテストは
[`tests/unit/modules/renal/`](../../../tests/unit/modules/renal/) にある。
モジュール単位でテストを回すコマンドは
[`tests/README.md`](../../../tests/README.md#run-the-tests-of-one-module)。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
