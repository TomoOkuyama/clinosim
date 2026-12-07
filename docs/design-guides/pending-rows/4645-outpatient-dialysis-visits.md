---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| A person on maintenance dialysis (the `maintenance_dialysis` marker, Issue #4645) has one outpatient hemodialysis visit per session of the `dialysis_session` protocol's `recurring_schedule` (three a week on one of its weekday patterns, the pattern chosen from the person id; KDOQI 2015 Guideline 3.1, JSDT 2013 hemodialysis prescription), as `dialysis_visit` calendar events built at the year's calendar (`dialysis_visit_events`; the marker is set from the CKD stage history there, so the year's sessions exist before the patient is activated) and dispatched like a chemotherapy cycle visit, inside the simulation window and up to the snapshot. A session that an inpatient stay covers at its start or at the longest session's end is not held and not moved (`session_overlaps_stay`); the stay replaces it. The schedule draws no random number. Every encounter protocol is reached by the ED-slot draw, a `screening_schedule` or `recurring_schedule` block, or a named calendar event, or is listed with its reason in the reachability registry. | `simulator/dialysis_visits.py` (`dialysis_visit_events`, `session_days`, `session_overlaps_stay`); `patient/dialysis_marker.py::mark_from_stage_history`; `encounter/protocol.py::recurring_schedule`; dispatched in `simulator/phases/_healthcare_calendar.py::dispatch_calendar_event` | `tests/unit/simulator/test_dialysis_visits_4645.py`, `tests/unit/modules/encounter/test_protocol_reachability_4645.py` |

## ja

| 維持透析を受ける人 (`maintenance_dialysis` マーカー、Issue #4645) は、`dialysis_session` プロトコルの `recurring_schedule` の 1 回の透析ごとに外来血液透析受診を 1 件持つ (週 3 回、曜日パターンの一つ、パターンは person id から選ぶ。KDOQI 2015 ガイドライン 3.1、日本透析医学会 2013 血液透析処方)。受診は年のカレンダー生成時に `dialysis_visit` カレンダーイベントとして作り (`dialysis_visit_events`。マーカーはここで CKD ステージ履歴から設定するので、その年の透析は患者の activate より前に存在する)、化学療法サイクル受診と同様に dispatch し、シミュレーション期間内かつスナップショットまでに限る。入院が開始時刻または最長の透析の終了時刻で覆う透析は実施せず、別の日にも移さない (`session_overlaps_stay`)。入院がその透析に代わる。スケジュールは乱数を使わない。すべての受診プロトコルは、ED 枠の抽選、`screening_schedule` または `recurring_schedule` ブロック、名前で指定するカレンダーイベントのいずれかで到達されるか、到達不能の理由とともに到達性レジストリに載る。 | `simulator/dialysis_visits.py` (`dialysis_visit_events`, `session_days`, `session_overlaps_stay`); `patient/dialysis_marker.py::mark_from_stage_history`; `encounter/protocol.py::recurring_schedule`; `simulator/phases/_healthcare_calendar.py::dispatch_calendar_event` で dispatch | `tests/unit/simulator/test_dialysis_visits_4645.py`, `tests/unit/modules/encounter/test_protocol_reachability_4645.py` |
