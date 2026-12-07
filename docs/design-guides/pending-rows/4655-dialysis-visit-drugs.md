---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| A scheduled visit administers the `treatment` entries of its protocol that carry a `drug_id` (Issue #4655: the circuit heparin and the epoetin alfa of a hemodialysis session; the sedation of a colonoscopy, `given_as: sedation`, is unchanged): one medication order and one MedicationAdministration each, given when the procedure starts by the nurse who took the vitals (no staff draw), with the dose of the patient's country stated by the entry (`locale_dose`, per kg of the patient's weight when the label says so, read from the label) and, when the entry has `given_when`, only while the visit's true value of that lab is below the country's limit (epoetin alfa while hemoglobin is below 11 g/dL in the US, 12 g/dL in JP). The probability draw of every entry is unchanged. | `simulator/screening_visit.py::screening_visit_spec`; `simulator/outpatient.py::_visit_treatment_drugs`; `encounter/protocol.py` (`_Treatment`, `_TreatmentDose`, `_GivenWhen`) | `tests/unit/simulator/test_dialysis_visit_drugs_4655.py` |

## ja

| 予定受診は、プロトコルの `treatment` のうち `drug_id` を持つ項目を投与する (Issue #4655: 血液透析の回路ヘパリンとエポエチン アルファ。大腸内視鏡の鎮静 `given_as: sedation` は変更なし)。各項目につき薬剤オーダーと MedicationAdministration を 1 件ずつ、処置開始時にバイタルを測った看護師の名義で記録する (スタッフの抽選なし)。用量は項目が示す患者の国の用量 (`locale_dose`、添付文書が体重あたりで示す場合は患者の体重あたり。添付文書から読んだ値) で、項目に `given_when` がある場合は、その受診の検査の真値が国ごとの上限を下回る間に限る (エポエチン アルファはヘモグロビンが US 11 g/dL、JP 12 g/dL 未満の間)。各項目の確率の抽選は変更しない。 | `simulator/screening_visit.py::screening_visit_spec`; `simulator/outpatient.py::_visit_treatment_drugs`; `encounter/protocol.py` (`_Treatment`, `_TreatmentDose`, `_GivenWhen`) | `tests/unit/simulator/test_dialysis_visit_drugs_4655.py` |
