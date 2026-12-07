---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 6. Discharge and home medications"
section_ja: "## 6. 退院処方と在宅薬"
kind: row
---

## en

| A home medication held at discharge (`PersonRecord.held_medications`) is exported as a `MedicationStatement` (Issue #4352), one per hold, emitted from the record of the stay that held it (`context` is that Encounter; id `mst-` + sha256 of the encounter id and the drug key). An open hold is `on-hold` with `effectivePeriod.start` the hold date and `statusReason.text` the reason in the output language (the logged reason, or the holding disease's discharge protocol); a hold that ended (restarted at a visit, or carried by a later discharge prescription) is `active` from the day the drug is taken again, with a note stating the hold; a hold dated after the snapshot is not emitted and one that ends after it is still `on-hold`. US: base R4 (US Core 9.0.0 has no MedicationStatement profile). JP: `JP_MedicationStatement` (JP Core 1.2.0), standalone, not referenced from the eCS discharge-summary Composition (JP-CLINS 1.13.0 has no MedicationStatement profile; its medication sections take only `JP_MedicationRequest_eCS`). | `fhir_r4/medications/held_statement.py::_build_held_medication_statement`, `::_bb_held_medication_statements` | `tests/unit/output/test_held_medication_statement_4352.py` |

## ja

| 退院時に保留した在宅薬 (`PersonRecord.held_medications`) は 1 件につき 1 つの `MedicationStatement` として出力する (Issue #4352)。薬を保留した入院の record から出す (`context` はその Encounter、id は `mst-` と encounter id と薬キーの sha256)。保留中は `on-hold`、`effectivePeriod.start` は保留日、`statusReason.text` は出力言語の理由 (記録された理由、または保留した疾患の退院プロトコル)。終わった保留 (受診で再開、または後の退院処方が載せた) は薬を再び服用する日から `active` とし、保留を note で述べる。スナップショット後の保留は出さず、スナップショット後に終わる保留は `on-hold` のまま。US は R4 基本 (US Core 9.0.0 に MedicationStatement の profile はない)。JP は単独の `JP_MedicationStatement` (JP Core 1.2.0) で、eCS 退院時サマリー Composition からは参照しない (JP-CLINS 1.13.0 に MedicationStatement の profile はなく、投薬のセクションは `JP_MedicationRequest_eCS` だけを取る)。 | `fhir_r4/medications/held_statement.py::_build_held_medication_statement`, `::_bb_held_medication_statements` | `tests/unit/output/test_held_medication_statement_4352.py` |
