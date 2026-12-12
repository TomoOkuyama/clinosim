---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 4. FHIR finishing"
section_ja: "## 4. FHIR の仕上げ"
kind: row
---

## en

| A MedicationDispense (US output only) hashes `{MedicationRequest id}-{fill number}` (`mdsp-` + 12 hex), one per fill of a take-home prescription (`rxdc-` / `rxopd-`; inpatient orders are administrations, not dispenses), and is built after the death and snapshot gates from the surviving requests, so it names a request that is in the export, is handed over after the prescription was written, and on no day after the snapshot day or on or after the day of death. Every draw (not picked up, pickup delay, pickup time, pharmacy) is a `determinism.sha_*` hash of that key, never the random stream (Issue #4833). | `fhir_r4/medications/dispense.py::build_medication_dispense_resources` | `tests/unit/output/test_us_core_medication_dispense_4833.py::test_ids_and_fills_are_stable_and_independent_of_other_resources` |

## ja

| MedicationDispense (US 出力のみ) の id は `{MedicationRequest id}-{調剤番号}` のハッシュ (`mdsp-` + 16 進 12 桁) で、持ち帰り処方 (`rxdc-` / `rxopd-`) の調剤 1 回につき 1 件 (入院オーダーは投薬であり調剤ではない)。死亡とスナップショットの gate の後、残った処方から作られるため、export 内にある処方を指し、処方の発行後に渡され、スナップショット日の翌日以降にも死亡日以降にも無い。乱数 (未受取・受取までの遅れ・受取時刻・薬局) はすべてこのキーの `determinism.sha_*` ハッシュで、乱数ストリームは使わない (Issue #4833)。 | `fhir_r4/medications/dispense.py::build_medication_dispense_resources` | `tests/unit/output/test_us_core_medication_dispense_4833.py::test_ids_and_fills_are_stable_and_independent_of_other_resources` |
