---
target: docs/design-guides/narrative-and-document-generation-spec.md
section: "## 3. Wording clinical facts"
section_ja: "## 3. 臨床事実の言い表し"
kind: row
---

## en

| The Plan line of a drug held at an earlier encounter states the hold reason as a sentence of its own, never inside a clause (Issue #4428). A logged hold reason is a noun phrase ("renal function impairment"), a clause ("antithrombotic stopped in hospital for bleeding, not restarted at discharge") or a sentence of the reason table, so `outpatient_results.hold_resumed`, `hold_continued` and `hold_stopped` read "{drug}: held on {date}. Reason: {reason}. Hold continued today." / 「{drug}: {date} に保留。理由: {reason}。本日も保留を継続。」, not "held on {date} for {reason}" / 「{reason}のため保留」, which a clause breaks (「…再開しないのため保留」). The span variants (`_span`) state the reason in brackets and read for every reason too. | `clinosim/modules/document/narrative/renderers/section_builders/outpatient_soap.py::_compose_safety_hold_lines`; phrases `outpatient_results.hold_*` of `narrative_phrases.yaml` | `tests/unit/document/test_visit_hold_line_reason_4428.py` |

## ja

| 以前の受診で保留した薬の Plan の行は、保留の理由を節の中に入れず、独立した 1 文で述べる (Issue #4428)。記録される保留の理由は、名詞句 (「腎機能低下」)、節 (「出血のため入院中に中止した抗血栓薬を退院時に再開しない」)、または理由の表の文なので、`outpatient_results.hold_resumed`、`hold_continued`、`hold_stopped` は「{drug}: {date} に保留。理由: {reason}。本日も保留を継続。」と書き、節だと崩れる (「…再開しないのため保留」) 「{reason}のため保留」の形にはしない。期間の行 (`_span`) は理由を括弧で述べ、どの理由でも読める。 | `clinosim/modules/document/narrative/renderers/section_builders/outpatient_soap.py::_compose_safety_hold_lines`; `narrative_phrases.yaml` の句 `outpatient_results.hold_*` | `tests/unit/document/test_visit_hold_line_reason_4428.py` |
