---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| The day steps of a course archetype outside `planned:` hold only what the daily loop acts on (Issue #4485): `order_modifications.day_N` holds `add_labs` and `add_imaging`, `treatment_modifications.day_N` holds `start`, `stop`, `stop_action` and `complication_treatment`. The other day-step keys (consults, procedures, actions, notes, fluids, transfusions, adjustments, evaluations) are kept under `planned.course_archetypes.<name>.<section>.day_N`. A day key is read even when its block is empty (the length-of-stay floor, the treatment-response start, the ±1-day jitter), so a day whose keys are all planned stays as `day_N: {}`. | `clinosim/simulator/daily_loop.py` (`_apply_archetype_modifications`); `clinosim/simulator/inpatient.py`; `clinosim/modules/clinical_course/engine.py` | `tests/unit/modules/disease/test_unread_day_step_keys_4485.py` |

## ja

| 経過アーキタイプの `planned:` の外にある日ごとのステップは、日次ループが実行するものだけを持つ (Issue #4485)。`order_modifications.day_N` は `add_labs` と `add_imaging`、`treatment_modifications.day_N` は `start`、`stop`、`stop_action`、`complication_treatment` だけを持つ。その他の日ごとのキー (コンサルト、処置、アクション、メモ、輸液、輸血、調整、評価) は `planned.course_archetypes.<name>.<section>.day_N` の下に残す。日のキーはブロックが空でも読まれる (在院日数の下限、治療反応の開始日、±1 日のずれ) ため、キーがすべて planned に移った日は `day_N: {}` として残す。 | `clinosim/simulator/daily_loop.py` (`_apply_archetype_modifications`); `clinosim/simulator/inpatient.py`; `clinosim/modules/clinical_course/engine.py` | `tests/unit/modules/disease/test_unread_day_step_keys_4485.py` |
