---
target: clinosim/modules/prophylaxis/README.md
section: "## The bleed hold names the prophylaxis order (Issue #4299)"
section_ja: "## 出血による保留マーカーは予防投与オーダーを指す (Issue #4299)"
kind: paragraph
---

## en

A bleed's hold ends the prophylaxis for the rest of the stay (Issue #4384): `build_dvt_prophylaxis_orders` starts no order at or after the first `complication_hold` stop marker of the regimen drug (`bleed_hold_time`, counted `prophylaxis.bleed_hold.found`), so a renal dose change after the bleed does not start the drug again, and a bleed before the prophylaxis would start leaves it unordered. The bleed's stop action writes no hold of the planned prophylaxis when a complication's anticoagulant ordered at or before the onset already ended it (`prophylaxis_ended_by_anticoagulation`, counted `prophylaxis.planned_course.ended_by_anticoagulation`). The intracranial bleed of a stroke (`hold_antithrombotics`) holds the planned prophylaxis as the other bleeds do; no restart and no mechanical prophylaxis are modelled.

## ja

出血による保留は入院の残りの期間、予防投与を終わらせる (Issue #4384)。`build_dvt_prophylaxis_orders` はレジメン薬の最初の `complication_hold` 中止マーカー (`bleed_hold_time`、カウンタ `prophylaxis.bleed_hold.found`) の時刻以降にオーダーを開始しないので、出血後の腎機能による用量変更で再開されず、予防投与の開始前の出血では予防投与はオーダーされない。発症時刻までにオーダーされた合併症の抗凝固薬がすでに予防投与を終わらせていれば (`prophylaxis_ended_by_anticoagulation`、カウンタ `prophylaxis.planned_course.ended_by_anticoagulation`)、出血の中止 action は予定の予防投与の保留を書かない。脳卒中の頭蓋内出血 (`hold_antithrombotics`) も他の出血と同じく予定の予防投与を保留する。再開と機械的予防はモデル化しない。
