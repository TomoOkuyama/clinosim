---
target: clinosim/modules/clinical_course/README.md
section: "## Testing"
section_ja: "## テスト"
kind: item
---

## en

- [`tests/unit/modules/clinical_course/test_reports_after_death_4448.py`](../../../tests/unit/modules/clinical_course/test_reports_after_death_4448.py) — no HAI culture and no imaging report after the death: the report due after it is removed and its order cancelled, a report before it and a survivor's are kept (Issue #4448).

## ja

- [`tests/unit/modules/clinical_course/test_reports_after_death_4448.py`](../../../tests/unit/modules/clinical_course/test_reports_after_death_4448.py) — 死亡後に院内感染の培養も画像検査のレポートもない: 死亡後に報告される結果は除かれそのオーダーは取り消され、死亡前の報告と生存者の報告は残る (Issue #4448)。
