---
target: docs/design-guides/lab-orders-and-results-spec.md
section: "## 2. True values"
section_ja: "## 2. 真値"
kind: row
---

## en

| The FHIR export judges a result against the medications the encounter started with (the record's `home_medications_at_admission`, the list the simulator passed to `medications_in_effect` for that result), not against the patient block, which is the list when the record was written and which a later stay may have changed (Issue #4332). A record without that list falls back to the patient block. | `output/fhir_r4/labs/observations.py::_encounter_home_medications` | `tests/unit/output/test_inr_range_medications_at_result_4332.py` |

## ja

| FHIR 出力は、結果をその受診が始まった時点の薬(レコードの `home_medications_at_admission`、シミュレータがその結果について `medications_in_effect` に渡した一覧)で判断する。レコードを書いた時点の一覧である患者ブロックは、後の入院で変わっていることがあるので使わない (Issue #4332)。その一覧を持たないレコードは患者ブロックに戻る。 | `output/fhir_r4/labs/observations.py::_encounter_home_medications` | `tests/unit/output/test_inr_range_medications_at_result_4332.py` |
