---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/observation/findings.py` `has_finding(name, value, *, age_months=None)` / `finding_threshold(name, *, age_months=None)` / `exit_threshold(name)` / `clinical_finding(name)` / `child_low_bound(child, edge)` | Whether a vital-sign reading is a named clinical finding (fever, tachycardia, low SpO2, ...) of `observation/reference_data/clinical_findings.yaml`, the cut-off that applies at the age, and the value at which a course statement leaves it (Issue #4502); never compare a vital with a number of your own. |

## ja

| `clinosim/modules/observation/findings.py` `has_finding(name, value, *, age_months=None)` / `finding_threshold(name, *, age_months=None)` / `exit_threshold(name)` / `clinical_finding(name)` / `child_low_bound(child, edge)` | バイタルの測定値が `observation/reference_data/clinical_findings.yaml` の名前つきの臨床所見 (発熱、頻脈、SpO2 低下など) に当たるか、その年齢に適用する閾値、経過の記述が所見を解除する値 (Issue #4502)。バイタルを独自の数値と比較しない。 |
