---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/order/frequency.py` `is_as_needed_frequency`, `frequency_in_text`, `resolve_timing_repeat` | Whether a frequency label is as-needed, the frequency a dose text states, and the cadence of a label (the simulator, the narrative and the FHIR adapter all read these; the FHIR adapter only builds the Timing). |

## ja

| `clinosim/modules/order/frequency.py` `is_as_needed_frequency`, `frequency_in_text`, `resolve_timing_repeat` | 頻度ラベルが頓用か、用量文が述べる頻度、ラベルの頻度 (simulator・narrative・FHIR アダプターが共通に読む。FHIR アダプターは Timing を組み立てるだけ)。 |
