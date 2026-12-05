---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| A medication an ED visit gives once (frequency `ONCE`, the default of an ED treatment without a stated frequency, Issue #2866) is flagged `single_dose` (Issue #4569), like every other one-time dose: it runs no course, so it is not a running order beside another order of its drug (the oral and the intravenous acetaminophen 1000 mg given once in a JP ED visit for low back pain), and the supersede step, the repeat check and the narrative treat it as one dose. Its single administration and its FHIR timing (`count` 1) are unchanged. Draws nothing. | `simulator/emergency.py::_simulate_ed_visit` | `tests/unit/simulator/test_one_running_order_in_stay_4569.py` |

## ja

| 救急外来の受診で 1 回だけ投与する薬剤(頻度 `ONCE`。頻度の記載がない救急の治療の既定値、Issue #2866)は、他の単回投与と同じく `single_dose` とする(Issue #4569)。投与経過を持たないので、同じ薬剤の他のオーダーと並んで動いているオーダーにはならない(日本の腰痛の救急受診で 1 回ずつ投与したアセトアミノフェン 1000mg の経口と静注)。置き換えの処理、重複の確認、叙述も 1 回の投与として扱う。1 回の投与記録と FHIR のタイミング(`count` 1)は変わらない。乱数は引かない。 | `simulator/emergency.py::_simulate_ed_visit` | `tests/unit/simulator/test_one_running_order_in_stay_4569.py` |
