---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/simulator/daily_loop.py` `_discharge_day_doses(stay, run, day)`; `clinosim/simulator/medication_pipeline.py` `doses_before_discharge(administrations, discharge)` | The doses of the discharge day (Issue #4430): the day loop starts that hospital day and charts the whole calendar day with the stay's holds after the loop; the record assembly keeps the doses at or before the discharge time. |

## ja

| `clinosim/simulator/daily_loop.py` `_discharge_day_doses(stay, run, day)`、`clinosim/simulator/medication_pipeline.py` `doses_before_discharge(administrations, discharge)` | 退院日の投与 (Issue #4430)。日ごとのループのあとにその病日を始め、暦日全体を入院の保留とともに記録する。記録の組み立てで退院時刻以前の投与を残す。 |
