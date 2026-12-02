---
target: docs/design-guides/lab-orders-and-results-spec.md
section: "## 2. True values"
section_ja: "## 2. 真値"
kind: row
---

## en

| A home medication withheld on admission for the kidneys follows the washout rule from the admission day as a protocol-held one does (Issue #4270): its `admission_hold` stop marker ends the course the patient was on before admission, so a Japanese home warfarin withheld below 15 mL/min carries its full effect on the admission INR and none 5 days later, judged against the general range from the day after admission; the effect is no longer kept for the whole stay. | `observation/engine.py` (`_effect_course`, `medication_effect_share`, `medications_in_effect`), `physiology/engine.py::medication_flags_from_context` | `tests/unit/simulator/test_admission_renal_hold_stop_marker_4270.py` |

## ja

| 腎機能のため入院時に保留した常用薬は、プロトコルによる保留と同じく入院日から washout の規則に従う (Issue #4270): その `admission_hold` の中止マーカーが入院前に服用していたコースを終わらせるので、15 mL/min 未満で投与しない日本の在宅ワルファリンは入院時の INR に全量の作用を持ち 5 日後には作用がなく、入院の翌日からは一般の基準範囲で判定する。入院中ずっと作用を保つことはない。 | `observation/engine.py` (`_effect_course`、`medication_effect_share`、`medications_in_effect`)、`physiology/engine.py::medication_flags_from_context` | `tests/unit/simulator/test_admission_renal_hold_stop_marker_4270.py` |
