---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 6. Discharge and home medications"
section_ja: "## 6. 退院処方と在宅薬"
kind: row
---

## en

| An oral step-down course begun in hospital (Issue #4113, the `step_down` row of §4) continues at discharge for the days it has left: its `discharge_oral` entry is prescribed for the course's `duration_days` less the days on which the stay charted a dose of it (given, held or refused: a day of the course passed), and is left off once the course ended in hospital. A stay that ends before the switch prescribes the whole course; a cancelled order is no course. The asthma exacerbation's oral corticosteroid thus totals its 5 days in hospital and at home instead of 5 days at home after the stay. Draws nothing. | `modules/order/step_down.py::step_down_days_left`, called by `simulator/inpatient.py::_finalize_discharge`; `simulator/discharge_rx.py::build_discharge_rx` (`course_days_left`) | `tests/unit/modules/order/test_asthma_steroid_step_down_4113.py` |

## ja

| 院内で開始した経口への切り替えの投与期間 (Issue #4113、§4 の `step_down` の行) は、退院時に残りの日数だけ続ける: `discharge_oral` の項目を、投与期間の `duration_days` から入院中にその投与を記録した日数 (投与、保留、拒否のいずれも投与期間の 1 日が過ぎた) を引いた日数で処方し、入院中に投与期間が終わったときは処方しない。切り替えの前に退院したときは投与期間すべてを処方し、取り消されたオーダーは投与期間としない。これにより喘息発作の経口ステロイドは、退院後の 5 日間ではなく、入院中と退院後を合わせて 5 日間になる。乱数は引かない。 | `modules/order/step_down.py::step_down_days_left`、呼び出しは `simulator/inpatient.py::_finalize_discharge`。`simulator/discharge_rx.py::build_discharge_rx` (`course_days_left`) | `tests/unit/modules/order/test_asthma_steroid_step_down_4113.py` |
