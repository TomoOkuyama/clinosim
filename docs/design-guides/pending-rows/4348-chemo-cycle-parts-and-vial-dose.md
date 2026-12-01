---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| A chemotherapy cycle charts each part of a drug the regimen gives in parts as its own order and administration (Issue #4348): FOLFOX fluorouracil is the 400 mg/m2 bolus and the 2400 mg/m2 infusion over 46 hours (fluorouracil label 2.2), each converted from the body surface area. A `cycle_orders` entry with `infusion_hours` is one infusion through an ambulatory pump connected at the visit: a one-time order (`single_dose`) given from its administration time (`administer_from`) until that many hours later (`administer_until`, which is also its `end_datetime`); its one administration is charted at the start, within the visit, and runs on after the visit ends, so the MedicationRequest states `timing.repeat.duration` in hours and the MedicationAdministration an `effectivePeriod` of that length. Every `dose` (and `locale_dose`) text of `chemo_regimens.yaml` states one amount, so the structured dose is never the first number of a compound or of a list of alternatives. BCG is one vial of the product coded in the country: "1 vial" (UCUM `{vial}`) of TICE BCG in the US (label: the dose "consists of 1 vial of TICE BCG"), and in Japan the 80 mg of one vial of イムノブラダー膀注用80mg (`locale_dose`; insert: 「本品1本（80mg）」). No random number is drawn. | `simulator/outpatient_oncology.py::chemo_cycle`, `_timed_infusion`; `modules/output/fhir_r4/lib/dosage.py::apply_timed_infusion`; data `locale/shared/chemo_regimens.yaml` | `tests/unit/simulator/test_folfox_infusion_bcg_dose_4348.py`, `tests/unit/locale/test_chemo_regimen_dose_texts_4348.py` |

## ja

| レジメンが複数の部分に分けて投与する薬は、部分ごとにオーダーと投与記録を作る (Issue #4348)。FOLFOX のフルオロウラシルは 400 mg/m2 の急速静注と 2400 mg/m2 の 46 時間持続静注で(フルオロウラシル添付文書 2.2)、それぞれ体表面積から換算する。`cycle_orders` の `infusion_hours` を持つ項目は受診中に接続する携帯型ポンプによる 1 回の持続静注で、投与時刻(`administer_from`)からその時間後(`administer_until`、`end_datetime` も同じ)まで投与する単回オーダー(`single_dose`)とする。投与記録は開始時刻に受診内で 1 件記録し、受診終了後も続くので、MedicationRequest は `timing.repeat.duration` を時間で、MedicationAdministration はその長さの `effectivePeriod` を記す。`chemo_regimens.yaml` の `dose`(と `locale_dose`)のテキストは 1 つの量だけを書き、構造化用量が複合用量や代替品の列挙の最初の数値にならないようにする。BCG は国でコードされた製品の 1 バイアル: 米国は TICE BCG の「1 vial」(UCUM `{vial}`、添付文書: 用量は「1 vial of TICE BCG」)、日本はイムノブラダー膀注用80mg の 1 バイアル分の 80 mg(`locale_dose`、添付文書:「本品1本（80mg）」)。乱数は使わない。 | `simulator/outpatient_oncology.py::chemo_cycle`、`_timed_infusion`。`modules/output/fhir_r4/lib/dosage.py::apply_timed_infusion`。データ `locale/shared/chemo_regimens.yaml` | `tests/unit/simulator/test_folfox_infusion_bcg_dose_4348.py`、`tests/unit/locale/test_chemo_regimen_dose_texts_4348.py` |
