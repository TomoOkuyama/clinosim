---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| An inpatient stay is long enough for the course archetype's authored steps (Issue #4551): the sampled length of stay is raised to two days past the latest `day_N` key of the selected archetype's `treatment_modifications` and `order_modifications`, whatever the archetype is called; an archetype with no such key is not floored. | `modules/disease/authored_steps.py` (`authored_step_los_floor`), `simulator/inpatient.py` (`_admission_encounter`), `simulator/daily_loop.py` (`_run_daily_loop`) | `tests/unit/simulator/test_archetype_los_floor_4551.py` |

## ja

| 入院期間は経過 archetype が定める処置の日に届く長さにする (Issue #4551): 抽出した在院日数は、選ばれた archetype の `treatment_modifications` と `order_modifications` の最大の `day_N` キーの 2 日後まで引き上げる。archetype の名前は問わず、該当キーのない archetype は引き上げない。 | `modules/disease/authored_steps.py` (`authored_step_los_floor`), `simulator/inpatient.py` (`_admission_encounter`), `simulator/daily_loop.py` (`_run_daily_loop`) | `tests/unit/simulator/test_archetype_los_floor_4551.py` |
