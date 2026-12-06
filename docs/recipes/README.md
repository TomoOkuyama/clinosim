# Contributor recipes

Japanese: [`README.ja.md`](README.ja.md).

One page per kind of change: what you add, the files you touch, the test that fails when one is skipped (each table was derived by adding a real example on a throw-away copy and running the suites; the example is named in the recipe), the order, the check, and the sources the entry must cite.

The recipes for a new module, a new hook and a new extension point (A, B and C) are in [`docs/CONTRIBUTING-modules.md`](../CONTRIBUTING-modules.md); they are not repeated here.

| Recipe | What you add |
|---|---|
| [Add a drug](drug.md) | A catalog entry with its RxNorm and YJ rows and snapshots |
| [Add a lab](lab.md) | An analyte with its LOINC and JLAC10 codes, constants, reference ranges and display name |
| [Add an interaction rule](interaction-rule.md) | A rule in the drug_safety file of its kind, with its source and its test |
