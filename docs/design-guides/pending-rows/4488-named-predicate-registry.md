---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 2. Reference data, configuration and age bands"
section_ja: "## 2. 参照データ・設定・年齢帯"
kind: row
---

## en

| `clinosim/modules/clinical_course/predicates.py` `PredicateRegistry` / `Predicate(name, kind, evaluate)` / `parse_comparison(text, *, allowed_vars, allowed_ops)` / `PLANNED`; `clinosim/modules/clinical_course/engine.py` `RISK_FACTOR_PREDICATES` / `planned_risk_factor_report()` | A condition vocabulary of the disease protocols as one ordered registry of named predicates (exact names and name families such as `age_over_<N>`; the first step that knows a name wins), one parser for the `<variable> <operator> <number>` form with the variable pattern and operators the vocabulary accepts, and `planned` entries for names that are accepted but always False (listed by the report). The complication risk factors are the first vocabulary on it; an unknown name fails at load naming the file and `complications[i].risk_factors[j].condition` (Issue #4488). |

## ja

| `clinosim/modules/clinical_course/predicates.py` `PredicateRegistry` / `Predicate(name, kind, evaluate)` / `parse_comparison(text, *, allowed_vars, allowed_ops)` / `PLANNED`; `clinosim/modules/clinical_course/engine.py` `RISK_FACTOR_PREDICATES` / `planned_risk_factor_report()` | disease プロトコルの条件語彙を、名前付き述語の順序付きレジストリ 1 つとして扱う (完全一致の名前と `age_over_<N>` のような名前の族。名前を知っている最初の段が勝つ)。`<変数> <演算子> <数値>` 形式のパーサは 1 つで、語彙が受け付ける変数パターンと演算子を渡す。受け付けるが常に False の名前は `planned` として登録し、レポートに列挙する。最初に載せた語彙は合併症の risk factor で、未知の名前はファイルと `complications[i].risk_factors[j].condition` を示してロード時に失敗する (Issue #4488)。 |
