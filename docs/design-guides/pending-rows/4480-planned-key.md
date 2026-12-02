---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| `planned:` is the one place for intended-but-unmodelled data. The typed protocol model accepts a `planned` mapping that mirrors the path the data will have once it is modelled (for example `planned: {order_protocols: {trigger_orders: ...}}`), the loader reports the dotted paths under it, and generation never reads it. This convention is introduced by Issue #4482; until that change lands the models still reject the key (`extra="forbid"`). | the disease and encounter protocol models and loaders (introduced by Issue #4482) | pending: Issue #4482 adds the AST test that `planned` is read only by the loader, the report helper and tests, and the report the stage checkpoint counts |

## ja

| `planned:` は、意図されているがまだモデル化されていないデータの唯一の置き場所である。型付きのプロトコルモデルは、データがモデル化されたときに持つはずのパスを写した `planned` マップを受け入れ(例: `planned: {order_protocols: {trigger_orders: ...}}`)、ローダーはその下のドット区切りパスを報告し、生成処理はこれを決して読まない。この約束事は Issue #4482 で導入する。その変更が入るまで、モデルはこのキーを拒否する(`extra="forbid"`)。 | disease と encounter のプロトコルのモデルとローダー(Issue #4482 で導入) | 保留: Issue #4482 が、`planned` をローダー・報告用の補助関数・テストだけが読むことを確かめる AST テストと、段階のチェックポイントが数える報告を加える |
