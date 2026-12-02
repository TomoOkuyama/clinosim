---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| An authored key is read by code, or it sits under `planned:`. A key in a reference YAML that no code reads is an error, not documentation: it looks like behavior and is none (modular-hooks design §6.4). The loaders of the disease and encounter protocols report every key still unread, and the stage that introduces this rule resolves each one by the decision in the row below. | the typed models of §2 and their loaders (the `planned:` report is introduced by Issue #4482) | pending: no guard enforces it yet; the guard for unread keys is written by the child of the same stage that resolves the keys (META #4479) |

## ja

| 書かれたキーは、コードが読むか、`planned:` の下に置くかのどちらかである。参照 YAML にあってどのコードも読まないキーは、説明書きではなく誤りとして扱う。振る舞いのように見えて、実際には何も起こさないからである(modular-hooks 設計 §6.4)。disease と encounter のプロトコルのローダーは、まだ読まれていないキーをすべて報告し、この規則を導入する段階は、報告された各キーを次の行の判断で解決する。 | §2 の型付きモデルとそのローダー(`planned:` の報告は Issue #4482 で導入) | 保留: 強制するガードはまだ無い。未読キーのガードは、キーを解決する同じ段階の子 Issue が書く(META #4479) |
