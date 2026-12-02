---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 3. Shared tables"
section_ja: "## 3. 共有の表"
kind: row
---

## en

| An age in completed years on a date is computed only by the shared helper, which returns `None` when either date is unknown; each caller states its own fallback (profile age, a stated default, a clamp to 0) at the call site and tests the result with `is None`, because an age of 0 is a real age. | `clinosim/age_bands.py` (`age_in_years`) | `tests/unit/test_age_in_years_4504.py` (`test_no_ad_hoc_completed_years_computation`) |

## ja

| ある日の満年齢(誕生日補正済みの年数)は共通の補助関数だけで求める。どちらかの日付が不明なら `None` を返し、代替値(プロファイルの年齢、決めた既定値、0 への切り上げ)は呼び出し側で明示する。年齢 0 は実在の値なので、結果は `is None` で判定する。 | `clinosim/age_bands.py`(`age_in_years`) | `tests/unit/test_age_in_years_4504.py`(`test_no_ad_hoc_completed_years_computation`) |
