---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 2. Encounters"
section_ja: "## 2. 受診"
kind: row
---

## en

| No result made after the stay is reported after the patient's death (Issue #4448): the culture of a hospital-acquired infection (reported two days after its onset) and the report of an imaging study (issued after its read time) follow the rule of laboratory results, `drop_reports_after_death`: a report timed after the death (`record_death_time`, the `patient.death_datetime` of a deceased record) is removed, a culture from `microbiology` and an imaging study with its report from `extensions["imaging"]`, and the order it answers is cancelled; a report at the death is kept and the infection itself stays. The enrichers apply it after their draws, so no stream moves. | `modules/clinical_course/terminal_course.py::drop_reports_after_death`, `modules/clinical_course/terminal_course.py::record_death_time`, `modules/hai/enricher.py::drop_hai_cultures_after_death`, `modules/imaging/engine.py::_drop_reports_after_death` | `tests/unit/modules/clinical_course/test_reports_after_death_4448.py`, `tests/integration/test_no_report_after_death_4448.py` |

## ja

| 入院後に作られる結果は患者の死亡後に報告されない (Issue #4448): 院内感染の培養 (発症の 2 日後に報告) と画像検査のレポート (読影時間の後に発行) は検査結果と同じ規則 `drop_reports_after_death` に従う。死亡 (`record_death_time`、死亡した記録の `patient.death_datetime`) より後に報告される結果は除かれ (培養は `microbiology` から、画像検査はレポートごと `extensions["imaging"]` から)、それが答えるオーダーは取り消される。死亡時刻ちょうどの報告は残り、感染そのものも残る。enricher は乱数を引いた後に適用するので、どの乱数列も動かない。 | `modules/clinical_course/terminal_course.py::drop_reports_after_death`, `modules/clinical_course/terminal_course.py::record_death_time`, `modules/hai/enricher.py::drop_hai_cultures_after_death`, `modules/imaging/engine.py::_drop_reports_after_death` | `tests/unit/modules/clinical_course/test_reports_after_death_4448.py`, `tests/integration/test_no_report_after_death_4448.py` |
