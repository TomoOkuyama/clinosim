---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 3. Snapshot at export"
section_ja: "## 3. 出力時のスナップショット"
kind: row
---

## en

| The heel-stick `Procedure` of a newborn metabolic screen states its outcome only when the screen result is known (Issue #4387, AD-32). `Procedure.outcome` of the screen is the screening verdict (SNOMED Successful for a pass, Unsuccessful for a refer), drawn from the result's stream, not "the collection succeeded". While the result is pending at the snapshot (the one decision `modules/newborn/engine.py::_metabolic_screen_result_pending`, shared with the workflow payload's `result_pending`), the CIF procedure has an empty `outcome_code` and `outcome_pending: true` (written only when set), the FHIR Procedure stays `completed` and has no `outcome`; the FHIR builder's default "Successful" for a completed procedure without an outcome code is not applied to a procedure with `outcome_pending`. The draw is kept, so no random stream moves. | `modules/newborn/engine.py::build_metabolic_screen_procedure`, `modules/newborn/engine.py::_metabolic_screen_result_pending`, `modules/newborn/enricher.py::enrich_newborn`, `types/procedure.py::ProcedureRecord`, `modules/output/cif_writer.py::cif_record_dict`, `modules/output/fhir_r4/procedures/procedures.py::_build_procedure` | `tests/unit/modules/newborn/test_metabolic_screen_procedure_outcome_4387.py` |

## ja

| 新生児代謝スクリーニングの足底採血 `Procedure` は、結果が分かっているときだけ outcome を述べる(Issue #4387、AD-32)。スクリーニングの `Procedure.outcome` は「採血に成功した」ではなくスクリーニングの判定(pass は SNOMED の Successful、refer は Unsuccessful)で、結果と同じ乱数から引く。スナップショット時点で結果が未報告の間(結果ペイロードの `result_pending` と共有する唯一の判定 `modules/newborn/engine.py::_metabolic_screen_result_pending`)、CIF の procedure は `outcome_code` が空で `outcome_pending: true`(設定時のみ書く)、FHIR の Procedure は `completed` のまま `outcome` を持たない。outcome コードのない completed の Procedure に FHIR ビルダーが付ける既定の "Successful" は、`outcome_pending` の procedure には適用しない。引きは保つので乱数列は動かない。 | `modules/newborn/engine.py::build_metabolic_screen_procedure`、`modules/newborn/engine.py::_metabolic_screen_result_pending`、`modules/newborn/enricher.py::enrich_newborn`、`types/procedure.py::ProcedureRecord`、`modules/output/cif_writer.py::cif_record_dict`、`modules/output/fhir_r4/procedures/procedures.py::_build_procedure` | `tests/unit/modules/newborn/test_metabolic_screen_procedure_outcome_4387.py` |
