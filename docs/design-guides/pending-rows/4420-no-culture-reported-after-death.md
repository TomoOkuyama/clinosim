---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| No culture is reported after the patient's death (Issue #4420). A culture is reported 2 or 3 days after its collection, so a culture drawn on the last days of a stay that ends in death would be reported after the death. The lab rule applies (`drop_results_after_death`, Issue #3280): a culture whose report is timed after the death is not in the record (`CIFPatientRecord.microbiology`), and the culture orders of its draw (its specimen, ordered at its collection time) are cancelled; a culture reported at or before the death is kept. It runs where the stay's cultures are derived, after the snapshot cut, and draws nothing (each culture has its own sub-seed). Fired counter `microbiology.after_death.dropped`. | `modules/clinical_course/terminal_course.py::drop_cultures_after_death`, `simulator/inpatient.py::_derive_microbiology` | `tests/unit/simulator/test_no_culture_after_death_4420.py` |

## ja

| 患者の死亡より後に培養を報告しない (Issue #4420)。培養は採取の 2〜3 日後に報告されるため、死亡で終わる入院の最後の数日に採取した培養は死亡より後の報告になる。検査の規則 (`drop_results_after_death`、Issue #3280) を同じく適用する: 報告時刻が死亡より後の培養はレコード (`CIFPatientRecord.microbiology`) に残さず、その採取の培養オーダー (同じ検体で、採取時刻に出したもの) を取り消す。死亡時刻以前に報告される培養は残す。入院の培養を導出する箇所でスナップショットでの打ち切りの後に行い、乱数は引かない (培養ごとに専用のサブシードを使う)。発火カウンタ `microbiology.after_death.dropped`。 | `modules/clinical_course/terminal_course.py::drop_cultures_after_death`, `simulator/inpatient.py::_derive_microbiology` | `tests/unit/simulator/test_no_culture_after_death_4420.py` |
