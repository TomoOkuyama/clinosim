---
target: clinosim/modules/prophylaxis/README.md
section: "## Testing"
section_ja: "## テスト"
kind: paragraph
---

## en

`tests/unit/modules/prophylaxis/test_stop_marker_not_running_4379.py` covers the stop marker that is not a running anticoagulant (the rule and the planning check, US and JP), a running anticoagulant that still skips, the prophylaxis and its doses kept until a complication's anticoagulant starts when a bleed stops it later, a complication's anticoagulant stopped during the stay, and a cancelled one.

## ja

`tests/unit/modules/prophylaxis/test_stop_marker_not_running_4379.py` は、実行中の抗凝固薬ではない中止マーカー (規則と計画判定、US と JP)、引き続き予防投与を止める実行中の抗凝固薬、後で出血により中止される合併症の抗凝固薬の開始までの予防投与とその投与、入院中に中止された合併症の抗凝固薬、取り消された抗凝固薬をカバーする。
