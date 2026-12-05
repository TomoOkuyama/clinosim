---
target: docs/design-guides/lab-orders-and-results-spec.md
section: "## 2. True values"
section_ja: "## 2. 真値"
kind: row
---

## en

| A lab result or vital sign of an inpatient day reads the physiological state at its own time, not the state after the whole day's update (Issue #4546). The state moves linearly through each hospital day from its start to its end (day 0 from the admission to midnight, later days midnight to midnight); the admission labs read the presenting state of every disease (the DKA admission bicarbonate below 18 mEq/L included, which a DKA-only trait used to give), the morning labs the state at the draw time, and each vital-sign reading the state at its timestamp (its values, pain score, nursing note and response to oxygen; the day's monitoring schedule and level of consciousness read the current state). CRP reads the state 24 hours before its draw (serum CRP rises above 5 mg/L by about 6 hours and peaks around 48 hours, half-life about 19 hours: Pepys and Hirschfield, J Clin Invest 2003;111:1805-12; the one-day lag is a modelling choice). The HAI lab lift reads the same draw-time state from the stay's state history. | `physiology/engine.py` (`state_at`, `state_during_stay`, `lab_state_lag`), `simulator/daily_loop.py` (`_state_at_time`, `_result_labs`, `_record_bedside_observations`), `simulator/vitals_pipeline.py::_generate_vitals` (`state_at_time`), `hai/lab_lift.py::apply_hai_lab_lift` | `tests/unit/modules/physiology/test_state_at_draw_time_4546.py`, `tests/unit/simulator/test_draw_time_state_4546.py`, `tests/integration/test_dka_hco3_acidotic_band.py` |

## ja

| 入院日の検査結果とバイタルサインは、その日の更新をすべて終えた状態ではなく、それぞれの時刻の生理状態を読む (Issue #4546)。状態は各入院日の始まりから終わりまで線形に動く (0 日目は入院から深夜 0 時まで、以降は 0 時から 0 時まで)。入院時の検査はすべての疾患で来院時の状態を読み (以前は DKA だけの trait が与えていた、DKA の入院時 HCO3 が 18 mEq/L 未満であることも含む)、朝の検査は採血時刻の状態を、バイタルサインの各測定はその時刻の状態を読む (値、疼痛スコア、看護記録、酸素への反応。その日の監視間隔と意識レベルは現在の状態を読む)。CRP は採血の 24 時間前の状態を読む (血清 CRP は約 6 時間で 5 mg/L を超え、約 48 時間でピーク、半減期は約 19 時間: Pepys and Hirschfield, J Clin Invest 2003;111:1805-12。1 日の遅れはモデル化上の選択)。HAI の検査値上乗せは、入院中の状態履歴から同じ採血時刻の状態を読む。 | `physiology/engine.py` (`state_at`, `state_during_stay`, `lab_state_lag`), `simulator/daily_loop.py` (`_state_at_time`, `_result_labs`, `_record_bedside_observations`), `simulator/vitals_pipeline.py::_generate_vitals` (`state_at_time`), `hai/lab_lift.py::apply_hai_lab_lift` | `tests/unit/modules/physiology/test_state_at_draw_time_4546.py`, `tests/unit/simulator/test_draw_time_state_4546.py`, `tests/integration/test_dka_hco3_acidotic_band.py` |
