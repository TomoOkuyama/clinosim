---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| The rule that every protocol medication order states a dose amount or rate, or a dose instruction (Issue #4335), holds for every entry an inpatient order path reads: every `drugs.<block>` entry of every disease protocol except the discharge prescription block `discharge_oral` (whose dose `resolve_entry_dose` resolves and which is not administered in the stay), every medication of `course_archetypes.<name>.treatment_modifications.day_N.start` (ordered as "<drug> <dose>"), and every entry of the `regimen` / `regimen_by_severity` / `regimen_at_recurrence_risk` tables of `complication_actions.yaml`. The only entries without a dose are ones no path orders, listed in the guard with their issue: `gi_bleeding` `reversal_agents` andexanet alfa (Issue #4306) and the prandial insulin of the `diabetic_ketoacidosis` `transition_to_subcutaneous` block (the transition orders the basal entry only, `basal_regimen_entry`); the guard fails when such an entry gains a dose (it then leaves the list), when a module names the `reversal_agents` block, or when the transition's entry is no longer the basal insulin. | data `modules/disease/reference_data/*.yaml`, `modules/clinical_course/reference_data/complication_actions.yaml` | `tests/unit/modules/order/test_protocol_dose_instruction_4335.py` |

## ja

| プロトコルの薬剤オーダーはすべて用量か速度、または用量指示を示すという規則 (Issue #4335) は、入院中のオーダー経路が読むすべての項目に適用する: すべての疾患プロトコルの `drugs.<block>` の各項目 (退院処方のブロック `discharge_oral` を除く。その用量は `resolve_entry_dose` が決め、入院中には投与されない)、`course_archetypes.<name>.treatment_modifications.day_N.start` の各薬剤 (「<薬剤> <用量>」としてオーダーされる)、`complication_actions.yaml` の `regimen` / `regimen_by_severity` / `regimen_at_recurrence_risk` の各項目。用量のない項目はどの経路もオーダーしないものだけで、ガードに Issue 番号とともに列挙する: `gi_bleeding` の `reversal_agents` のアンデキサネット アルファ (Issue #4306) と、`diabetic_ketoacidosis` の `transition_to_subcutaneous` の食事時インスリン (移行でオーダーするのは基礎インスリンの項目だけ、`basal_regimen_entry`)。その項目が用量を得たとき (一覧から外す)、いずれかのモジュールが `reversal_agents` ブロックを参照したとき、移行の項目が基礎インスリンでなくなったとき、ガードは失敗する。 | データ `modules/disease/reference_data/*.yaml`、`modules/clinical_course/reference_data/complication_actions.yaml` | `tests/unit/modules/order/test_protocol_dose_instruction_4335.py` |
