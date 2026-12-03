---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| The unread fields of an encounter condition protocol (Issue #4487) follow the three decisions of the inert-key row above. `incidence_modifier` is deleted: it was 1.0 in every file, a neutral multiplier of the ED draw weight that `probability` already carries. `sex_ratio_female`, `scenarios`, `followup_instructions`, `prescriptions` and `visit_duration_minutes` are moved under `planned:` in the files that carried them: no read field (`probability`, `seasonal`, age gates, `treatment`, `discharge_prescriptions`, `follow_up`, `ed_stay_hours`) holds their content. The last loose field of the model, `admitted_with_inpatient_unit`, is a typed block (`department`, `severities` of `mild` / `moderate` / `severe`, `extra="forbid"`); the ED slot keeps reading the validated raw dict. | `clinosim/modules/encounter/protocol.py::EncounterConditionProtocol`, `_AdmittedWithInpatientUnit` | `tests/unit/modules/encounter/test_admitted_with_inpatient_unit_4487.py`, `tests/unit/test_disease_yaml_key_coverage.py` |

## ja

| 受診条件プロトコルの未読フィールド(Issue #4487)は、上の不活性キーの行の 3 つの判断に従う。`incidence_modifier` は削除した。全ファイルで 1.0 で、`probability` がすでに持つ ED 抽選重みへの中立な乗数だった。`sex_ratio_female`・`scenarios`・`followup_instructions`・`prescriptions`・`visit_duration_minutes` は、それを持っていたファイルで `planned:` の下に移した。読まれるフィールド(`probability`・`seasonal`・年齢ゲート・`treatment`・`discharge_prescriptions`・`follow_up`・`ed_stay_hours`)にその内容は無い。モデルに最後に残っていた緩いフィールド `admitted_with_inpatient_unit` は型付きブロック(`department` と、`mild` / `moderate` / `severe` の `severities`、`extra="forbid"`)にした。ED スロットは検証済みの生の dict を読み続ける。 | `clinosim/modules/encounter/protocol.py::EncounterConditionProtocol`, `_AdmittedWithInpatientUnit` | `tests/unit/modules/encounter/test_admitted_with_inpatient_unit_4487.py`, `tests/unit/test_disease_yaml_key_coverage.py` |
