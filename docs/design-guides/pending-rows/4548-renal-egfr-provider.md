---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/renal/renal_antibiotic_dose.py` `estimated_gfr_of_creatinine(patient, at, creatinine, country)` / `estimated_gfr_at(patient, at, context)` | The eGFR (mL/min/1.73 m2) of a creatinine the caller chose, or of the creatinine `creatinine_clearance` reads at a time, by the country's equation (`physiology/egfr.py` `estimated_gfr`) at the patient's age in completed years: the renal provider's eGFR for a drug label stated in eGFR (Issue #4548). |

## ja

| `clinosim/modules/renal/renal_antibiotic_dose.py` `estimated_gfr_of_creatinine(patient, at, creatinine, country)` / `estimated_gfr_at(patient, at, context)` | 呼び出し側が選んだクレアチニン、またはある時点で `creatinine_clearance` が読むクレアチニンの eGFR (mL/min/1.73 m2) を、国の推算式 (`physiology/egfr.py` の `estimated_gfr`) と満年齢で求める。添付文書が eGFR で示す薬に使う腎機能の提供関数 (Issue #4548)。 |
