---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

A home anticoagulant or antiplatelet an intracranial bleed held is a held medication too (Issue #4337): `discharge_rx._hold_bleed_antithrombotics` takes it off the discharge prescription and logs it under `DISCHARGE_BLEED_WITHHOLD_RULE` when the complication effects name its hold as kept at discharge (`discharge_held`), and `helpers._note_held_medications` records each home medication at admission so logged (`_bleed_withheld_home_medications`, the shared `_logged_home_medication_holds` of the renal holds) with the reason `bleed` and the logged reason text. No visit restarts it (the hemorrhagic stroke protocol's restart rule is not applied to a hemorrhagic transformation); a later discharge prescription that carries the drug ends the hold.

## ja

頭蓋内出血が保留した在宅の抗凝固薬・抗血小板薬も保留中の薬とする(Issue #4337)。合併症の退院時の影響がその保留を退院時にも続けるもの(`discharge_held`)とするとき、`discharge_rx._hold_bleed_antithrombotics` は退院処方から外して `DISCHARGE_BLEED_WITHHOLD_RULE` で記録し、`helpers._note_held_medications` はそのように記録された入院時の在宅薬(`_bleed_withheld_home_medications`。腎機能による保留と共通の `_logged_home_medication_holds`)を、理由 `bleed` と記録された理由の文とともに記録する。どの受診も再開しない(出血性脳卒中プロトコルの再開規則は出血性変化には適用しない)。その薬を載せる後の退院処方で保留は終わる。
