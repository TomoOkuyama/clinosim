# clinosim 設計ガイドライン

clinosim の設計は [`docs/architecture/`](docs/architecture/README.ja.md) 配下に記載されています。このページは適切なファイルへの案内です。

- **[Design principles](docs/architecture/design-principles.ja.md)** — 現実性を最優先とする方針、モジュラーアーキテクチャ、LLM 統合、simulation mode、フォルダ構造、モジュール間インターフェイス規約、命名規約。
- **[Architecture notes](docs/architecture/architecture-notes.ja.md)** — モジュール単位の設計注記 (code system、FHIR bulk data、snapshot の意味論、hospital config の配置、バイタルサインのパターン、識別子、EHR enrichment、拡張性)、臨床文書モジュール (FHIR DocumentReference)、LLM service アーキテクチャ (差し替え可能な provider と YAML prompt)、および全アーキテクチャ決定 (AD-1 〜 AD-74) の一覧表。
- **[ADR history](docs/architecture/adr-history.ja.md)** — 根拠を含むアーキテクチャ決定記録 (`### AD-NN` セクション) と、新しい記録の書き方。

## 関連ドキュメント

- **[docs/architecture/README.md](docs/architecture/README.ja.md)** — アーキテクチャの案内 (モジュール階層、データフロー、依存グラフ)。
- **[docs/design-guides/](docs/design-guides/)** — コードとデータが従う拘束力のある仕様。
- **[MODULES.ja.md](MODULES.ja.md)** — モジュール単位の索引。

英語版: [`DESIGN.md`](DESIGN.md)。
