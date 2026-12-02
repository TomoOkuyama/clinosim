---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/order/step_down.py` `continue_parenteral_while_nil_by_mouth` | Before a day's MAR, the parenteral drug of an oral step-down is given while the patient is nil by mouth at the oral drug's dose time (Issue #4466): the switch moves to the next day, or the parenteral drug is given again until the next oral dose (`RESUMED_ORDER_ID_INFIX`). |

## ja

| `clinosim/modules/order/step_down.py` `continue_parenteral_while_nil_by_mouth` | その日の MAR の前に、経口薬の投与時刻に患者が絶飲食であれば経口への切り替えの注射薬を投与する (Issue #4466): 切り替えを翌日に移すか、次の経口投与まで注射薬を再び投与する (`RESUMED_ORDER_ID_INFIX`)。 |
