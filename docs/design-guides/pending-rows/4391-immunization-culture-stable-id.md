---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 4. FHIR finishing"
section_ja: "## 4. FHIR の仕上げ"
kind: row
---

## en

| An Immunization hashes `{patient id}-{vaccine code}-{occurrence date as YYYYMMDD}` (`immunization_structural_key`); a microbiology culture hashes `{encounter id}-{specimen}-{collection time as YYYYMMDDTHHMMSS}` (`culture_structural_key`), and the culture Specimen, organism Observation and DiagnosticReport use that key, a susceptibility Observation the culture key plus its antibiotic code (`susceptibility_structural_key`). Items identical in those facts are told apart by their rank among the twins (`immunization_occurrences`, `culture_occurrences`, `susceptibility_occurrences`), not by list position, so adding, dropping or reordering another item does not rename them. The position is used only for an item lacking the facts (synthetic fixtures). The key is kept on the resource as an `identifier` (Issue #4391). | `fhir_r4/lib/ids.py` (`immunization_structural_key`, `culture_structural_key`, `susceptibility_structural_key` and the `*_occurrences` ranks), `fhir_r4/procedures/immunization.py::_bb_immunizations`, `fhir_r4/labs/microbiology.py::_bb_microbiology` | `tests/unit/test_encounter_export_spec_guards.py::test_immunization_and_culture_ids_are_never_built_from_list_position`, `tests/unit/output/test_immunization_culture_stable_id_4391.py` |

## ja

| Immunization は `{患者 id}-{ワクチンコード}-{実施日 YYYYMMDD}` をハッシュする (`immunization_structural_key`)。微生物検査の培養は `{受診 id}-{検体}-{採取時刻 YYYYMMDDTHHMMSS}` をハッシュし (`culture_structural_key`)、培養の Specimen・菌の Observation・DiagnosticReport はこのキーを使い、感受性の Observation は培養キーに抗菌薬コードを足したキーを使う (`susceptibility_structural_key`)。これらの事実が同じ項目は、双子の中での順位で区別し (`immunization_occurrences`, `culture_occurrences`, `susceptibility_occurrences`)、リスト位置は使わない。ほかの項目の追加・削除・並べ替えで id は変わらない。位置を使うのは事実の欠けた項目 (合成フィクスチャ) だけ。キーは `identifier` としてリソースに残す (Issue #4391)。 | `fhir_r4/lib/ids.py` (`immunization_structural_key`, `culture_structural_key`, `susceptibility_structural_key` と `*_occurrences` の順位), `fhir_r4/procedures/immunization.py::_bb_immunizations`, `fhir_r4/labs/microbiology.py::_bb_microbiology` | `tests/unit/test_encounter_export_spec_guards.py::test_immunization_and_culture_ids_are_never_built_from_list_position`, `tests/unit/output/test_immunization_culture_stable_id_4391.py` |
