---
target: docs/design-guides/narrative-and-document-generation-spec.md
section: "## 3. Wording clinical facts"
section_ja: "## 3. 臨床事実の言い表し"
kind: row
---

## en

| The Plan of the visit that restarts a drug held for acute kidney injury states what the restart was based on (Issue #4350): after the `outpatient_results.hold_resumed` line of a hold that ended this day with a `resumed_creatinine`, the visit's creatinine against the hold's baseline creatinine (`baseline_creatinine`) and the AKI definition's ratio (`outpatient_results.hold_resumed_renal_recovered`) when the note knows the result, else, the creatinine being reported after the note, the value below which the restart applies (`outpatient_results.hold_resumed_renal_recovery_pending`, ratio times the baseline). The baseline is named as the patient's usual value when the hold carries it (`baseline_creatinine_source` `usual`, the `_usual` variants of both phrases, Issue #4433), else as the lowest value of the admission. A drug whose restart rule keeps it stopped (`when: never`, an NSAID held for acute kidney injury) is stated as stopped (`outpatient_results.hold_stopped`), not as a hold that continues. An AKI-course hold (reason `aki`) that the profile's safety-skip log does not state is read from the held medication as a renal hold is. | `clinosim/modules/document/narrative/renderers/section_builders/outpatient_soap.py::_compose_safety_hold_lines` (`_renal_recovery_basis`, `_stays_stopped`, `_held_medication_record`), `clinosim/modules/document/narrative/context.py::_renal_holds_not_logged` | `tests/unit/modules/document/narrative/test_aki_hold_plan_4350.py`, `tests/unit/modules/document/narrative/test_aki_hold_plan_usual_creatinine_4433.py` |

## ja

| 急性腎障害のため保留した薬を再開する受診の Plan は、再開の根拠を述べる(Issue #4350)。この日に `resumed_creatinine` を持って終わった保留の `outpatient_results.hold_resumed` の行に続けて、記録がその結果を知っていれば受診のクレアチニンを保留の基準値(`baseline_creatinine`)と AKI 定義の倍率に対して述べ(`outpatient_results.hold_resumed_renal_recovered`)、クレアチニンの報告が記録の後になる場合は再開の条件となる値(基準値の倍率倍、`outpatient_results.hold_resumed_renal_recovery_pending`)を述べる。基準値は、保留が平常時の値を持つときはそう呼び(`baseline_creatinine_source` が `usual`、両文言の `_usual` 版、Issue #4433)、それ以外は入院中の最低値と呼ぶ。再開規則が中止を続ける薬(`when: never`、急性腎障害で保留した NSAIDs)は保留の継続ではなく中止の継続として述べる(`outpatient_results.hold_stopped`)。プロファイルの安全スキップログに書かれていない AKI 経過の保留(理由 `aki`)は、腎機能の保留と同じく保留中の薬から読む。 | `clinosim/modules/document/narrative/renderers/section_builders/outpatient_soap.py::_compose_safety_hold_lines`(`_renal_recovery_basis`、`_stays_stopped`、`_held_medication_record`)、`clinosim/modules/document/narrative/context.py::_renal_holds_not_logged` | `tests/unit/modules/document/narrative/test_aki_hold_plan_4350.py`、`tests/unit/modules/document/narrative/test_aki_hold_plan_usual_creatinine_4433.py` |
