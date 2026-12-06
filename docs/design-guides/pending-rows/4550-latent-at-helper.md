---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/longitudinal/engine.py` `latent_at(person, when, name)` | The continuous longitudinal latent (`"bmi"`, `"sbp"`, `"ldl"`) of the year of `when` (Issue #4550): what an encounter of that year reads (activator BMI and baseline SBP, the LDL of `physiology.ldl_latent_at`). A year before the first snapshot reads the first snapshot; `None` without one. |

## ja

| `clinosim/modules/longitudinal/engine.py` `latent_at(person, when, name)` | `when` の年の経年 latent (`"bmi"`、`"sbp"`、`"ldl"`) を返す (Issue #4550)。その年の受診が読む値 (activator の BMI と基準 SBP、`physiology.ldl_latent_at` の LDL)。最初のスナップショットより前の年は最初のスナップショットを読み、無ければ `None`。 |
