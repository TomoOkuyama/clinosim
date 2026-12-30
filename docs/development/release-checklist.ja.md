# リリース前チェックリスト

リリースタグ (`vX.Y.Z`) を push する前に、以下のすべての項目を完了することが必須です。タグの push は取り消せません。PyPI は同じバージョンの再アップロードを受け付けないため ([PyPI への公開](publishing-to-pypi.ja.md) を参照)、タグ後に見つかった問題は新しいパッチリリースが必要になります。タグを打つコミットに対して各節を順に実施し、結果 (数値、実行リンク) をリリース PR またはリリースノートに記録します。

`__version__` の更新、CHANGELOG 見出しの置き換え、タグの push は、以下の全節が完了し、メンテナがリリースを承認した後にのみ行います。

## 1. ドキュメントがコードと一致している

- [ ] 前回タグ以降に merge した PR の `## Changelog` 節から、`CHANGELOG.md` の `## [Unreleased]` を 1 つの PR でまとめる (PR では `CHANGELOG.md` を編集しない。PR の一覧は `gh pr list --state merged --search "merged:>=<前回タグの日付>" --limit 500 --json number,title,body`)。
- [ ] `CHANGELOG.md` の `## [Unreleased]` に、前回タグ以降に merge したすべての PR が載っている。`git log vPREV..HEAD --oneline` と項目を突き合わせ、CIF の値が変わる変更はその旨を明記する。
- [ ] バージョン区分がバージョニング方針に従っている。CIF (または CIF とその narrative) が変わる変更は MINOR、FHIR のみの変更は PATCH。
- [ ] 前回タグ以降に変更したモジュールの `README.md` / `SPEC.md` が現在の挙動を記述している。記載された式・定数・既定値・ファイル名がコードと一致する。
- [ ] 前回タグ以降に変更した英語ページの `.ja.md` 版も更新されている (逆も同様、`git diff --stat vPREV..HEAD -- '*.md'`)。
- [ ] `README.md` と `docs/` に書かれた件数・既定値 (疾患数、リソース種別、CLI の既定値) がコードと一致する。
- [ ] 前回タグ以降に設定ファイルへ追加した利用者に見える文字列 (保留理由や文書ラベルなど) に日本語と英語の両方がある。キーや他言語に落ちていない。
- [ ] `python scripts/check_comments.py` が通る。全 YAML データファイルに平易なヘッダがあり、全 Python モジュールと公開関数に docstring があり、2 つの許可リスト (`tests/unit/repo/yaml_header_allowlist.txt`, `tests/unit/repo/python_docstring_allowlist.txt`) が空である。コマンドは適合・不適合の件数を出力する。前回タグ以降に変更したファイル (`git diff --name-only vPREV..HEAD -- '*.yaml' '*.py'`) のヘッダと docstring を、レビュアーが平易さと正確さの観点で読む ([ポリシー §4.1](../design-guides/documentation-and-code-quality-policy.ja.md))。
- [ ] ローカルで `mkdocs build --strict` が通る (`docs.yml` workflow も同じコマンドを実行する)。

## 2. 生成速度が劣化していない

- [ ] 前回タグとリリースコミットで同じコホート (同じ国・`--population`・`--seed`、US と JP を 1 回ずつ) を生成し、CIF 生成と FHIR 生成の実行時間とピークメモリを記録する。
- [ ] テンプレート narrative (`clinosim narrate`) の処理量も同様に記録する。
- [ ] いずれかの工程で 20 % を超える遅延があれば、リリース前に調査する。修正するか、リリースノートで理由を説明する。
- [ ] 測定した数値をリリース PR に記録し、次回リリースの基準値にする。

## 3. 品質ゲートがリリースコミットで green

