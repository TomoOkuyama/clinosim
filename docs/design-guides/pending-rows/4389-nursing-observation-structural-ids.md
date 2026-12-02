---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 4. FHIR finishing"
section_ja: "## 4. FHIR の仕上げ"
kind: row
---

## en

| A Braden, Morse, Barthel, fluid intake, urine output and fluid output Observation hashes `{encounter id or patient id}-{record date as YYYYMMDD}-{measure}` (`dated_record_structural_key`); two records of one list dated the same day are told apart by their rank among the records identical in encounter and date (`dated_record_occurrences`), not by their list position, and the key is kept on the resource as an `identifier` (Issue #4389). | `fhir_r4/lib/ids.py` (`dated_record_structural_key`, `dated_record_occurrences`), `fhir_r4/procedures/nursing.py` | `tests/unit/test_encounter_export_spec_guards.py::test_observation_ids_are_never_built_from_list_position`, `tests/unit/output/test_nursing_observation_stable_id_4389.py` |

## ja

| Braden、Morse、Barthel、摂取量、尿量、排出量の Observation は `{受診 id または患者 id}-{記録日 YYYYMMDD}-{測定項目}` をハッシュする (`dated_record_structural_key`)。同じ一覧で同じ日付の記録は、受診と日付が同じ記録の中での順位 (`dated_record_occurrences`) で区別し、リスト上の位置は使わない。キーは `identifier` としてリソースに残す (Issue #4389)。 | `fhir_r4/lib/ids.py` (`dated_record_structural_key`, `dated_record_occurrences`), `fhir_r4/procedures/nursing.py` | `tests/unit/test_encounter_export_spec_guards.py::test_observation_ids_are_never_built_from_list_position`, `tests/unit/output/test_nursing_observation_stable_id_4389.py` |
