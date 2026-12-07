---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| A regimen whose label gives drugs on a later day of its cycle has a chemotherapy visit on that day (Issue #4620). A `cycle_orders` entry states its cycle day with `day` (default 1); `chemo_regimen_days` and `chemo_orders_of_day` read them. The population calendar (`_chemo_cycle_events`) emits one `chemo_visit` per cycle day, the day after Day 1 for Day 2 (`LifeEvent.chemo_day`; a day in the next year is that year's calendar's), and `chemo_visit_spec` gives a visit only that day's entries, with the pre-treatment blood count on Day 1 unless the regimen's `pretreatment_labs_days` lists more days (Issue #4640). FOLFOX Day 2 is leucovorin 200 mg/m2 over 120 minutes, then the fluorouracil 400 mg/m2 bolus, then the 22-hour fluorouracil 600 mg/m2 infusion (US oxaliplatin label 2.1; ELPLAT insert 第2日目); it has no oxaliplatin. The visit is its own encounter with its own administrations and Procedure. No random number is drawn. | `modules/population/_chemo.py::_chemo_cycle_events`; `simulator/phases/_healthcare_calendar.py::chemo_visit_spec`; `locale/loaders/clinical.py::chemo_regimen_days`; data `locale/shared/chemo_regimens.yaml` | `tests/unit/simulator/test_folfox_day_two_4620.py` |

## ja

| 添付文書が周期の後の日にも薬を投与するレジメンは、その日に化学療法の受診を持つ (Issue #4620)。`cycle_orders` の項目は周期の日を `day` (既定 1) で記し、`chemo_regimen_days` と `chemo_orders_of_day` が読む。人口カレンダー (`_chemo_cycle_events`) は周期の日ごとに `chemo_visit` を 1 件出し、Day 2 は Day 1 の翌日 (`LifeEvent.chemo_day`。翌年になる日はその年のカレンダーの担当)、`chemo_visit_spec` は受診にその日の項目だけを渡し、治療前の血球数は Day 1 だけとする (レジメンの `pretreatment_labs_days` が他の日を挙げる場合を除く、Issue #4640)。FOLFOX の Day 2 はロイコボリン 200 mg/m2 を 120 分、続いてフルオロウラシル 400 mg/m2 の急速静注、その後 22 時間のフルオロウラシル 600 mg/m2 持続静注で (米国オキサリプラチン添付文書 2.1、エルプラット添付文書の第2日目)、オキサリプラチンは含まない。受診は固有の受診と投与記録・Procedure を持つ。乱数は使わない。 | `modules/population/_chemo.py::_chemo_cycle_events`、`simulator/phases/_healthcare_calendar.py::chemo_visit_spec`、`locale/loaders/clinical.py::chemo_regimen_days`。データ `locale/shared/chemo_regimens.yaml` | `tests/unit/simulator/test_folfox_day_two_4620.py` |
