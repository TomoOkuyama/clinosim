---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/disease/discharge_holds.py` `resume_rule(hold)`; `clinosim/modules/renal/aki_response.py` `aki_hold_resume_when(drug)` / `stay_baseline_creatinine(results)` / `renal_recovered(creatinine, baseline)` | The restart rule of a held medication (its protocol entry's `resume`, or for an AKI-course hold the `resume` block of `aki_response.yaml`), the stay's lowest creatinine (the AKI definition's baseline), and whether a later creatinine no longer meets the AKI definition against it (below `ratio` times the baseline) (Issue #4350). |

## ja

| `clinosim/modules/disease/discharge_holds.py` `resume_rule(hold)`、`clinosim/modules/renal/aki_response.py` `aki_hold_resume_when(drug)` / `stay_baseline_creatinine(results)` / `renal_recovered(creatinine, baseline)` | 保留中の薬の再開規則(プロトコル項目の `resume`、AKI 経過の保留では `aki_response.yaml` の `resume` ブロック)、入院中のクレアチニンの最低値(AKI 定義の基準値)、後のクレアチニンがそれに対して AKI 定義を満たさなくなったか(基準値の `ratio` 倍未満) (Issue #4350)。 |
