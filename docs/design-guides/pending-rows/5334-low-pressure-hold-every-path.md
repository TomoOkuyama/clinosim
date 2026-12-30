---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| A dose of an antihypertensive, beta blocker, diuretic or nitrate (`held_classes` of `low_pressure_hold.yaml`) is charted as held when the latest systolic pressure recorded before it is below `hold_below_systolic` (90 mmHg), whatever the drug's own hold parameters say (Issue #5323). Every place that charts doses or writes the vital signs they are judged on runs the same pass: both inpatient loops once the day's vital signs are recorded (over the doses since the day before, because the midnight round may be charted before midnight), the triage enricher when it adds the emergency department arrival vital signs, the daily loop again after the terminal course has rewritten the last hours before a death, and an emergency department visit that is not admitted, on its own one-time doses (Issue #5334). The pass draws nothing. | `modules/drug_safety/vital_holds.py::apply_vital_holds`, `apply_arrival_vital_holds`, `doses_to_judge`, `load_low_pressure_hold_rules`; data `modules/drug_safety/reference_data/low_pressure_hold.yaml` | `tests/unit/modules/drug_safety/test_low_pressure_hold_5323.py`, `tests/unit/simulator/test_low_pressure_hold_terminal_and_ed_5334.py` |

## ja

| 降圧薬・β遮断薬・利尿薬・硝酸薬 (`low_pressure_hold.yaml` の `held_classes`) の投与は、その前に記録された最新の収縮期血圧が `hold_below_systolic` (90 mmHg) 未満なら、薬ごとの保留条件にかかわらず保留として記録する (Issue #5323)。投与を記録する場所と、判定の根拠になるバイタルを書く場所は、すべて同じ判定を通す。2 つの入院ループはその日のバイタルを記録した後 (0 時の測定は 0 時より前の時刻で記録されることがあるので、前日以降の投与が対象)、トリアージの enricher は救急外来の来院時バイタルを追加した時、入院ループは死亡前の数時間を終末期の経過が書き換えた後にもう一度、入院にならない救急外来の受診は自分の単回投与に対して判定する (Issue #5334)。この判定は乱数を引かない。 | `modules/drug_safety/vital_holds.py::apply_vital_holds`, `apply_arrival_vital_holds`, `doses_to_judge`, `load_low_pressure_hold_rules`; data `modules/drug_safety/reference_data/low_pressure_hold.yaml` | `tests/unit/modules/drug_safety/test_low_pressure_hold_5323.py`, `tests/unit/simulator/test_low_pressure_hold_terminal_and_ed_5334.py` |
