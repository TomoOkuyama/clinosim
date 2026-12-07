---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| A running order whose label states a supplemental dose after each hemodialysis session (US piperacillin/tazobactam 0.75 g "following each hemodialysis session on hemodialysis days"; US aztreonam one-eighth of the initial dose "after each hemodialysis session", 250 mg of the 2 g reference dose) gets that dose charted as an administration at the end of each hemodialysis session of the stay (Issue #4657): the band records the dose on the order (`Order.hemodialysis_supplemental_dose_mg`, simulator-internal, not written to the CIF) when it applies the hemodialysis row, and the day loop's MAR step adds one `given` administration per carrying order that is running at the session's end (placed, started, within its course), with the order's route and a staff member drawn from `post_dialysis_mar_seed`. The stay's own stream is not read and an order without the field, or a stay without a session, charts nothing. | `modules/order/post_dialysis_dose.py::post_dialysis_administrations`; `simulator/inpatient_dialysis.py::post_dialysis_doses`; `renal/renal_antibiotic_dose.py::_apply_band` | `tests/unit/simulator/test_inpatient_dialysis_4656.py`; `tests/integration/test_inpatient_dialysis_4656.py` |

## ja

| 血液透析のたびの追加投与を添付文書が定める実行中のオーダー (米国のピペラシリン/タゾバクタム 0.75 g「following each hemodialysis session on hemodialysis days」、米国のアズトレオナムは初回用量の 8 分の 1「after each hemodialysis session」で基準用量 2 g の 250 mg) は、入院中の血液透析の終了時刻ごとにその用量を投与として記録する (Issue #4657): 区分が血液透析の行を適用するときにオーダーへ用量を記録し (`Order.hemodialysis_supplemental_dose_mg`。シミュレーター内部の値で CIF には書かない)、日ごとのループの MAR の段階が、透析の終了時刻に実行中 (オーダー済み、開始済み、投与期間内) でその値をもつオーダーごとに、`given` の投与を 1 件、オーダーの投与経路で、`post_dialysis_mar_seed` から引いた職員で加える。入院自身の乱数列は読まない。値をもたないオーダーや透析のない入院は何も記録しない。 | `modules/order/post_dialysis_dose.py::post_dialysis_administrations`; `simulator/inpatient_dialysis.py::post_dialysis_doses`; `renal/renal_antibiotic_dose.py::_apply_band` | `tests/unit/simulator/test_inpatient_dialysis_4656.py`; `tests/integration/test_inpatient_dialysis_4656.py` |