- [ ] リリースコミットで `Nightly` を手動実行 (`workflow_dispatch`) し、全ジョブが green (再現性と slow の e2e テスト)。
- [ ] リリースコミットで `US Core narrow compliance gate` と `JP compliance gate (JP-CLINS lab + JP Core)` が green。
- [ ] `US FHIR validate` と `JP FHIR validate` が green (リリースコミットで走っていなければ手動実行する)。
- [ ] リリースコミットで生成した US と JP の新しいコホートを `clinosim eval` ([eval](../eval.ja.md)) で採点し、前回タグより下がった軸がない (下がった場合は理由を説明する)。
- [ ] 新しいコホートに対してコホート全体のデータ品質レビュー (構造、時系列、因果、経年、ロケール、用語、narrative、文書密度) と、層化抽出した患者単位のレビューを行う。確認された問題はすべて Issue 化し、リリースを止めるかどうかを判定する。
- [ ] 入院の Observation 密度は、合計 1 本でなくカテゴリ (`Observation.category`) 別に確認する (合計は在院日数に比例し、大半がバイタルと看護スコアになる)。class `IMP` の `Encounter` ごとに各カテゴリの Observation を数えて在院日数 (最小 1) で割り、コホートごとに入院全体の中央値を比べる: `vital-signs` 15〜50、`survey` (看護・臨床スコア) 5〜20、`laboratory` 1〜8。どの入院にも `vital-signs` と `survey` がある。参考値 (`-p 500 -s 42`、2025-07-01〜2026-06-30、2026-12-26 計数): US は入院 27 件で、在院 1 日あたりの中央値 33.1 / 13.4 / 2.4、1 入院あたり 94 / 45 / 9 (合計 148)。JP は入院 35 件で、1 日あたり 23.9 / 10.2 / 4.2、1 入院あたり 269 / 90 / 47 (合計 456)。
- [ ] 決定性: リリースコミットで同じオプションのコホートを 2 回生成し、生成時刻を記録するファイル (`cif/metadata.json`、narrative の manifest、`fhir_r4/_generator_metadata.json`、`fhir_r4/manifest.json`) 以外がバイト単位で一致する。
- [ ] 前回タグ以降に直した Issue を新しいコホートで再確認する (報告された違反件数が 0 になったか、理由を説明できる)。
- [ ] 両コホートで `python scripts/verify_medical_stats.py <cohort_dir> <US|JP>` を実行し、有病率・在院日数・死亡率・イベント発生率が目標範囲内にあり、動いた指標はすべて CHANGELOG の項目で説明できる。症例数の少ない帯 (敗血症・肺炎) はシードごとに動くため、複数シードで判定する。`python scripts/verify_medical_stats.py --multi <US|JP> <dir_seed_42> <dir_seed_7> <dir_seed_123>` は各帯の最小・中央値・最大と、中央値の OK / OK-HC / OUT を表示する。

## 4. 前回リリースからの変化を説明できる

- [ ] 第 2 節で前回タグとリリースコミットから生成したコホートの集計値 (リソース種別ごとの件数、在院日数、死亡率、文書数) を比較し、目立つ差はそれぞれ CHANGELOG の項目に対応づける。
- [ ] 生成したコホートは数値を記録した後に削除する。

## 5. パッケージがインストールでき、動く

- [ ] wheel をビルド (`python -m build`、`twine check dist/*`) し、空の仮想環境にインストールして US と JP で小さな `clinosim simulate` を実行する。データファイルの欠落や import エラーがない。wheel が PyPI の 1 ファイル 100 MB 上限に十分余裕を持つことも確認する (同梱する上流ファイルが大半を占める。LOINC のリリース zip は同梱せず、3 ファイルとライセンス文だけを同梱している)。
- [ ] 4 つのデータセットプリセット (us-100 / us-1000 / jp-100 / jp-1000) が、その国の `clinosim terminology fetch` のあとにローカルでビルドできる (JP プリセットは JP-CLINS パッケージ付き)。リリースにデータセットのファイルやコードカタログは添付しない。利用者が自分で生成するので、`release.yml` はそれらをビルドも添付もしてはならない。

## 6. Issue と PR が整理されている

