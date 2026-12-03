---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 9. Narrative wording (Stage 2 templates)"
section_ja: "## 9. Narrative の文言 (Stage 2 テンプレート)"
kind: row
---

## en

| `clinosim/modules/document/narrative/_state_change.py` `Transition` / `classify_transition(prev, cur, rule)` | A course word between two times (new, persisting, improving, worsening, resolved, stable, ...) chosen by a named rule (`FindingCourseRule`, `LabFlagTrendRule`, `LabMeaningfulChangeRule`, `RespiratoryDirectionRule`), Issue #4503; never write the word as a string literal or a decision of your own. |

## ja

| `clinosim/modules/document/narrative/_state_change.py` `Transition` / `classify_transition(prev, cur, rule)` | 2 時点の間の経過の語 (新規、持続、改善、増悪、消失、不変など) を名前つきの規則 (`FindingCourseRule`、`LabFlagTrendRule`、`LabMeaningfulChangeRule`、`RespiratoryDirectionRule`) で選ぶ (Issue #4503)。語を文字列リテラルで書いたり、独自に判定したりしない。 |
