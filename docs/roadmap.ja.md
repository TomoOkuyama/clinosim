# ロードマップ

**clinosim** の正式なロードマップは GitHub の issue トラッカーです。このページは、その読み方を説明します。GitHub のマイルストーンはなく、予定された作業は issue と、まとめ役の issue (META) で追跡されます。

## どこを見るか

- **未完了の作業**: [未完了の issue 全体](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen) と、子 issue をまとめた [META issue](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Ameta)。
- **重大度別** (定義は [`docs/development/issue-severity.ja.md`](development/issue-severity.ja.md)): [`severity:critical`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aseverity%3Acritical)、[`severity:high`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aseverity%3Ahigh)、[`severity:medium`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aseverity%3Amedium)、[`severity:low`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aseverity%3Alow)。
- **領域別**: [`domain:*`](https://github.com/TomoOkuyama/clinosim/labels?q=domain) ラベルは issue が属するモジュールを示します (たとえば `domain:disease`、`domain:locale-jp`、`domain:locale-us`)。[`data-quality`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Adata-quality)、[`clinical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aclinical-coherence)、[`statistical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Astatistical-coherence) は指摘の種類を示します。
- **助けが欲しい項目**: [`good first issue`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3A%22good+first+issue%22)、[`help wanted`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3A%22help+wanted%22)、[`needs-source`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aneeds-source) (臨床の数値、コード、用量で、読んだ出典がまだないもの)。これらのラベルは必要に応じて付けられるため、一覧が空のこともあります。
- **最近完了した項目**: [CHANGELOG](https://github.com/TomoOkuyama/clinosim/blob/master/CHANGELOG.md)。

## 見通し

- 次のリリースは v0.8.0 の次の版です。範囲は open の issue と、CHANGELOG の [`[Unreleased]`](https://github.com/TomoOkuyama/clinosim/blob/master/CHANGELOG.md) の節です。リリース時期はメンテナが決めるもので、ここでは約束しません。
- [#4753](https://github.com/TomoOkuyama/clinosim/issues/4753) (クローズ済み) で、Python にあった臨床の値の最初のまとまりを、出典付きの検証済み YAML に移しました。臨床の方がデータとして編集できます。いまもコードにあり、編集ではなく issue が必要なものは、[編集と確認](clinical/editing-and-checking.ja.md#コードにあるものと変更の依頼方法) の一覧にあります。
- 外部の貢献者による臨床内容の訂正は、いつでも歓迎します。[臨床の方へ](clinical/README.ja.md) を参照してください。

設計ノートとアーキテクチャ判断は [`docs/design-notes/`](https://github.com/TomoOkuyama/clinosim/tree/master/docs/design-notes)、安定化したものは [`docs/architecture/`](https://github.com/TomoOkuyama/clinosim/tree/master/docs/architecture) にあります。

## ロードマップへの貢献

- 新規項目は GitHub の issue として起票してください ([issue テンプレート](https://github.com/TomoOkuyama/clinosim/issues/new/choose) がラベルを設定し、重大度と `domain:*` ラベルはメンテナが付けます)。
- 実装する design note や PR は issue 番号を参照してください。静的ファイルでステータスを重複させることなく、ロードマップとコードがつながります。
- PR の流れは [CONTRIBUTING.md](https://github.com/TomoOkuyama/clinosim/blob/master/CONTRIBUTING.ja.md) を参照してください。
