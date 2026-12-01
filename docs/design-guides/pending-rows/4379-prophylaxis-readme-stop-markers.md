---
target: clinosim/modules/prophylaxis/README.md
section: "## The planned prophylaxis uses this rule (Issue #4318)"
section_ja: "## 予定された予防投与も同じ規則を使う (Issue #4318)"
kind: paragraph
---

## en

The stay's medication orders the rule reads are the orders of their medication courses (`order.medication_course.medication_courses`, Issue #4379): a `DISCONTINUE: <drug>` stop marker ends a course and is not a drug, so the stop of an anticoagulant is never read as a running one. An anticoagulant a complication started ends the prophylaxis at its order time even when a bleed stops it later: the prophylaxis given before it stays on the record (its last order stopped with the reason `therapeutic_anticoagulation`), and no prophylaxis is ordered again after the stop.

## ja

規則が読む入院の薬剤オーダーは、その投与コースのオーダーである (`order.medication_course.medication_courses`、Issue #4379)。`DISCONTINUE: <drug>` の中止マーカーはコースを終わらせるもので薬ではないため、抗凝固薬の中止を実行中の抗凝固薬と読むことはない。合併症が始めた抗凝固薬は、後で出血により中止されても、その指示時刻で予防投与を終わらせる: それより前の予防投与は記録に残り (最後のオーダーは理由 `therapeutic_anticoagulation` で中止)、中止の後に予防投与を再び発注することはない。
