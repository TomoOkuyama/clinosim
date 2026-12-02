---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 6. Discharge and home medications"
section_ja: "## 6. 退院処方と在宅薬"
kind: row
---

## en

| A chronic medication whose label dose differs by country is one entry per country in `chronic_medications.yaml`, each with `locale_exclude` naming the other country (Issue #4452: rivaroxaban for I26 / I82 is 20 mg in the US and 15 mg in Japan, the PMDA insert's maintenance dose after the first 21 days; carvedilol of I50 likewise, Issue #2612). The activator drops the entries of the other country before its categorical or Bernoulli draw, so both countries draw the same patients and the home medication, the admission continuation, the discharge prescription and the outpatient renewal all carry the country's dose. A dose is not branched on the country in code. | `modules/patient/activator.py::derive_home_medications`; data `locale/shared/chronic_medications.yaml` | `tests/unit/modules/patient/test_vte_rivaroxaban_dose_4452.py`, `tests/unit/modules/patient/test_carvedilol_strength_2612.py` |

## ja

| 国により添付文書の用量が異なる慢性薬は、`chronic_medications.yaml` に国ごとに 1 エントリとし、それぞれ他の国を `locale_exclude` に挙げる (Issue #4452: I26 / I82 のリバーロキサバンは米国 20 mg、日本は PMDA 添付文書の最初の 21 日後の維持用量 15 mg。I50 のカルベジロールも同様、Issue #2612)。賦活は他国のエントリを、カテゴリ抽選またはベルヌーイ抽選の前に除くため、両国で同じ患者が抽選され、在宅薬・入院時継続・退院処方・外来更新はその国の用量を持つ。用量はコードで国により分岐しない。 | `modules/patient/activator.py::derive_home_medications`; データ `locale/shared/chronic_medications.yaml` | `tests/unit/modules/patient/test_vte_rivaroxaban_dose_4452.py`, `tests/unit/modules/patient/test_carvedilol_strength_2612.py` |
