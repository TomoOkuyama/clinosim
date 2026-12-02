---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| An inert key (authored, no reader) is resolved by one of three decisions, per item (modular-hooks design §6.4). (a) Implement it, when it has a well-defined clinical meaning buildable from existing state: the change is behavior-changing and marginal-preserving, that is, the base probability is rescaled by the expected value of the compound multiplier so the cohort-level rate per disease is unchanged unless a source gives a new marginal, with the rates shown before and after. (b) Delete it, when it has no reader and duplicates other data or has no defined semantics; the keys are listed in the pull request. (c) Move it under `planned:`, when the behavior is intended but unmodelled; an item whose implementation would be a new clinical rule, with no source that defines it, goes here. | policy; the loaders of the disease and encounter protocols | pending: enforced by review of each child of the stage that resolves keys; the loader report of Issue #4482 makes the remaining count visible |

## ja

| 不活性なキー(書かれているが読み手が無い)は、項目ごとに次の 3 つの判断のどれかで解決する(modular-hooks 設計 §6.4)。(a) 実装する: 既存の状態から組み立てられる明確な臨床的意味がある場合。振る舞いが変わる変更であり、周辺分布を保つ。すなわち基準確率を複合乗数の期待値で再スケールし、出典が新しい周辺率を与えない限り疾患ごとのコホート全体の率を変えず、変更前後の率を示す。(b) 削除する: 読み手が無く、他のデータと重複するか、意味が定義されていない場合。キーは PR に列挙する。(c) `planned:` に移す: 振る舞いは意図されているがモデル化されていない場合。実装すると新しい臨床ルールになり、それを定義する出典が無い項目はここに入れる。 | 方針。disease と encounter のプロトコルのローダー | 保留: キーを解決する段階の各子 Issue のレビューで強制する。Issue #4482 のローダーの報告が、残りの数を見えるようにする |
