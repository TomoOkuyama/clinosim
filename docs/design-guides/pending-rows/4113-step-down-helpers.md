---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/order/step_down.py` `step_down_entry` / `link_step_down` / `step_down_days_left` | The in-hospital oral step-down a protocol's parenteral `first_line` entry names (`step_down`, Issue #4113): the `discharge_oral` entry it names, the switch (the course runs until the oral drug's first scheduled dose on the day after its last day, the oral order starts then and replaces it) and the days of the oral course left at discharge. |

## ja

| `clinosim/modules/order/step_down.py` `step_down_entry` / `link_step_down` / `step_down_days_left` | プロトコルの注射の `first_line` の項目が指定する院内の経口への切り替え (`step_down`、Issue #4113): 指定された `discharge_oral` の項目、切り替え (投与期間は最終日の翌日の経口薬の最初の定時投与まで続き、経口のオーダーはそのときに開始してそれを置き換える)、退院時に残る経口の投与期間の日数。 |
