---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 3. Snapshot at export"
section_ja: "## 3. 出力時のスナップショット"
kind: row
---

## en

| A Condition whose end (`abatementDateTime`) is after the snapshot day is exported as it stood at the snapshot (Issue #4477, AD-32): `active`, with no `abatementDateTime`, and kept; the end is not an event, so it does not drop the Condition. An encounter diagnosis of a stay still open at the snapshot therefore stays in the export with every reference to it (Encounter, ClinicalImpression `problem`, Procedure, MedicationRequest). A Condition whose onset or recording is after the snapshot day is still dropped, and a `ClinicalImpression.problem` pointing at a dropped Condition is removed with the other references the cutoff scrubs. | `fhir_r4/builder.py` (`_reconcile_conditions_at_snapshot`, then `_drop_entries_after_snapshot`) | `tests/unit/output/test_snapshot_open_stay_condition_4477.py` |

## ja

| 終了 (`abatementDateTime`) がスナップショット日より後の Condition は、スナップショット時点の姿で出力する (Issue #4477、AD-32): `active` とし、`abatementDateTime` を持たず、削除しない。終了は事象ではないので Condition を削除する理由にならない。したがってスナップショット時点で継続中の入院の診断 Condition は、それへの参照 (Encounter、ClinicalImpression `problem`、Procedure、MedicationRequest) とともに出力に残る。発症または記録がスナップショット日より後の Condition は従来どおり削除し、削除された Condition を指す `ClinicalImpression.problem` は、カットオフが除去する他の参照と同様に除去する。 | `fhir_r4/builder.py` (`_reconcile_conditions_at_snapshot`、続いて `_drop_entries_after_snapshot`) | `tests/unit/output/test_snapshot_open_stay_condition_4477.py` |
