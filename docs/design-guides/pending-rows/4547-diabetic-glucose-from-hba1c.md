---
target: docs/design-guides/lab-orders-and-results-spec.md
section: "## 2. True values"
section_ja: "## 2. 真値"
kind: row
---

## en

| A diabetic's baseline (fasting) glucose follows the patient's own HbA1c (Issue #4547): the glycemic control it is read from is the protocol's forced control (diabetic ketoacidosis, hyperosmolar state) when set, else the inverse of the HbA1c map at the patient's HbA1c latent for the encounter, else the default 0.5; the acute drive, stress and meals are added as before. The fasting glucose is linear in HbA1c, 122 mg/dL at 6.0 % and 24.9 mg/dL per HbA1c %, fitted to the mean fasting glucose of the ADAG study by HbA1c group (122, 142, 152, 167 and 178 mg/dL for 5.5-6.49, 6.5-6.99, 7.0-7.49, 7.5-7.99 and 8.0-8.5 %; Wei, Zheng and Nathan, Diabetes Care 2014;37:1048-51) and extrapolated above 8.5 %. | `physiology/engine.py` (`glycemic_control_from_hba1c`, `_add_glucose`, `derive_lab_values`); data `physiology/reference_data/chronic_glycemic_thresholds.yaml` (`glucose`) | `tests/unit/modules/physiology/test_glucose_from_hba1c_4547.py` |

## ja

| 糖尿病患者の基礎 (空腹時) 血糖は患者自身の HbA1c に従う (Issue #4547)。血糖を読む血糖管理は、プロトコルが固定する管理 (糖尿病ケトアシドーシス、高浸透圧高血糖状態) があればそれ、なければその受診時の HbA1c latent における HbA1c 対応の逆関数、それもなければ既定の 0.5。急性の駆動、ストレス、食事は従来どおり加える。空腹時血糖は HbA1c に対して線形で、6.0 % で 122 mg/dL、HbA1c 1 % あたり 24.9 mg/dL。ADAG 研究の HbA1c 群別の平均空腹時血糖 (5.5-6.49、6.5-6.99、7.0-7.49、7.5-7.99、8.0-8.5 % でそれぞれ 122、142、152、167、178 mg/dL。Wei, Zheng and Nathan, Diabetes Care 2014;37:1048-51) に当てはめ、8.5 % より上は外挿する。 | `physiology/engine.py` (`glycemic_control_from_hba1c`, `_add_glucose`, `derive_lab_values`); data `physiology/reference_data/chronic_glycemic_thresholds.yaml` (`glucose`) | `tests/unit/modules/physiology/test_glucose_from_hba1c_4547.py` |
