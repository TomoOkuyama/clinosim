---
target: docs/design-guides/narrative-and-document-generation-spec.md
section: "## 3. Wording clinical facts"
section_ja: "## 3. 臨床事実の言い表し"
kind: row
---

## en

| A note judges a fever and a low SpO2 with one cut-off each (Issue #4559), the `fever` and `low_spo2` findings of `observation/reference_data/clinical_findings.yaml` with their exit thresholds. A fever is present at 38.0 °C or more (the CDC definition) and gone below its exit threshold of 37.5 °C in the progress note's course item (from 37.5 to 38.0 °C borderline, no course stated), its Subjective ("Fever trending down" / 「熱型下降」 once the period's maximum is below it) and the ROS `fever_present` rule. An SpO2 is low below 94 % in the exam, the course item, the Subjective ("SpO2 93% (desaturation trend)" / 「SpO2 93% と低下傾向」) and the outpatient Assessment ("Hypoxemia" / 「低酸素血症」; below 90 % the severe wording), and recovered above its exit threshold of 95 %; a patient with a lower own target (COPD 88 %) is judged by that floor with the same margin. The exit threshold 37.5 °C has no source read (the more conservative of the two values in use before). | `observation/reference_data/clinical_findings.yaml` (`fever`, `low_spo2`, `severe_hypoxemia`); `renderers/_composers.py::compose_progress_subjective_from_state`, `_ros_contradictions.py::fever_present`, `_visit_reason.py::vital_findings` | `tests/unit/modules/document/narrative/test_one_finding_cut_off_per_note_4559.py` |

## ja

| 記録は発熱と SpO2 低下をそれぞれ 1 つの閾値で判定する (Issue #4559)。`observation/reference_data/clinical_findings.yaml` の `fever` と `low_spo2` の所見とその解除閾値である。発熱は 38.0 °C 以上 (CDC の定義) で、経過記録の経過項目 (37.5〜38.0 °C は境界域で経過を述べない)、S (期間の最高値が下回れば「熱型下降」/ "Fever trending down") と ROS の `fever_present` 規則では解除閾値 37.5 °C 未満でなくなる。SpO2 は診察所見、経過項目、S (「SpO2 93% と低下傾向」/ "SpO2 93% (desaturation trend)") と外来の A (「低酸素血症」/ "Hypoxemia"、90 % 未満は重度の表現) で 94 % 未満を低下とし、解除閾値 95 % を超えれば回復とする。より低い目標値をもつ患者 (COPD 88 %) はその下限と同じマージンで判定する。解除閾値 37.5 °C は出典を読んでいない (以前使われていた 2 つの値のうち保守的なほう)。 | `observation/reference_data/clinical_findings.yaml` (`fever`、`low_spo2`、`severe_hypoxemia`)、`renderers/_composers.py::compose_progress_subjective_from_state`、`_ros_contradictions.py::fever_present`、`_visit_reason.py::vital_findings` | `tests/unit/modules/document/narrative/test_one_finding_cut_off_per_note_4559.py` |
