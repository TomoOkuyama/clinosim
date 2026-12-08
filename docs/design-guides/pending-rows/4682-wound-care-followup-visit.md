---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| A `minor_laceration` ED visit that ordered "Suture closure" or "Skin staples" is followed, with the `attendance` of the `wound_care_followup` protocol's `scheduled_after` block (0.7, a modelling convention stated in the YAML, not a measured rate; Issue #4682), by one `wound_care_followup` outpatient visit on the day the visit's own discharge advice names (`follow_up_by_closure.return_days`: 5 days for a facial wound, else a day drawn from 7-10), held on the next clinic day, in primary care, coded Z48.02 (JP Z48.0), with a reason that names the removal of the closure(s) ordered. Tissue adhesive schedules no visit. Attendance, the day and the minute are drawn from the ED slot's own stream after the visit; the visit is not held for a person who has left the population or died by then or who is admitted that day, and is not queued after the snapshot. | `simulator/phases/_wound_followup.py` (`schedule_wound_followup`, `dispatch_wound_followup`); `encounter/protocol.py::scheduled_after`, `closure_follow_up_entry`; queued in `simulator/phases/_forward_loop.py::run_forward_loop` from `_ed_slot.py::dispatch_ed_slot` | `tests/unit/simulator/test_wound_care_followup_4682.py`, `tests/unit/modules/encounter/test_protocol_reachability_4645.py` |

## ja

| `minor_laceration` の ED 受診で "Suture closure" または "Skin staples" をオーダーした場合、`wound_care_followup` プロトコルの `scheduled_after` ブロックの `attendance` (0.7。YAML に明記した設定上の慣例であり、実測率ではない。Issue #4682) の確率で、その受診自身の退院時助言が示す日 (`follow_up_by_closure.return_days`: 顔面は 5 日後、それ以外は 7〜10 日から 1 日を抽選) に、次の診療日に繰り下げて、プライマリケアの外来受診 `wound_care_followup` を 1 件持つ。診断は Z48.02 (JP は Z48.0)、受診理由にはオーダーした閉鎖の抜去 (抜糸・抜鉤) を示す。組織接着剤では受診を作らない。来院の有無・日・分は ED 枠自身の乱数ストリームから受診の後に引く。その日までに集団を離れた・死亡した人、その日入院中の人には実施せず、スナップショット以後は積まない。 | `simulator/phases/_wound_followup.py` (`schedule_wound_followup`, `dispatch_wound_followup`); `encounter/protocol.py::scheduled_after`, `closure_follow_up_entry`; `_ed_slot.py::dispatch_ed_slot` から `simulator/phases/_forward_loop.py::run_forward_loop` で積む | `tests/unit/simulator/test_wound_care_followup_4682.py`, `tests/unit/modules/encounter/test_protocol_reachability_4645.py` |
