---
target: docs/design-guides/condition-vocabulary-spec.md
section: "## 3. Rules"
section_ja: "## 3. 規則"
kind: row
---

## en

| A meaning has one condition name, written in lower case (Issue #5359, [`naming-spec.md`](naming-spec.md) §4). No two internal code groups of `codes/data/valuesets.yaml` have the same members, and no two names of `CONTEXT_RESOLVED`, of `state_aliases` (`condition_thresholds.yaml`) or of `stay_risk_factors.yaml` read the same thing; `severity_aliases` is empty (a severe case is `severity_severe`). A name that was replaced is listed in `reference_data/retired_condition_names.yaml` with the name that replaced it; it is unknown, and the load error of each vocabulary ends with the name to write (also for an age written as `age_over_<N>`, for a name with upper-case letters, and for a comparison typed with full-width characters, a one-character operator such as `≥` or a reversed operator; a comparison is written with half-width characters only). A limit is never part of a name: `bun_above_80`, `icu_stay_over_7_days` and `ef_below_30` are the comparisons `bun > 80`, `icu_days > 7` and `ejection_fraction < 30`, and no shipped protocol writes a limit into a name. The complication risk factor for a drug given in the stay and the archetype modifier for a home drug keep different names (`anticoagulation`, `anticoagulant_use`). | `clinosim/modules/clinical_course/predicates.py` (`load_retired_condition_names`, `retired_name_hint`, `parse_comparison`); `clinosim/modules/clinical_course/engine.py` (`validate_complication_risk_factors`, `validate_archetype_modifiers`); `clinosim/modules/disease/protocol_blocks.py::SeverityModifier` | `tests/unit/modules/clinical_course/test_canonical_condition_names_5359.py` |

## ja

| 一つの意味に条件名は一つで、小文字で書く (Issue #5359、[`naming-spec.ja.md`](naming-spec.ja.md) §4)。`codes/data/valuesets.yaml` の内部コード群に、メンバーが同じものは二つ無い。`CONTEXT_RESOLVED`、`state_aliases` (`condition_thresholds.yaml`)、`stay_risk_factors.yaml` に、同じものを読む名前は二つ無い。`severity_aliases` は空である (重症は `severity_severe`)。置き換えられた名前は、置き換え先とともに `reference_data/retired_condition_names.yaml` に載る。その名前は未知であり、各語彙の読み込みエラーは書くべき名前で終わる (`age_over_<N>` と書いた年齢、大文字を含む名前、全角文字・`≥` のような 1 文字の演算子・逆順の演算子で打った比較式についても同じ。比較式は半角文字だけで書く)。入院中に投与された薬の合併症危険因子と、在宅薬のアーキタイプ修飾因子は、別の名前のままとする (`anticoagulation`、`anticoagulant_use`)。 | `clinosim/modules/clinical_course/predicates.py` (`load_retired_condition_names`、`retired_name_hint`)、`clinosim/modules/clinical_course/engine.py` (`validate_complication_risk_factors`、`validate_archetype_modifiers`)、`clinosim/modules/disease/protocol_blocks.py::SeverityModifier` | `tests/unit/modules/clinical_course/test_canonical_condition_names_5359.py` |
