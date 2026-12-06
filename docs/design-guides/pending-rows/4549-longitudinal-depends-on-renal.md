---
target: clinosim/modules/longitudinal/README.md
section: "## Dependencies"
section_ja: "## 依存"
kind: item
---

## en

- `clinosim.modules.renal` — `aki_course`, `aki_response_rules` (`aki_response.py`, lazy, in-function import): the CKD stage refresh leaves out eGFR results drawn while the record's AKI course is active (Issue #4549).

## ja

- `clinosim.modules.renal` — `aki_course`, `aki_response_rules` (`aki_response.py`、関数内の遅延 import): CKD stage の再記述は、その record の AKI 経過が活動中に採取した eGFR 結果を除く (Issue #4549)。
