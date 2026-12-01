---
target: docs/design-guides/narrative-and-document-generation-spec.md
section: "## 3. Wording clinical facts"
section_ja: "## 3. 臨床事実の言い表し"
kind: row
---

## en

| An outpatient visit states a drug the discharge withheld for renal function (Issue #4331) also when the visit's profile is of a later calendar year, whose safety-skip log does not hold the stay's entries: each renal hold of the patient's held medications (reason `renal`) that no hold entry of the log states is an earlier encounter's hold with the logged reason (`reason_text` / `reason_text_ja`, the clearance for the insert's limit) and the discharge day, so the Plan says the hold continues (`outpatient_results.hold_continued`) or that today's prescription restarts the drug (`outpatient_results.hold_resumed`), by the rules of the rows above. | `clinosim/modules/document/narrative/context.py` (`build_prior_safety_holds`, `_renal_holds_not_logged`), `section_builders/outpatient_soap.py::_compose_safety_hold_lines` | `tests/unit/modules/document/narrative/test_renal_hold_plan_4331.py` |

## ja

| 退院時に腎機能を理由に外した薬は、受診のプロファイルが後の暦年のもの(安全スキップログに入院の記録を持たない)でも外来受診で述べる(Issue #4331)。患者の保留中の薬のうち腎機能による保留(理由 `renal`)で、ログのどの保留記録にも書かれていないものは、記録された理由(`reason_text` / `reason_text_ja`、添付文書の制限ではクリアランスを含む)と退院日を持つ以前の受診の保留として扱い、上の行の規則により、Plan は保留の継続(`outpatient_results.hold_continued`)または本日の処方での再開(`outpatient_results.hold_resumed`)を述べる。 | `clinosim/modules/document/narrative/context.py`(`build_prior_safety_holds`、`_renal_holds_not_logged`)、`section_builders/outpatient_soap.py::_compose_safety_hold_lines` | `tests/unit/modules/document/narrative/test_renal_hold_plan_4331.py` |
