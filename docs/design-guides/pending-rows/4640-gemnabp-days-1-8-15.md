---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| A GemNabP cycle has a chemotherapy visit on each of Days 1, 8 and 15 of its 28 days (Issue #4640), each giving nab-paclitaxel 125 mg/m2 then gemcitabine 1000 mg/m2 (ABRAXANE label 2.4: "Days 1, 8, and 15 of each 28-day cycle", gemcitabine "immediately after ABRAXANE"). The `day: 8` and `day: 15` entries of `chemo_regimens.yaml` are those visits' orders (a visit 7 and 14 days after Day 1), and the regimen's `pretreatment_labs_days: [1, 8, 15]` has each of them start with the blood count the label asks for before every dose (ABRAXANE 5.1; gemcitabine 5.2). A day that falls after the window or in the next year is not emitted; the number of cycles stays at `course_cycles`. No random number is drawn. | `modules/population/_chemo.py::_chemo_cycle_events`; `simulator/phases/_healthcare_calendar.py::chemo_visit_spec`; data `locale/shared/chemo_regimens.yaml` | `tests/unit/simulator/test_gemnabp_days_4640.py` |

## ja

| GemNabP の周期は 28 日のうち Day 1、8、15 のそれぞれに化学療法の受診を持ち、各受診でナブパクリタキセル 125 mg/m2、続いてゲムシタビン 1000 mg/m2 を投与する (Issue #4640。ABRAXANE 添付文書 2.4「Days 1, 8, and 15 of each 28-day cycle」、ゲムシタビンは「immediately after ABRAXANE」)。`chemo_regimens.yaml` の `day: 8` と `day: 15` の項目がその受診のオーダーで (Day 1 の 7 日後と 14 日後の受診)、レジメンの `pretreatment_labs_days: [1, 8, 15]` により各受診は、添付文書が毎回の投与前に求める血球数 (ABRAXANE 5.1、ゲムシタビン 5.2) から始まる。観察期間の後や翌年になる日は出さず、周期数は `course_cycles` のままである。乱数は使わない。 | `modules/population/_chemo.py::_chemo_cycle_events`、`simulator/phases/_healthcare_calendar.py::chemo_visit_spec`。データ `locale/shared/chemo_regimens.yaml` | `tests/unit/simulator/test_gemnabp_days_4640.py` |
