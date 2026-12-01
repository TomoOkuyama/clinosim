---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 8. FHIR building (Layer 4)"
section_ja: "## 8. FHIR の組み立て (Layer 4)"
kind: row
---

## en

| `clinosim/modules/output/fhir_r4/lib/dosage.py` `apply_timed_infusion(dosage, order)` | The run of a one-time infusion its order times (`single_dose` with `administer_from` and `administer_until`, FOLFOX's 46-hour fluorouracil): `timing.repeat.duration` in hours on the MedicationRequest dosage and on the MedicationAdministration dosage, whose `effectivePeriod` it becomes; a no-op for any other order (Issue #4348). |

## ja

| `clinosim/modules/output/fhir_r4/lib/dosage.py` `apply_timed_infusion(dosage, order)` | オーダーが時間を定める単回の持続静注(`administer_from` と `administer_until` を持つ `single_dose`、FOLFOX の 46 時間フルオロウラシル)の投与時間: MedicationRequest と MedicationAdministration の dosage に `timing.repeat.duration` を時間で記し、後者では `effectivePeriod` になる。それ以外のオーダーには何もしない (Issue #4348)。 |
