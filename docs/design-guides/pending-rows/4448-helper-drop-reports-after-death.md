---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/clinical_course/terminal_course.py` `drop_reports_after_death(orders, reports, death_time, *, reported_at, order_id, counter)` | Removing the reports an enricher made that are timed after the death (an HAI culture, an imaging study's report) and cancelling the orders they answer; a report at the death or without a time is kept; counts `counter`. No draws (Issue #4448). |

## ja

| `clinosim/modules/clinical_course/terminal_course.py` `drop_reports_after_death(orders, reports, death_time, *, reported_at, order_id, counter)` | enricher が作った報告のうち死亡より後のもの (院内感染の培養、画像検査のレポート) を除き、それが答えるオーダーを取り消す。死亡時刻ちょうどの報告と時刻のない報告は残す。`counter` を数える。乱数は引かない (Issue #4448)。 |
