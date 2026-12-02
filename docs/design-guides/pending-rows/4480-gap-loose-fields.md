---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 5. Gaps"
section_ja: "## 5. 未対応"
kind: row
---

## en

| Loose fields: a field of a YAML model typed `Any`, a bare `dict` / `list` or `object` accepts any shape, so a misspelled or restructured key is not caught at load. Stage 3 measures them with a loose-field ratchet (Issue #4481) and types the disease protocol block by block. | no guard yet; the ratchet is Issue #4481 |

## ja

| 緩いフィールド: YAML モデルの `Any`・素の `dict` / `list`・`object` 型のフィールドはどんな形でも受け入れるため、綴りの誤りや構造の変更を読み込み時に捕まえられない。第 3 段階は、緩いフィールドの ratchet(Issue #4481)で数え、disease プロトコルをブロックごとに型付けする。 | ガードはまだ無い。ratchet は Issue #4481 |
