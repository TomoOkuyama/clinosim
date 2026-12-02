---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 4. Constants"
section_ja: "## 4. 定数"
kind: row
---

## en

| Tier 3 of the placement rule (the row above has tiers 1 and 2): the fallback default of a YAML key lives in `_<topic>_defaults.py` or in the model default, never in both, and is never restated by `.get(key, default)` at the reading site, so one value cannot drift from another (for example `DEFAULT_BIOLOGICAL_CV` in `clinosim/modules/observation/_variability_defaults.py`, the last-resort value when a lab is not in the per-analyte table `reference_data/lab_constants.yaml`). | policy | [`documentation-and-code-quality-policy.md`](documentation-and-code-quality-policy.md) §5.1; no automated guard yet (§5) |

## ja

| 配置規則の第 3 層(上の行が第 1・第 2 層): YAML キーの fallback 既定値は `_<topic>_defaults.py` かモデルの既定値のどちらか一方に置き、両方には置かず、読む側で `.get(key, default)` として繰り返さない。値が互いに食い違えないようにするためである(例: `clinosim/modules/observation/_variability_defaults.py` の `DEFAULT_BIOLOGICAL_CV`。検査が分析物ごとの表 `reference_data/lab_constants.yaml` に無いときの最終的な値)。 | 方針 | [`documentation-and-code-quality-policy.ja.md`](documentation-and-code-quality-policy.ja.md) §5.1。自動のガードは未整備(§5) |
