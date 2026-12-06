---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 6. Discharge and home medications"
section_ja: "## 6. 退院処方と在宅薬"
kind: row
---

## en

| US enoxaparin at a creatinine clearance below 30 mL/min is dosed, not held (Issue #4432). The Lovenox label (2.3 Table 1, 8.7) gives 30 mg once daily for prophylaxis there instead of the 40 mg once daily of 2.2, so the US has an entry under `oral_bands` of `renal_antibiotic_dosing.yaml` (a band is read for an item of any route) and no `withhold_max_crcl` limit; the admission order of a home enoxaparin, the discharge item and the visit's restart read that one band. Japan has no band: the package insert contraindicates enoxaparin below 30 mL/min, so the Japanese limit stays in `renal_medication_rules.yaml`. A drug has one admission renal rule per country, a band or a withhold limit (`test_one_admission_renal_rule_per_drug`). The treatment regimen of Table 1 (1 mg/kg once daily) is not a band: no simulator item carries it. | `modules/renal/reference_data/renal_antibiotic_dosing.yaml` (`oral_bands.enoxaparin`); `modules/drug_safety/reference_data/renal_medication_rules.yaml` (`withhold_max_crcl`) | `tests/unit/simulator/test_home_drug_renal_band_4319.py` |

## ja

| クレアチニンクリアランスが 30 mL/min 未満の米国のエノキサパリンは保留せず減量する (Issue #4432)。Lovenox の添付文書 (2.3 Table 1、8.7) は、予防では 2.2 の 40 mg 1日1回ではなく 30 mg 1日1回とする。米国は `renal_antibiotic_dosing.yaml` の `oral_bands` に項目を持ち (帯は経路を問わず項目に適用する)、`withhold_max_crcl` の上限は持たない。持参薬の入院時指示、退院処方、受診での再開は同じ帯を読む。日本には帯がない。添付文書が 30 mL/min 未満を禁忌とするため、日本の上限は `renal_medication_rules.yaml` に残す。薬は国ごとに入院時の腎の規則を 1 つ持つ (帯か保留の上限、`test_one_admission_renal_rule_per_drug`)。Table 1 の治療レジメン (1 mg/kg 1日1回) は帯でなく、シミュレータのどの項目も持たない。 | `modules/renal/reference_data/renal_antibiotic_dosing.yaml` (`oral_bands.enoxaparin`); `modules/drug_safety/reference_data/renal_medication_rules.yaml` (`withhold_max_crcl`) | `tests/unit/simulator/test_home_drug_renal_band_4319.py` |
