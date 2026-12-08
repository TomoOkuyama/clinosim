---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| An inpatient stay of a patient on maintenance dialysis (Issue #4656) records the hemodialysis sessions of its days, so the weekly rhythm has no gap for the stay the outpatient visits do not cover: on each loop day that is a session day of the patient's weekday pattern (`dialysis_visits.session_days`) a hemodialysis Procedure (`dialysis_acute` of the procedure catalog, the builder the acute-kidney-injury path uses, at its session hour, performed by the stay's attending) is added to the stay's procedures. The admission day holds a session only when the stay surely replaces that day's outpatient session (admitted before the outpatient session's longest end), a day on which the stay already places an acute session gets no second one, and the discharge day (not a loop day) is decided once the discharge time is known (Issue #4662, below). The session sets the dialysis clearance on the physiological state like an acute one (Issue #4663, below). The step draws no random number and a patient not on maintenance dialysis is untouched. | `simulator/inpatient_dialysis.py::maintenance_session` (called from `daily_loop._run_daily_loop` after `renal_replacement_step`); `procedure/engine.py::build_dialysis_session_procedure` | `tests/unit/simulator/test_inpatient_dialysis_4656.py`; `tests/integration/test_inpatient_dialysis_4656.py` |

## ja

| 維持透析を受ける患者の入院 (Issue #4656) は、その日々の血液透析を記録する。外来受診が覆わない入院の間も週のリズムに抜けがない。患者の曜日パターンの透析日 (`dialysis_visits.session_days`) にあたるループの日ごとに、血液透析の Procedure (手技カタログの `dialysis_acute`。急性腎障害の経路が使う同じビルダーで、透析の実施時刻に、入院の主治医が実施) を入院の手技に加える。入院日は、入院がその日の外来透析に確実に代わるとき (外来透析の最長の終了時刻より前の入院) に限って透析を持つ。入院がすでに急性の透析を置く日は 2 回目を置かない。退院日 (ループの日ではない) は退院時刻が決まってから判断する (Issue #4662、下記)。この透析は急性の透析と同じく生理状態に透析クリアランスを設定する (Issue #4663、下記)。乱数は引かず、維持透析でない患者は変わらない。 | `simulator/inpatient_dialysis.py::maintenance_session` (`renal_replacement_step` の後に `daily_loop._run_daily_loop` から呼ぶ); `procedure/engine.py::build_dialysis_session_procedure` | `tests/unit/simulator/test_inpatient_dialysis_4656.py`; `tests/integration/test_inpatient_dialysis_4656.py` |
