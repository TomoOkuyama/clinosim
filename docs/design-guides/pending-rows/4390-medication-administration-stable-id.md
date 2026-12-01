---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 4. FHIR finishing"
section_ja: "## 4. FHIR の仕上げ"
kind: row
---

## en

| A MedicationAdministration hashes `{encounter id or patient id}-{order_id}-{scheduled time as YYYYMMDDTHHMMSS}` (`medication_administration_structural_key`); administrations identical in order and scheduled time are told apart by their rank among those twins (`medication_administration_occurrences`), not by their list position, so adding, dropping or reordering another administration does not rename it. The position is used only for an administration without an order id or a scheduled time (synthetic fixtures). The key is kept on the resource as an `identifier` (Issue #4390). | `fhir_r4/lib/ids.py` (`medication_administration_structural_key`, `medication_administration_occurrences`), `fhir_r4/lib/inline_bb.py::_bb_medication_admins` | `tests/unit/test_encounter_export_spec_guards.py::test_medication_administration_ids_are_never_built_from_list_position`, `tests/unit/output/test_medication_administration_stable_id_4390.py` |

## ja

| MedicationAdministration は `{受診 id (なければ患者 id)}-{order_id}-{予定時刻 YYYYMMDDTHHMMSS}` をハッシュする (`medication_administration_structural_key`)。オーダーと予定時刻が同じ投与は、その双子の中での順位で区別し (`medication_administration_occurrences`)、リスト位置は使わない。ほかの投与の追加・削除・並べ替えで id は変わらない。位置を使うのは order id か予定時刻のない投与 (合成フィクスチャ) だけ。キーは `identifier` としてリソースに残す (Issue #4390)。 | `fhir_r4/lib/ids.py` (`medication_administration_structural_key`, `medication_administration_occurrences`), `fhir_r4/lib/inline_bb.py::_bb_medication_admins` | `tests/unit/test_encounter_export_spec_guards.py::test_medication_administration_ids_are_never_built_from_list_position`, `tests/unit/output/test_medication_administration_stable_id_4390.py` |
