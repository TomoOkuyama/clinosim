---
target: docs/design-guides/data-generation-walkthrough.md
section: "### 1b.2. Healthcare-calendar event firing — `generate_healthcare_calendar`"
section_ja: "### 1b.2. ヘルスケアカレンダーイベント発火 — `generate_healthcare_calendar`"
kind: row
---

## en

| `protocol_visit` | A current smoker aged 18 or more (`smoking_cessation`) and a person with `M17` (`orthopedic_injection`), one draw per person-year; the draw is a hash of the person, the protocol and the year (no random stream moves), and two injections are never closer than the protocol's `min_interval_days` (Issue #4679) | The protocol's `condition_schedule` (`annual_probability`, `min_interval_days`, with the quoted source) in `modules/encounter/reference_data/<protocol>.yaml` | `_simulate_outpatient_visit(visit_type="protocol_visit")` with the protocol's own workup, drugs and procedures (`screening_visit_spec`); an inpatient stay replaces the visit like any clinic visit |

## ja

| `protocol_visit` | 18 歳以上の現在喫煙者 (`smoking_cessation`) と `M17` を持つ人 (`orthopedic_injection`)、人・年ごとに 1 回の抽選。抽選は人・protocol・年のハッシュで行い (乱数ストリームは動かない)、2 回の関節注射は protocol の `min_interval_days` より近づかない (Issue #4679) | `modules/encounter/reference_data/<protocol>.yaml` の protocol の `condition_schedule` (`annual_probability`、`min_interval_days`、引用した出典付き) | `_simulate_outpatient_visit(visit_type="protocol_visit")`。protocol 自身の検査・薬・処置を実行する (`screening_visit_spec`)。入院中は他の外来受診と同じく受診を行わない |
