---
target: docs/design-guides/determinism-and-rng-spec.md
section: "## 3. Deriving seeds"
section_ja: "## 3. シードを導く"
kind: row
---

## en

| The first stage of a chronic code that joins a person's problem list after the person's snapshots were drawn comes from a person-scoped generator, never from a shared stream. | `seeding.longitudinal_stage_seed(person_id, icd_base)`, `longitudinal.engine.seed_missing_stages` | `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py::test_the_seed_depends_on_the_person_and_the_code_only` |

## ja

| 人のスナップショットを引いた後に問題リストへ加わる慢性 code の最初のステージは、共有ストリームではなく人物単位の生成器から引く。 | `seeding.longitudinal_stage_seed(person_id, icd_base)`、`longitudinal.engine.seed_missing_stages` | `tests/unit/modules/patient/test_staged_problem_stage_4668_4669.py::test_the_seed_depends_on_the_person_and_the_code_only` |
