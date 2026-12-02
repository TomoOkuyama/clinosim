---
target: clinosim/simulator/README.md
section: "## Dependencies"
section_ja: "## 依存"
kind: item
---

## en

- `clinosim.modules.order.step_down` (Issue #4113) — `step_down_days_left`, the days left at discharge of an oral step-down course begun in hospital (the asthma exacerbation's oral corticosteroid after the IV course), counted by `inpatient._finalize_discharge` from the stay's administrations and passed to `discharge_rx.build_discharge_rx` (`course_days_left`): the `discharge_oral` entry of that drug is prescribed for those days and left off once the course ended in hospital (`discharge.step_down.course_ended_in_hospital`).

## ja

- `clinosim.modules.order.step_down` (Issue #4113) — `step_down_days_left`。院内で開始した経口への切り替えの投与期間 (喘息発作の静注のあとの経口ステロイド) の退院時の残り日数で、`inpatient._finalize_discharge` が入院中の投与記録から数え、`discharge_rx.build_discharge_rx` に渡す (`course_days_left`)。その薬剤の `discharge_oral` の項目はその日数で処方し、入院中に投与期間が終わったときは処方しない (`discharge.step_down.course_ended_in_hospital`)。
