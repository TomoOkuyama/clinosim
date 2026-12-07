---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| The daily renal review does not flip an antibiotic between bands on the day-to-day variation of the creatinine (Issue #4421). A modelling choice of clinosim, not a label or guideline rule, and stated as such in `renal_antibiotic_dosing.yaml` (`review_stability`): an order that a review replaced is not replaced again within `dwell_days` (3) of that replacement unless the new clearance is at least `min_band_steps` (2) band edges (`max_crcl` of the order's bands, so vancomycin's table counts alike) from the clearance the running order was decided at; the first review of an order is never held back, nor is an oral withhold. A held change is counted (`renal.antibiotic_dose.review.dwell_held`) and the latest result is read again the next day. | `renal/renal_antibiotic_dose.py::review_renal_dose` | `tests/unit/modules/renal/test_renal_review_dwell_4421.py` |

## ja

| 毎日の腎機能による見直しは、クレアチニンの日々の変動で抗菌薬を区分の間で行き来させない (Issue #4421)。添付文書やガイドラインの規則ではなく clinosim のモデリング上の選択であり、`renal_antibiotic_dosing.yaml` (`review_stability`) にもそう明記する: 見直しで置き換えたオーダーは、その置き換えから `dwell_days` (3 日) 以内には、新しいクリアランスが実行中のオーダーを決めたときのクリアランスから `min_band_steps` (2) 区分境界 (オーダーの区分の `max_crcl`。バンコマイシンの表も同じに数える) 以上離れていない限り、再び置き換えない。オーダーの最初の見直しと経口の投与見合わせは止めない。止めた変更は数え (`renal.antibiotic_dose.review.dwell_held`)、翌日にまた最新の結果を読む。 | `renal/renal_antibiotic_dose.py::review_renal_dose` | `tests/unit/modules/renal/test_renal_review_dwell_4421.py` |
