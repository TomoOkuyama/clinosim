---
target: docs/design-guides/narrative-and-document-generation-spec.md
section: "## 2. Planning documents and sections"
section_ja: "## 2. 文書とセクションの計画"
kind: row
---

## en

| A note states only the drug-safety events (avoidances, holds, substitutions, switches, de-escalations of `safety_skip_log`) logged by its authored time (Issue #4560). The narrative context carries each event's logged `timestamp`, and one selection serves the progress note's plan and the LLM context `considered_but_not_prescribed`: an event dated on a later hospital day (`stopped_on_day`) or logged after the note's `authored_datetime` (`_as_of.recorded_by`) is left out, so an avoidance of an order written on day 5, which carries no day number, is not stated by the day-1 note. An event without a logged time is kept; a whole-stay document (discharge and death summaries) keeps every event. | `clinosim/modules/document/narrative/_safety_skips.py::known_by_hospital_day` (`as_of`); `context.py::_build_safety_skips` (`timestamp`) | `tests/unit/modules/document/narrative/test_safety_event_known_at_note_time_4560.py` |

## ja

| 記録は、作成時刻までに記録された薬剤安全イベント (`safety_skip_log` の回避・保留・代替・切替・de-escalation) だけを述べる (Issue #4560)。ナラティブのコンテキストは各イベントの記録時刻 `timestamp` を持ち、経過記録の Plan と LLM コンテキスト `considered_but_not_prescribed` は同じ選別を使う: より後の入院日 (`stopped_on_day`) のイベントと、記録の `authored_datetime` より後に記録されたイベント (`_as_of.recorded_by`) は除く。入院日を持たない、5 日目のオーダーでの回避は 1 日目の記録には書かない。記録時刻のないイベントは残し、入院全体の文書 (退院時要約・死亡時要約) はすべてのイベントを残す。 | `clinosim/modules/document/narrative/_safety_skips.py::known_by_hospital_day` (`as_of`)、`context.py::_build_safety_skips` (`timestamp`) | `tests/unit/modules/document/narrative/test_safety_event_known_at_note_time_4560.py` |
