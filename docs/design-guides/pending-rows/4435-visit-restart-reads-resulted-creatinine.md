---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 6. Discharge and home medications"
section_ja: "## 6. 退院処方と在宅薬"
kind: row
---

## en

| A visit's restart of a held home medication reads only a creatinine resulted by the time it is decided (Issue #4435, the time rule of Issue #4179). The visit's labs are reported after the arrival (`outpatient._lab_result_offset`: two hours), so the restart of a renal hold (Issue #4331) and of an acute kidney injury or lactate hold (Issues #4350, #4434) is decided when the visit's creatinine is reported (`_visit_creatinine_result_time`) and reads the latest creatinine resulted by then (`_visit_creatinine`, `renal.renal_antibiotic_dose.creatinine_resulted_by`), which returns none, not a later result, when none is: the in-stay fallback of `_creatinine_at` to the stay's first result is not used outside a stay. The renewal prescription that carries a restarted drug is issued at that time (`issue_date`); a renewal that restarts nothing keeps the arrival time. The restart's clearance and eGFR are those of that creatinine (`clearance_of_creatinine`, `estimated_gfr_of_creatinine`). Draws nothing. | `simulator/outpatient.py` (`_renewal_prescription`, `_resume_held_medications`, `_restart_renal_holds`, `_renal_rule_at_visit`, `_visit_creatinine`, `_visit_creatinine_result_time`); `modules/renal/renal_antibiotic_dose.py::creatinine_resulted_by` | `tests/unit/simulator/test_visit_restart_reads_resulted_creatinine_4435.py` |

## ja

| 受診での保留中の在宅薬の再開は、判断する時刻までに結果が出たクレアチニンだけを読む (Issue #4435、Issue #4179 の時刻の規則)。受診の検査は来院の後に報告される (`outpatient._lab_result_offset`: 2 時間) ので、腎機能による保留 (Issue #4331) と急性腎障害・乳酸による保留 (Issue #4350、#4434) の再開は、受診のクレアチニンが報告される時刻 (`_visit_creatinine_result_time`) に判断し、その時刻までに結果が出た直近のクレアチニンを読む (`_visit_creatinine`、`renal.renal_antibiotic_dose.creatinine_resulted_by`)。無ければ後の結果ではなく何も返さない: 入院中に入院の最初の結果へ戻る `_creatinine_at` の規則は、入院の外では使わない。再開した薬を載せる継続処方はその時刻に出す (`issue_date`)。何も再開しない継続処方は来院の時刻のままとする。再開の判断に使うクリアランスと eGFR はそのクレアチニンのもの (`clearance_of_creatinine`、`estimated_gfr_of_creatinine`) である。乱数は引かない。 | `simulator/outpatient.py` (`_renewal_prescription`、`_resume_held_medications`、`_restart_renal_holds`、`_renal_rule_at_visit`、`_visit_creatinine`、`_visit_creatinine_result_time`); `modules/renal/renal_antibiotic_dose.py::creatinine_resulted_by` | `tests/unit/simulator/test_visit_restart_reads_resulted_creatinine_4435.py` |
