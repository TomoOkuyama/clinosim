---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| A complication block of a disease protocol has no `cascade`, `onset_days_after_parent` or `note` key (Issue #4155). A child complication fires only while the complication named by its own `parent_complication` is active, inside its `onset_day_range`; the follow-on names, the delay after a parent and the free-text note are clinical intent that no code models, kept under `planned.complications.<name>` beside the planned `detection`. A planned `cascade` may name a complication the protocol does not define (intent, not a live reference), so no cross-reference check applies to it. `ComplicationEntry` keeps `extra="forbid"`, so any of the keys written in a live block fails at load naming the file. | `clinosim/modules/clinical_course/complication_entry.py` (`ComplicationEntry`); `clinosim/modules/clinical_course/engine.py` (`evaluate_complications`) | `tests/unit/modules/clinical_course/test_complication_cascade_planned_4155.py` |

## ja

| 疾患プロトコルの合併症ブロックは `cascade`、`onset_days_after_parent`、`note` キーを持たない (Issue #4155)。子の合併症は、自身の `parent_complication` が示す合併症が発生している間だけ、自身の `onset_day_range` の範囲で発生する。後続する合併症の名前、親からの日数、自由記述のメモはどのコードもモデル化していない臨床上の意図であり、planned の `detection` と並べて `planned.complications.<name>` の下に残す。planned の `cascade` はプロトコルが定義していない合併症を指してもよい (意図であって有効な参照ではない) ため、相互参照の検査は適用しない。`ComplicationEntry` は `extra="forbid"` を保つため、通常のブロックに書かれたこれらのキーは読み込み時にファイル名を示して失敗する。 | `clinosim/modules/clinical_course/complication_entry.py` (`ComplicationEntry`); `clinosim/modules/clinical_course/engine.py` (`evaluate_complications`) | `tests/unit/modules/clinical_course/test_complication_cascade_planned_4155.py` |
