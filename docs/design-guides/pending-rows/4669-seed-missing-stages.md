---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/longitudinal/engine.py` `seed_missing_stages(history, *, person_id, sex, date_of_birth, age, codes, year)` | Starts the stage ladder of a staged chronic code that joins the problem list during a run and has no snapshot entry yet (an implied comorbidity of an admission, a discharge diagnosis): the stage is drawn from the code's own `initial_distribution` by the person-scoped seed `seeding.longitudinal_stage_seed(person_id, code)` (no shared stream) and written into the first snapshot of `year` or later, so the records of that year state a stage (Issue #4669). The stage a record states is read by `patient/activator.py::_stage_at_year`, the one lookup for every staged code: a year before the first snapshot takes the first snapshot's stage for a person who carries the code (Issue #4668). Guard: `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py`. |

## ja

| `clinosim/modules/longitudinal/engine.py` `seed_missing_stages(history, *, person_id, sex, date_of_birth, age, codes, year)` | 実行中に問題リストへ加わり、まだスナップショットに項目のないステージ付き慢性 code (入院で暗示される併存症、退院時診断) のステージ階段を始める。ステージは code 自身の `initial_distribution` から人物単位のシード `seeding.longitudinal_stage_seed(person_id, code)` (共有ストリームなし) で引き、`year` 以降の最初のスナップショットへ書くので、その年の記録はステージを述べる (Issue #4669)。記録が述べるステージは、すべてのステージ付き code に共通の唯一の参照 `patient/activator.py::_stage_at_year` が読む。最初のスナップショットより前の年は、その code を持つ人については最初のスナップショットのステージを取る (Issue #4668)。ガード: `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py`。 |
