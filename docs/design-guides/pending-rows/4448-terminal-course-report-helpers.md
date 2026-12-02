---
target: clinosim/modules/clinical_course/README.md
section: "## Public API"
section_ja: "## Public API"
kind: paragraph
---

## en

`terminal_course` also gives the enrichers that run after a stay the death rule of reported results (Issue #4448): `record_death_time(record) -> datetime | None` (the `patient.death_datetime` of a deceased record) and `drop_reports_after_death(orders, reports, death_time, *, reported_at, order_id, counter) -> None` (a report timed after the death is removed and its order cancelled; draws nothing). The `hai` enricher applies it to its cultures and the `imaging` enricher to its reports.

## ja

`terminal_course` は入院の後に動く enricher にも、報告される結果の死亡の規則を提供する (Issue #4448): `record_death_time(record) -> datetime | None` (死亡した記録の `patient.death_datetime`) と `drop_reports_after_death(orders, reports, death_time, *, reported_at, order_id, counter) -> None` (死亡より後の報告を除き、そのオーダーを取り消す。乱数は引かない)。`hai` enricher は培養に、`imaging` enricher はレポートにこれを適用する。
