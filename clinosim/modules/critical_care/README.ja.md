# `clinosim.modules.critical_care` — 臓器サポート (酸素経過・ICU 退室・気道/ショック/ICU 判定)

## 概要

入院中の臓器サポートの判断を所有する: 補助酸素の経過 (開始・中止、増減量、離脱、
人工呼吸と非侵襲的陽圧換気)、ICU 滞在の一般病棟への退室、そして生理状態が気道確保を
要するか・ショックか・ICU 管理を要するかを言う述語。これらは `clinosim/simulator/` の
複数ファイルと `daily_loop.py` に散らばっていたが、このモジュールに集約した
。
device モジュールの抜去規則は ICU 述語と酸素経過をここから読む (Issue #4000)。
乱数を引くのは呼び出し側が渡す generator から引く `oxygen_therapy.o2_for` だけで、
それ以外は乱数を使わない。

## Scope

- **In scope**:
  - `oxygen_course.py` — 入院中の測定を通して引き継ぐ酸素の状態 (`OxygenCourse`:
    オン/オフ・デバイス・流量・人工呼吸期間・NIV 期間)、その開始、増減量
    (`observe`, `resolve`)、離脱、抜管と NIV 離脱の規則 (`is_extubation_due`,
    `is_niv_wean_due`)、流量計の刻み (`round_oxygen_flow`, `device_for_flow`)。規則は
    `reference_data/oxygen_course.yaml`。
  - `icu_step_down.py` — ある入院日に ICU 水準の支持があったか
    (`day_has_icu_support`) と、その記録から導く退室日 (`step_down_day`)。規則は
    `reference_data/icu_step_down.yaml`。
  - `escalation.py` — `is_airway_escalation_needed`, `is_in_shock`, `is_icu_escalation_needed`。
    `PhysiologicalState` の純関数で、6 つの定数は `_critical_care_thresholds.py`。
  - `oxygen_therapy.py` — 室内気 SpO2 の 1 測定に対する酸素療法: 酸素を始める
    目標値 (`o2_target`)、測定ごとの流量とデバイスの決定 (`o2_for`)、その流量での
    記録 SpO2 (`spo2_on_oxygen`)。バイタルのループと終末期経過が呼ぶ
    (`simulator/vitals_pipeline.py` から移した)。
  - `_oxygen_therapy_thresholds.py` — 測定ごとの酸素デバイス選択の閾値
    (`_<topic>_thresholds` の定数モジュール。`oxygen_therapy.py` が読む)。
- **Out of scope**: 昇圧薬・強心薬の離脱と昇圧薬の開始 (`clinosim/simulator/` に残す。
  `vasoactive_support.py` は [`drug_safety`](../drug_safety/README.ja.md) の
  `is_vasoactive_infusion` を読む)、乳酸経過 (専用の移動まで
  [`renal`](../renal/README.ja.md) の AKI 対応と同じファイルに残す)、生理状態と
  `perfusion_relative_to_baseline` ([`physiology`](../physiology/README.ja.md))、測定値を
  引くバイタルのループ (`simulator/vitals_pipeline.py`)、
  これらを呼ぶ日次ループ (`simulator/daily_loop.py`)。

## Public API

`__init__.py` は空。利用側は下線なしのサブモジュールを import する。

```python
from clinosim.modules.critical_care.oxygen_course import (
    OxygenCourse,              # 入院の酸素状態。.resolve(when, room_air_spo2, target, draw, spo2_on_oxygen) -> (on, flow, device, spo2)
    OxygenCourseRules,         # reference_data/oxygen_course.yaml のモデル
    VentilationRules,          # その人工呼吸ブロック
    NivRules,                  # その非侵襲的陽圧換気ブロック
    load_oxygen_course_rules,       # () -> OxygenCourseRules (キャッシュ)
    round_oxygen_flow,         # (flow) -> 流量計に設定する流量、または None
    device_for_flow,           # (flow) -> "nasal_cannula" | "simple_mask" | "non-rebreather"
)
from clinosim.modules.critical_care.icu_step_down import (
    IcuStepDownRules,          # reference_data/icu_step_down.yaml のモデル
    load_icu_step_down_rules,       # () -> IcuStepDownRules (キャッシュ)
    day_has_icu_support,       # (*, physiology_needs_icu, ventilated, vasoactive_infusion, consciousness_levels, oxygen_flows_lpm, icu_complication) -> bool
    step_down_day,             # (transfer_day, support, actual_los, *, died) -> (日 または None, 根拠)
)
from clinosim.modules.critical_care.escalation import (
    is_airway_escalation_needed,  # (state) -> bool — GCS 8 以下相当または難治性低酸素血症
    is_in_shock,               # (state) -> bool — 慢性の基準値に対するショック・分布性ショック
    is_icu_escalation_needed,     # (state) -> bool — 気道・ショック・高流量酸素の必要
)
from clinosim.modules.critical_care.discharge_holds import (  # 退院基準 (Issue #4142)、RNG を使わない
    is_on_ventilator_or_niv,      # (oxygen, day_start) -> bool — day_start 以降に人工呼吸器または NIV
    ventilation_blocks_release, ventilation_keeps_at_ceiling,  # (ventilated) -> bool。上限なく引き留める
    vasoactive_support_blocks_release,  # (on_support) -> bool
    vasoactive_support_keeps_at_ceiling,  # (on_support, los_ceiling, max_los, max_extension_days) -> bool
)
from clinosim.modules.critical_care.oxygen_therapy import (  # Issue #4188
    o2_target,                 # (disease_id) -> 酸素を始める室内気 SpO2 (COPD 増悪は 88、それ以外は 92)
    o2_for,                    # (spo2, disease_id, rng) -> (on, flow, device)。目標未満で rng.uniform を 1 回引く
    spo2_on_oxygen,            # (room_air_spo2, flow, state, disease_id) -> その流量で記録する SpO2
)
```

## 決定論

seed を導出せず、seed offset も登録しない。乱数を引くのは `oxygen_therapy.o2_for` だけで、
目標未満の測定について呼び出し側が渡す generator (バイタルのループでは入院のストリーム、
死亡時は終末期経過のサブストリーム) から流量を `rng.uniform` で 1 回引き、それ以外は
引かない。呼び出し側はその結果を `OxygenCourse.resolve` に渡す。それ以外は乱数を使わない。

## 依存

- `clinosim.datafiles` — `load_data_yaml`。
- `clinosim.fired_counters` — `count` (リファクタリング証明用のカウンタ)。
- `clinosim.modules.physiology.engine` — `perfusion_relative_to_baseline`
  (`escalation.is_in_shock`)。
- `clinosim.modules.observation.oxygenation` — `SPO2_HYPOXEMIA_TRIGGER`、
  `SPO2_SEVERE_HYPOXEMIA` (`oxygen_therapy.py`、Issue #4188)。
- `clinosim.types.clinical` — `PhysiologicalState`。
- `pydantic` — 規則モデル (`extra="forbid"`、frozen)。
- `clinosim.modules.disease.traits` — `traits_of` (`oxygen_therapy.py`、trait `oxygen_target`、Issue #4500)。

## 定数と設定

- [`reference_data/oxygen_course.yaml`](reference_data/oxygen_course.yaml) — 離脱のヒステリシス、
  流量計の刻み、増減量の刻み、人工呼吸と NIV のブロック
  (Issue #3469, #3535, #3556, #3632, #3643, #3705)。
- [`reference_data/icu_step_down.yaml`](reference_data/icu_step_down.yaml) — 最小 ICU 日数と
  ICU 水準の支持の基準 (Issue #3555)。
- [`_critical_care_thresholds.py`](_critical_care_thresholds.py) — 判定述語の 6 定数
  (`MIN_AIRWAY_CONSCIOUSNESS`, `MIN_AIRWAY_OXYGENATION`, `MAX_ICU_SHOCK_PERFUSION`,
  `ICU_DISTRIBUTIVE_SHOCK_INFLAMMATION`, `MAX_ICU_DISTRIBUTIVE_SHOCK_PERFUSION`,
  `ICU_HIGH_FLOW_OXYGENATION`)。`simulator/_daily_loop_thresholds.py` から値を変えずに移した。
  `simulator/reference_data/daily_loop.yaml` の `airway_escalation_hour` (日次ループが判定を記録する時刻) はループ側に残る。
- [`reference_data/oxygen_therapy.yaml`](reference_data/oxygen_therapy.yaml) — 1 測定ごとの酸素
  ディスパッチャの流量の範囲、デバイスの区切り、SpO2 の目標 (Issue #5194)。
  [`_oxygen_therapy_thresholds.py`](_oxygen_therapy_thresholds.py) が読み込む (SpO2 の応答の
  2 つの係数もここにある)。

## ディレクトリ構造

```
clinosim/modules/critical_care/
  __init__.py                       空 (サブモジュールを import する)
  oxygen_course.py                  入院の酸素経過・人工呼吸・NIV・流量計の刻み
  icu_step_down.py                  日ごとの ICU 水準の支持と退室日
  escalation.py                     is_airway_escalation_needed, is_in_shock, is_icu_escalation_needed
  discharge_holds.py                人工呼吸と昇圧薬・強心薬の退院基準 (Issue #4142)
  oxygen_therapy.py                 o2_target, o2_for, spo2_on_oxygen: 1 測定の酸素療法 (Issue #4188)
  _critical_care_thresholds.py      判定の 6 定数
  _oxygen_therapy_thresholds.py     oxygen_therapy.yaml の loader と応答の係数
  reference_data/
    oxygen_course.yaml              離脱・増減量・人工呼吸・NIV の規則
    oxygen_therapy.yaml             デバイスの段階・流量の範囲・SpO2 の目標
    icu_step_down.yaml              ICU 水準の支持の基準と退室の規則
  SPEC.md                           設計リファレンス (実行時には読まない)
```

## Enricher 配線

該当なし — simulator が命令的に呼ぶモジュールで、`register_builtin_enrichers` には登録しない。

## Output surface (consumers)

| Consumer | Where | Role |
|---|---|---|
| 入院日次ループ | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | 日々の生理更新後の気道・ICU 述語、昇圧薬の判断のための `is_in_shock`、測定を通した酸素経過、抜管と NIV の規則、ICU 退室の記録。 |
| 終末期経過 | [`clinical_course/terminal_course.py`](../clinical_course/terminal_course.py) | 死亡直前の測定の酸素経過と `oxygen_therapy`。 |
| バイタル pipeline | [`clinosim/simulator/vitals_pipeline.py`](../../simulator/vitals_pipeline.py) | 測定ごとの酸素経過と `oxygen_therapy`、人工呼吸器・NIV への書き換え。 |
| 不明病名の経路 | [`clinosim/simulator/unknown_condition.py`](../../simulator/unknown_condition.py) | 入院の測定を通した `OxygenCourse`。 |
| デバイス抜去 | [`clinosim/modules/device/device_removal.py`](../device/device_removal.py) | `is_icu_escalation_needed` と人工呼吸・NIV の規則。 |
| 退院基準 | [`clinical_course/discharge_criteria.py`](../clinical_course/discharge_criteria.py) | `DISCHARGE_CRITERIA` の人工呼吸と昇圧薬・強心薬の項目 (`discharge_holds.py`)。日次ループは人工呼吸のフラグを `is_on_ventilator_or_niv` で求める (Issue #4142)。 |

## テスト

```bash
pytest tests/unit/modules/critical_care -q
```

このモジュールのテストは
[`tests/unit/modules/critical_care/`](../../../tests/unit/modules/critical_care/) にある。
モジュール単位でテストを回すコマンドは
[`tests/README.md`](../../../tests/README.md#run-the-tests-of-one-module)。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
