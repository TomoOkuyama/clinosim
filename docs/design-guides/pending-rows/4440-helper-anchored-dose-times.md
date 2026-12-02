---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 9. Narrative wording (Stage 2 templates)"
section_ja: "## 9. Narrative の文言 (Stage 2 テンプレート)"
kind: row
---

## en

| `clinosim/modules/order/mar_schedule.py` `anchored_dose_times(order, day, admission_time, interval_hours, *, first_dose_at=None)` | The scheduled times on a hospital day of the doses that follow a first dose at the start of an order (`first_dose_at_start`): the first dose plus every multiple of the interval, so the doses keep its clock time; `None` for any other order (Issue #4440). |

## ja

| `clinosim/modules/order/mar_schedule.py` `anchored_dose_times(order, day, admission_time, interval_hours, *, first_dose_at=None)` | オーダーの開始時の初回投与 (`first_dose_at_start`) に続く投与の、ある入院日の予定時刻: 初回投与に投与間隔の倍数を足した時刻で、初回投与の時刻を保つ。それ以外のオーダーは `None` (Issue #4440)。 |
