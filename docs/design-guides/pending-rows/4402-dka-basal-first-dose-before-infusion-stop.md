---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| The subcutaneous basal insulin of a resolved diabetic ketoacidosis is first given at the switch, before the intravenous insulin ends (Issue #4402): the basal order placed at the start of the hospital day (`ketoacidosis_subcutaneous_orders`) carries `administer_from` = that time and `first_dose_at_start`, so its first dose is charted at the order time, `overlap_hours` before the infusion, saline and potassium orders end, whatever the daily slot of its frequency; the daily slot follows from the next day (the slots of the switch day within the first-dose spacing are not given). A stay discharged on the day of the switch, which no day-loop MAR call charts, has that dose charted with the transition (staff draw from `ketoacidosis_transition_seed`). One rule for every country. Source: the 2024 ADA / EASD / JBDS / AACE / DTS hyperglycaemic crises consensus report ("an overlap of 1–2 h between the administration of subcutaneous insulin and the discontinuation of intravenous insulin"; basal insulin "initiated at least 1–2 h before cessation of intravenous insulin infusion"). No draw from the stay's stream. | `modules/metabolic/ketoacidosis_transition.py::ketoacidosis_subcutaneous_orders`; `daily_loop.py::_transition_ketoacidosis_to_subcutaneous` (`discharge_day`); `modules/order/mar_schedule.py::first_dose_time`; `seeding.py::ketoacidosis_transition_seed` | `tests/unit/modules/metabolic/test_ketoacidosis_basal_first_dose_4402.py`, `tests/integration/test_dka_basal_before_infusion_stop_4402.py` |

## ja

| 改善した糖尿病ケトアシドーシスの皮下基礎インスリンは、切り替え時点、インスリン静注の終了前に初回投与する (Issue #4402)。病日の開始時点に出す基礎インスリンのオーダー (`ketoacidosis_subcutaneous_orders`) は `administer_from` にその時刻を持ち `first_dose_at_start` とするので、初回投与は投与回数の定時枠によらずオーダー時刻に記録され、インスリン・生理食塩水・カリウムの点滴オーダーが終了する `overlap_hours` 前になる。定時枠の投与は翌日から (切り替え日の初回投与の間隔内の枠は投与しない)。切り替えの日に退院する入院は、その日の投与を日ごとのループが記録しないため、切り替えとともにその投与を記録する (職員の抽選は `ketoacidosis_transition_seed`)。国によらず同じ規則。出典は 2024 年の ADA / EASD / JBDS / AACE / DTS 高血糖緊急症コンセンサスレポート (「an overlap of 1–2 h between the administration of subcutaneous insulin and the discontinuation of intravenous insulin」、基礎インスリンは「initiated at least 1–2 h before cessation of intravenous insulin infusion」)。入院の乱数列からは引かない。 | `modules/metabolic/ketoacidosis_transition.py::ketoacidosis_subcutaneous_orders`; `daily_loop.py::_transition_ketoacidosis_to_subcutaneous` (`discharge_day`); `modules/order/mar_schedule.py::first_dose_time`; `seeding.py::ketoacidosis_transition_seed` | `tests/unit/modules/metabolic/test_ketoacidosis_basal_first_dose_4402.py`, `tests/integration/test_dka_basal_before_infusion_stop_4402.py` |
