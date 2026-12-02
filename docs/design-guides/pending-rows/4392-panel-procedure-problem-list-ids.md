---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 4. FHIR finishing"
section_ja: "## 4. FHIR の仕上げ"
kind: row
---

## en

| The same rule holds for the panel ServiceRequest, the CIF-procedure fallback id and the chronic problem-list Condition (Issue #4392). A panel ServiceRequest hashes `{encounter id}-{panel key}-{hash of the sorted member order ids}` (`_order_to_sr_structural_key`; `build_panel_counter` lists each panel's members). A CIF procedure without a `procedure_id` hashes `{encounter id or patient id}-{procedure code (else type)}-{start time as YYYYMMDDTHHMMSS}`, and the second and later procedures identical in these get `-n{rank}` (`procedure_structural_key`, `procedure_occurrences`); the list index is used only by a procedure with neither code nor start time (synthetic fixtures). A chronic problem-list Condition hashes `chronic-{patient id}-{ICD code}`, with `-n{rank}` among entries of the same code (`chronic_condition_key`, `chronic_condition_ids`), and every reference to it (`Encounter.diagnosis`, `Procedure.reasonReference`, the primary-diagnosis resolver) reads the id through `chronic_condition_ids`. The keys are kept as `identifier` entries. | `fhir_r4/labs/service_request.py::_order_to_sr_structural_key`, `fhir_r4/procedures/procedures.py::procedure_structural_key`, `fhir_r4/conditions/primary_ref.py::chronic_condition_ids` | `tests/unit/test_encounter_export_spec_guards.py::test_panel_procedure_and_problem_list_ids_are_never_built_from_list_position`, `tests/unit/output/test_panel_procedure_problem_stable_id_4392.py` |

## ja

| パネルの ServiceRequest、CIF の処置の代替 id、慢性問題リストの Condition にも同じ規則が成り立つ (Issue #4392)。パネルの ServiceRequest は `{受診 id}-{パネルキー}-{所属オーダー id を並べ替えたもののハッシュ}` をハッシュする (`_order_to_sr_structural_key`。`build_panel_counter` が各パネルの所属オーダーを列挙する)。`procedure_id` のない CIF の処置は `{受診 id または患者 id}-{処置コード (なければ種別)}-{開始時刻 YYYYMMDDTHHMMSS}` をハッシュし、これらが同じ 2 件目以降には `-n{順位}` が付く (`procedure_structural_key`, `procedure_occurrences`)。リスト上の添字を使うのは、コードも開始時刻もない処置 (合成フィクスチャ) だけである。慢性問題リストの Condition は `chronic-{患者 id}-{ICD コード}` をハッシュし、同じコードの項目の間では `-n{順位}` が付く (`chronic_condition_key`, `chronic_condition_ids`)。それへの参照 (`Encounter.diagnosis`、`Procedure.reasonReference`、主診断の解決関数) はすべて `chronic_condition_ids` を通して id を読む。キーは `identifier` として残す。 | `fhir_r4/labs/service_request.py::_order_to_sr_structural_key`, `fhir_r4/procedures/procedures.py::procedure_structural_key`, `fhir_r4/conditions/primary_ref.py::chronic_condition_ids` | `tests/unit/test_encounter_export_spec_guards.py::test_panel_procedure_and_problem_list_ids_are_never_built_from_list_position`, `tests/unit/output/test_panel_procedure_problem_stable_id_4392.py` |
