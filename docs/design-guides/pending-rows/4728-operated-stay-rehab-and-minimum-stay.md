---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| An inpatient stay that ends alive lasts at least the `target_los.min` of its country and severity (the planned discharge time is not earlier than the admission plus that many days, whatever the discharge hour drawn), and a stay with an operation and planned rehabilitation sessions ends on a date after the first session's date (the first session is the day after the operation and is never skipped), so the sessions are not dropped by the stay window (Issue #3921). A stay ended by a death is exempt. | `simulator/daily_loop.py::_run_daily_loop` (`rehab_first_day`), `simulator/inpatient.py::_assemble_record`, `modules/procedure/engine.py::generate_rehab_sessions` | `tests/unit/simulator/test_operated_stay_minimum_los_4728.py` |

## ja

| 生存して終わる入院は、その国・重症度の `target_los.min` 以上の期間となり(計画退院時刻は、退院時刻の抽選値にかかわらず、入院時刻にその日数を足した時刻より前にならない)、手術と計画リハビリセッションを持つ入院は最初のセッションの日付より後の日付で終わる(最初のセッションは手術の翌日で、省略されない)。このためセッションが入院期間の外に出て削除されることはない(Issue #3921)。死亡で終わる入院は対象外とする。 | `simulator/daily_loop.py::_run_daily_loop` (`rehab_first_day`), `simulator/inpatient.py::_assemble_record`, `modules/procedure/engine.py::generate_rehab_sessions` | `tests/unit/simulator/test_operated_stay_minimum_los_4728.py` |
