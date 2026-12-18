# `docs/architecture/`

clinosim のアーキテクチャリファレンス。モジュール境界や cross-cutting
不変条件に影響する事項をここに置く; per-module deep dive は各
モジュールの `README.md` 参照。

## 内容

**基盤:**

- [`design-principles.md`](design-principles.ja.md) — realism-above-all、
  モジュラアーキテクチャ、LLM integration、シミュレーションモード、
  フォルダ構造、モジュール間 interface 規約、命名規則。歴史的基盤;
  ほぼ安定。
- [`architecture-notes.md`](architecture-notes.ja.md) — モジュール別
  アーキテクチャノート: code system、FHIR bulk data (AD-31)、snapshot
  semantics (AD-32)、hospital config レイアウト (AD-34)、vital sign
  パターン、NEWS2、resident identifier (AD-54)、EHR enrichment 分割
  (AD-55)、extensibility (AD-56)。FHIR DocumentReference 経由の臨床
  文書。LLM service アーキテクチャ。
- [`adr-history.md`](adr-history.ja.md) — clean `### AD-NN:` セクション:
  日本語 localization (AD-42、AD-43)、FHIR standards 準拠 + 労災
  (AD-44 〜 AD-48、AD-61 〜 AD-74)。

**アーキテクチャ決定記録 (ADR)。** 拡張ポイントを追加・変更する、CIF のスキーマや CIF が保持する内容を変える、拘束力のある仕様や過去の ADR から外れる、のいずれかに当たるプルリクエストは ADR を追加する。すべての記録はメンテナーが承認する。新しい記録は次の AD 番号で [`adr-history.ja.md`](adr-history.ja.md) と [`adr-history.md`](adr-history.md) に追記し、[`architecture-notes.ja.md`](architecture-notes.ja.md) (と英語版) の ADR 表に行を追加する。テンプレートと詳細は [`adr-history.ja.md` — 決定の記録](adr-history.ja.md#決定の記録) にある。

**概観ページ:**

- [`module-architecture.md`](module-architecture.ja.md) — 高レベル
  モジュール階層化、依存方向、simulator / output サブシステムの
  相互参照。
- [`data-flow.md`](data-flow.ja.md) — 集団、シミュレーション、FHIR
  export のエンドツーエンドデータフロー。
- [`module-dependency-graph.md`](module-dependency-graph.ja.md) — 主要
  モジュール間の概念的なデータフロー図 (実際の import グラフではない。
  モジュール同士は `clinosim/simulator/` が結線する)。
- [`post-c-refactor-split.md`](post-c-refactor-split.ja.md) — narrative、
  simulator、population のコードがどこにあるか。各 façade ファイルつき。

## 関連

- Design guides: [`../design-guides/`](../design-guides/README.ja.md)。
- ルートポインタ: [`../../DESIGN.md`](../../DESIGN.ja.md) は上記のページを指すランディングページ。
- Per-module アーキテクチャ: `clinosim/modules/<X>/README.md`。
