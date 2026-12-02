---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

The complication an archetype day's `complication_treatment` treats is recorded (Issue #4400): `daily_loop._start_archetype_treatments` records it through `daily_loop._record_complication`, the writer `_apply_complications` uses for a drawn complication (onset day, noon-of-day onset, `source="daily_loop"`), unless the stay already has it, and `_apply_complications` neither records nor treats again a drawn complication the record already has (`_has_complication`); the draws of the stay are unchanged.

## ja

archetype の日の `complication_treatment` が治療する合併症を記録する (Issue #4400)。`daily_loop._start_archetype_treatments` は、入院がすでに持つ場合を除き、`_apply_complications` が引いた合併症に使う書き手 `daily_loop._record_complication` (発症日、その日の正午の発症時刻、`source="daily_loop"`) でこれを記録し、`_apply_complications` は記録がすでに持つ合併症を引いても再び記録も治療もしない (`_has_complication`)。入院の乱数の引きは変わらない。
