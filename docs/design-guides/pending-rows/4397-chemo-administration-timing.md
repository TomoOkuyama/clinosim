---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| A chemotherapy visit gives its drugs in the regimen's order and times (Issue #4397). A `cycle_orders` entry with `starts: with_previous` starts with the previous entry (a separate bag), one with `starts: after_previous` when every earlier entry given in the clinic has run, and any other 5 minutes per entry after dosing begins; a drug runs for the IV infusion time its administration is charted with (`iv_infusion_defaults.yaml`, looked up by catalog id). FOLFOX follows the US oxaliplatin label (section 2: oxaliplatin and leucovorin "over 120 minutes at the same time in separate bags, followed by fluorouracil 400 mg/m 2 as intravenous bolus over 2-4 minutes, followed by" the infusion): oxaliplatin and leucovorin together over 120 minutes, then the fluorouracil bolus over 3 minutes, then the 46-hour pump. The administration Procedure runs from the start of dosing until the last drug given in the clinic has run; the 46-hour pump, which runs on at home, is in the clinic only at its connection; the configured `duration_minutes` applies only when no drug has an infusion time (an injection, a bladder instillation). The visit lasts until the Procedure ends. No random number is drawn. | `simulator/outpatient_oncology.py::chemo_cycle`, `_DosingSchedule`; `modules/output/fhir_r4/lib/dosage.py::iv_administration_minutes`; data `locale/shared/chemo_regimens.yaml`, `locale/shared/iv_infusion_defaults.yaml` | `tests/unit/simulator/test_folfox_administration_timing_4397.py` |

## ja

| 化学療法の受診ではレジメンの順序と時間で薬を投与する (Issue #4397)。`cycle_orders` の項目で `starts: with_previous` のものは前の項目と同時に(別バッグで)、`starts: after_previous` のものは受診内で先に投与した項目がすべて終わってから開始し、それ以外は投与開始から項目ごとに 5 分ずつずらす。各薬の投与時間は投与記録に記す静注時間(`iv_infusion_defaults.yaml`、カタログ id で引く)とする。FOLFOX は米国のオキサリプラチン添付文書(2 項: オキサリプラチンとロイコボリンを「over 120 minutes at the same time in separate bags, followed by fluorouracil 400 mg/m 2 as intravenous bolus over 2-4 minutes, followed by」持続静注)に従い、オキサリプラチンとロイコボリンを同時に 120 分、続いてフルオロウラシル急速静注を 3 分、その後 46 時間ポンプとする。投与の Procedure は投与開始から受診内で投与した最後の薬が終わるまでとし、在宅で続く 46 時間ポンプは接続時点だけを受診内とする。設定の `duration_minutes` は投与時間を持つ薬がないとき(注射、膀胱内注入)だけ使う。受診は Procedure の終了まで続く。乱数は使わない。 | `simulator/outpatient_oncology.py::chemo_cycle`、`_DosingSchedule`。`modules/output/fhir_r4/lib/dosage.py::iv_administration_minutes`。データ `locale/shared/chemo_regimens.yaml`、`locale/shared/iv_infusion_defaults.yaml` | `tests/unit/simulator/test_folfox_administration_timing_4397.py` |
