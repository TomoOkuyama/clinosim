---
target: docs/design-guides/narrative-and-document-generation-spec.md
section: "## 3. Wording clinical facts"
section_ja: "## 3. 臨床事実の言い表し"
kind: row
---

## en

| A lab result counts as changed against the previous result of its analyte by one rule (Issue #4558), applied inside `lab_trend`, so the progress note's key-lab course line and the per-lab trend line of the LLM context (`lab_trend_today`) state the same changes: a direction (improving / worsening) needs the flag severity to change or, at the same severity, a move beyond the stable band (`progress_course.yaml` `lab_course.stable_relative_change`, 0.1 of the previous value), and the move must be meaningful (`lab_course.min_absolute_change` of the analyte in its unit, or `min_relative_change`, 0.2 of the previous value); otherwise the result is stable. A flag crossing by a small change (glucose 106 → 114 mg/dL) is stated in neither place; CRP 2.77 → 0.38 mg/dL is "Key labs improving" / 「主要検査は改善傾向」 in the course line and "improving" / 「改善」 in the trend line. Only creatinine 0.3 mg/dL has a source (KDIGO 2012); the other numbers are model choices marked in the YAML. | `clinosim/modules/document/narrative/lab_timeseries.py::lab_trend` (`_meaningful`); `_progress_course.py::lab_change_rule` | `tests/unit/modules/document/narrative/test_one_lab_change_rule_4558.py` |

## ja

| 検査結果が同じ項目の前回の結果から変化したかは 1 つの規則で決める (Issue #4558)。規則は `lab_trend` の中で適用するので、経過記録の主要検査の経過の行と LLM コンテキストの検査ごとの推移の行 (`lab_trend_today`) は同じ変化を述べる: 方向 (改善・増悪) には、フラグの重さが変わるか、同じ重さでは安定の帯 (`progress_course.yaml` の `lab_course.stable_relative_change`、前回値の 0.1) を超える動きが要り、さらにその動きが意味のある変化 (項目の単位での `lab_course.min_absolute_change`、または `min_relative_change`、前回値の 0.2) でなければならない。そうでなければ不変とする。小さな変化でフラグをまたぐ結果 (血糖 106 → 114 mg/dL) はどちらにも書かず、CRP 2.77 → 0.38 mg/dL は経過の行で「主要検査は改善傾向」/ "Key labs improving"、推移の行で「改善」/ "improving" となる。出典があるのはクレアチニン 0.3 mg/dL (KDIGO 2012) だけで、ほかの数値はモデル上の選択として YAML に記す。 | `clinosim/modules/document/narrative/lab_timeseries.py::lab_trend` (`_meaningful`)、`_progress_course.py::lab_change_rule` | `tests/unit/modules/document/narrative/test_one_lab_change_rule_4558.py` |
