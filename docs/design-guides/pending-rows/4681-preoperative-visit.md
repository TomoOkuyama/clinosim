---
target: docs/design-guides/data-generation-walkthrough.md
section: "### 1b.2. Healthcare-calendar event firing — `generate_healthcare_calendar`"
section_ja: "### 1b.2. ヘルスケアカレンダーイベント発火 — `generate_healthcare_calendar`"
kind: row
---

## en

| `protocol_visit` (`preoperative_assessment`) | Not drawn by the calendar: when the forward loop has dispatched an elective admission (a disease whose protocol has `admission_route: elective`), one visit is held 14 to 30 days before the admission day, on the latest clinic day not after the drawn day; not held before the window start, inside a stay, or for a person not in the population that day (Issue #4681) | `preadmission_schedule` (`min_lead_days`, `max_lead_days`, `attendance`, with the quoted source) in `modules/encounter/reference_data/preoperative_assessment.yaml` | `simulator/phases/_preoperative.py::dispatch_preoperative_visit`, then the same dispatch as any `protocol_visit` with the protocol's own workup |

## ja

| `protocol_visit` (`preoperative_assessment`) | カレンダーでは抽選しない。forward loop が予定入院 (protocol の `admission_route: elective` の疾患) を dispatch した時点で、入院日の 14〜30 日前、抽選日以前で直近の外来診療日に 1 回受診する。window 開始前・入院中・その日に母集団にいない人では行わない (Issue #4681) | `modules/encounter/reference_data/preoperative_assessment.yaml` の `preadmission_schedule` (`min_lead_days`、`max_lead_days`、`attendance`、引用した出典付き) | `simulator/phases/_preoperative.py::dispatch_preoperative_visit`。以降は他の `protocol_visit` と同じ dispatch で protocol 自身の検査を実施する |
