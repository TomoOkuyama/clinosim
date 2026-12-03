---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| A complication block of a disease protocol has no `detection` key (Issue #4486). The test that reveals a complication and what it shows is clinical intent that no code models, so it is kept under `planned.complications.<name>.detection`, keyed by the complication's `name` because `complications:` is a list; a detection test the block already draws as `monitoring_labs` is not repeated. `ComplicationEntry` keeps `extra="forbid"`, so a `detection` written in a live block fails at load naming the file. | `clinosim/modules/clinical_course/complication_entry.py` (`ComplicationEntry`) | `tests/unit/modules/clinical_course/test_complication_detection_planned_4486.py` |

## ja

| 疾患プロトコルの合併症ブロックは `detection` キーを持たない (Issue #4486)。合併症を明らかにする検査とその所見は、どのコードもモデル化していない臨床上の意図であるため、`planned.complications.<name>.detection` の下に残す。`complications:` はリストなので合併症の `name` をキーにする。ブロックがすでに `monitoring_labs` として採取する検査は重ねて書かない。`ComplicationEntry` は `extra="forbid"` を保つため、通常のブロックに書かれた `detection` は読み込み時にファイル名を示して失敗する。 | `clinosim/modules/clinical_course/complication_entry.py` (`ComplicationEntry`) | `tests/unit/modules/clinical_course/test_complication_detection_planned_4486.py` |