- [ ] このリリースに入れる予定の未 merge の PR がない。
- [ ] open の `bug` と `data-quality` の Issue を判定済みで、リリースを止めるものがない (あれば修正済み)。
- [ ] 重大度のゲート ([Issue の重大度](issue-severity.ja.md)): open の Critical と High がない。Medium はすべてリリース前に直す。Low は領域ごとの取りまとめ Issue に記録し、リリースノートの既知の問題に載せる。
- [ ] merge した PR で直した Issue がすべて close されている (PR 本文に `Addresses #N` がないと Issue は close されない)。

## 7. 外部の利用者を迎える準備ができている

リリースは、データを使って AI を開発する人と、データを直す臨床の専門家が読みます。その人たちに見えるものを確認します。

- [ ] `SECURITY.md` (英語版・日本語版) のサポート対象にリリース系列が載り、案内している非公開の脆弱性報告がリポジトリで有効になっている。
- [ ] `CITATION.cff` が新しいバージョンとリリース日になっている。`.github/ISSUE_TEMPLATE/*.yml` のバージョンの記入例が新しいバージョンになっている。`.zenodo.json` の説明と `CITATION.cff` の概要が、いまの件数 (疾患・病態の数) を述べている。
- [ ] データセットカード (`datasets/*/README.md`) とデータ利用者向けのページが `clinosim dataset build` の結果と一致する: ファイル一覧、構成の数値、ナラティブの種類と言語、JP プリセットの JLAC10 コーディング、用語体系の注記。
- [ ] 検証範囲と既知の限界の記述が、現在の既知の問題にリンクしている。較正についての主張は出典を示し、このリリースでも正しい。
- [ ] リリースノートに、データ利用者向けに、データの何が変わったか (CIF の変化) と、前のリリースのデータと比較できるかを書く。
- [ ] `THIRD_PARTY_TERMINOLOGIES.md` と `NOTICE` に、このリリースで追加・更新した用語体系 (所有者、版、件数) がすべて載っている。
- [ ] `clinosim terminology update --check` を実行する (または週次の監視ワークフローが立てた `terminology-update` ラベルの未解決 Issue を読む。手作業確認のリマインダーを含む)。新しい版が出ているソースごとに、メンテナが移行するか据え置くかを決める。移行する場合は [上流ファイル仕様](../design-guides/upstream-files-spec.ja.md) §5 に従う: 同梱ファイルをバイト単位で置き換え、マニフェストの `sha256`・`edition`・`retrieval_date` を更新し、表示文の比較とガードテストを実行し、`NOTICE` と `THIRD_PARTY_TERMINOLOGIES.md` を更新する。監視 Issue は判断 (移行か据え置き) を書いて閉じる。
- [ ] 更新したソースごとにリリースでの区分を確認する: 表示文や通知だけなら PATCH、CIF の値が変わるなら MINOR とし、リリースノートに版が変わったソース (旧版と新版) を列挙する。未変更のまま同梱しているファイルではないソース (たとえば取得必須のもの) は提供元のページと手で照合し、版の整合テスト (`tests/unit/codes/test_terminology_refresh_4817.py`、`test_terminology_sources_4813.py`) が通る。
- [ ] 臨床の貢献者向けに書いたコマンド (`docs/clinical/`) が書かれたとおりに動く: 固定 seed での変更前後の比較手順と `clinosim regenerate-goldens`。
- [ ] 内部の作業資料がツリーにない: `tests/unit/docs/` の個人パスとセッションラベルのガードが通り、アーカイブ用フォルダ以外に AI のセッションメモや実行済みの計画が追加されていない。
- [ ] 外部の利用者がたどるリンクが生きている: Discussions、ロードマップのラベル、ドキュメントサイト、リポジトリのホームページ。

## 8. リリースを切る

メンテナの承認後にのみ、[PyPI への公開](publishing-to-pypi.ja.md) の「リリースを切る」に従う。`__version__` を更新し、`## [Unreleased]` の内容を新しいバージョン見出しの下に移し、commit し、タグを push して、`release.yml` が GitHub Release と PyPI へのアップロードを完了するまで見届ける。

リリースノートには、既知の問題 (open の Low Issue と取りまとめ Issue) と、プリセットが依存していること (利用者が取得すべき用語体系の版など) を載せる。
