---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 5. Gaps"
section_ja: "## 5. 未対応"
kind: row
---

## en

| Condition vocabularies: the conditions of severity modifiers, archetype modifiers and complication risk factors are written in several vocabularies, and a name that no vocabulary knows evaluates to false without an error. Stage 3 replaces them with one registry of named predicates whose unknown names fail at load; its specification is written with Issue #4490. | no guard yet |

## ja

| 条件の語彙: 重症度の修飾因子・アーキタイプの修飾因子・合併症の危険因子の条件は複数の語彙で書かれており、どの語彙も知らない名前はエラーにならず false と評価される。第 3 段階はこれらを、未知の名前を読み込み時に失敗させる名前付き述語の単一レジストリに置き換える。仕様は Issue #4490 で書く。 | ガードはまだ無い |
