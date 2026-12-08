---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| The dose of a GemNabP visit follows the blood count the visit resulted (Issue #4665). The regimen's `count_dose_rule` (`chemo_regimens.yaml`) gives, per country, rulesets of the drugs each governs, the count bands (best first), the Day-1 delay threshold, the dose level of each band on Day 8 and on Day 15 by the Day-8 band, and the dose of each level: US from the ABRAXANE label's Tables 3 and 4 (both drugs), JP nab-paclitaxel from the アブラキサン insert's C法 table (levels 125, 100, 75 mg/m2) and JP gemcitabine from its own insert (delayed when the white-cell count is below 2000/uL or platelets below 70,000/uL, no dose levels). A reduced level is the order's dose (the Day-15 level reads the Day-8 band the patient's `visit_ledger.chemo_count_bands` holds; the level carries to the next cycle, Issue #4689); a Day-1 delay or a Day-8/15 withhold keeps the order and charts the administration as `held` with `hold_reason` (`medication_hold_reasons.yaml`) and no actual time, and a visit where every dose is held has no administration Procedure. A count the visit did not result is not judged (the GemNabP visit results `ANC`, Issue #4688). Draws no random number; a regimen without `count_dose_rule` is unchanged. | `modules/order/chemo_count_dose.py::decide_count_dose`; `simulator/outpatient_oncology.py::_count_decisions`, `chemo_cycle`; data `locale/shared/chemo_regimens.yaml` | `tests/unit/simulator/test_gemnabp_count_dose_4665.py` |

## ja

| GemNabP の受診の用量は、その受診で結果が出た血球数に従う (Issue #4665)。レジメンの `count_dose_rule` (`chemo_regimens.yaml`) が国別に、各ルールセットが支配する薬剤、血球数の区分 (良い順)、Day 1 の延期基準、Day 8 の区分ごとの用量段階、Day 8 の区分ごとの Day 15 の用量段階、各段階の用量を持つ。US は ABRAXANE 添付文書の Table 3 と 4 (両薬剤)、JP のナブパクリタキセルはアブラキサン添付文書の C法の表 (125、100、75 mg/m2)、JP のゲムシタビンはその添付文書 (白血球数 2000/uL 未満または血小板数 70,000/uL 未満で延期、用量段階なし) による。減量段階はオーダーの用量になり (Day 15 の段階は患者の `visit_ledger.chemo_count_bands` が持つ Day 8 の区分を読み、段階は次の周期へ引き継がれる。Issue #4689)、Day 1 の延期または Day 8/15 の休薬はオーダーを残して投与を `held` と `hold_reason` (`medication_hold_reasons.yaml`)、実施時刻なしで記録し、全用量が保留の受診は投与 Procedure を持たない。受診で結果が出なかった血球数は判定しない (GemNabP の受診は `ANC` の結果を出す。Issue #4688)。乱数は使わず、`count_dose_rule` のないレジメンは変わらない。 | `modules/order/chemo_count_dose.py::decide_count_dose`、`simulator/outpatient_oncology.py::_count_decisions`、`chemo_cycle`。データ `locale/shared/chemo_regimens.yaml` | `tests/unit/simulator/test_gemnabp_count_dose_4665.py` |
