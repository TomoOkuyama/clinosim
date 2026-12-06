---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| Every drug of an IV chemotherapy regimen has its own entry in `iv_infusion_defaults.yaml` with the infusion time of its label, and every `cycle_orders` entry after the first of an IV regimen states `starts` (Issue #4437), so no drug runs during another that a label orders: pemetrexed first and carboplatin `after_previous` (ALIMTA: "administered after pembrolizumab and prior to platinum chemotherapy"), gemcitabine `after_previous` nab-paclitaxel (ABRAXANE: "Administer gemcitabine immediately after ABRAXANE"). Trastuzumab is 30 minutes (the maintenance 6 mg/kg, label "30-90 minutes"; the 90-minute loading dose is not modelled), gemcitabine 30, nab-paclitaxel 30 (keyed by its display name, never resolved to paclitaxel's 180). No random number is drawn. | `simulator/outpatient_oncology.py::_DosingSchedule`; data `locale/shared/chemo_regimens.yaml`, `locale/shared/iv_infusion_defaults.yaml` | `tests/unit/simulator/test_chemo_label_times_and_starts_4437.py` |

## ja

| 静注の化学療法レジメンの薬はすべて、添付文書の投与時間を持つ項目を `iv_infusion_defaults.yaml` に持ち、IV レジメンの 2 番目以降の `cycle_orders` 項目はすべて `starts` を明記する (Issue #4437)。添付文書が順序を定める薬が別の薬の投与中に走らない: ペメトレキセドが先でカルボプラチンは `after_previous` (ALIMTA: 「administered after pembrolizumab and prior to platinum chemotherapy」)、ゲムシタビンはナブパクリタキセルの `after_previous` (ABRAXANE: 「Administer gemcitabine immediately after ABRAXANE」)。トラスツズマブは 30 分(維持の 6 mg/kg、添付文書「30-90 minutes」。90 分の初回負荷量は模擬しない)、ゲムシタビンは 30 分、ナブパクリタキセルは 30 分(表示名で引き、パクリタキセルの 180 分に解決しない)。乱数は使わない。 | `simulator/outpatient_oncology.py::_DosingSchedule`。データ `locale/shared/chemo_regimens.yaml`、`locale/shared/iv_infusion_defaults.yaml` | `tests/unit/simulator/test_chemo_label_times_and_starts_4437.py` |
