---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| A patient discharged home alive from an index stay of a disease in `simulator/reference_data/post_discharge_rehab.yaml` (`acute_mi` to `cardiac_rehabilitation`; hip, vertebral and wrist fracture, knee arthroplasty and both strokes to `rehabilitation_outpatient`; Issue #4680) attends, with the YAML's participation probability, a course of `rehab_visit` sessions on the protocol's `recurring_schedule` weekdays: the first session on day 15 after discharge or later (after the post-discharge clinic visit), a session count drawn from the YAML's bands, none later than the country's day limit of the course (JP cardiac rehabilitation 150 days). The course is planned when the stay is dispatched (`rehab_visit_events`), every draw comes from the outpatient-calendar sub-RNG keyed by the person and the stay, and no session is queued after the snapshot. A session that a stay covers at its start or at the protocol's longest session's end is not held and not moved (`session_overlaps_stay`); a session dated after the person left the population (death) is dropped by the dispatcher's population gate. A discharge to a facility, a death, a readmission stay and a patient below the protocol's minimum age start no course. | `simulator/rehab_courses.py` (`rehab_visit_events`, `course_days`, `session_overlaps_stay`); queued in `simulator/phases/_forward_loop.py::run_forward_loop`; dispatched in `simulator/phases/_healthcare_calendar.py::dispatch_calendar_event` | `tests/unit/simulator/test_rehab_courses_4680.py`, `tests/unit/modules/encounter/test_protocol_reachability_4645.py` |

## ja

| `simulator/reference_data/post_discharge_rehab.yaml` の疾患 (`acute_mi` は `cardiac_rehabilitation`、大腿骨近位部・椎体・橈骨遠位端の骨折、膝関節置換術、脳梗塞・脳出血は `rehabilitation_outpatient`、Issue #4680) の index 入院から生存して自宅退院した患者は、YAML の参加確率で、プロトコルの `recurring_schedule` の曜日に `rehab_visit` セッションの経過を受ける。初回は退院後 15 日以降 (退院後外来受診の後)、回数は YAML の帯から引き、国ごとの経過の日数上限 (日本の心大血管リハビリテーションは 150 日) を超えない。経過は入院の dispatch 時に計画し (`rehab_visit_events`)、乱数はすべて人と入院をキーにした外来カレンダーの副乱数から引き、スナップショット後のセッションは積まない。入院が開始時刻またはプロトコルの最長セッションの終了時刻で覆うセッションは実施せず、別の日にも移さない (`session_overlaps_stay`)。人が母集団を離れた (死亡) 後の日付のセッションは dispatcher の母集団判定で捨てる。施設への退院、死亡、再入院の入院、プロトコルの最小年齢未満の患者は経過を始めない。 | `simulator/rehab_courses.py` (`rehab_visit_events`, `course_days`, `session_overlaps_stay`); `simulator/phases/_forward_loop.py::run_forward_loop` で積み、`simulator/phases/_healthcare_calendar.py::dispatch_calendar_event` で dispatch | `tests/unit/simulator/test_rehab_courses_4680.py`, `tests/unit/modules/encounter/test_protocol_reachability_4645.py` |
