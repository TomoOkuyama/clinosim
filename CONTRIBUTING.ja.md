# clinosim へのコントリビュート

ご興味ありがとうございます。

**clinosim は独立した個人プロジェクト**です
([README](README.ja.md))。本ドキュメントは手続きを軽く保ちつつ、
プロジェクトが依拠する 2 つの hard property を保護します:

- **決定論** — `(seed, config, country, start, end, population)`
  タプルが同じなら、同じ clinosim バージョンはどのマシンでも同じデータを出す
  ([「同じデータ」とは何か](docs/reference/using-the-data.ja.md#決定性-同じデータとは何か))。
  `random.random()` や global 共有 RNG state を絶対に導入しない。
  乱数はスコープにある生成器 (`clinosim.determinism.default_rng` で作ったもの)
  から引き、名前付きシード関数は新たに足さない。決定論とは、同じオプションなら
  同じデータになることであり、他の出力が常に不変であることではない。
  [決定性・乱数仕様](docs/design-guides/determinism-and-rng-spec.ja.md)参照。
- **合成データのみ** — 実患者データ / PHI / PII を参照 / 埋め込み
  / 再現しない。全出力は完全合成。[README](README.ja.md#clinosim)
  の免責参照。

医師・看護師としてご自身の領域の臨床内容を更新したい場合は、[`docs/clinical/README.ja.md`](docs/clinical/README.ja.md) から始めてください。

コードに触れる予定なら以下も読んでください:

- [`docs/CONTRIBUTING-modules.md`](docs/CONTRIBUTING-modules.ja.md) —
  新モジュール / plug-in / FHIR builder 追加の実務 playbook
  (Base vs Module 判別、enricher stage、registry 利用、
  `clinosim audit run` による PR 検証)。
- [`docs/recipes/`](docs/recipes/README.ja.md) — よくある追加 1 件につき 1
  ページ (薬剤・検査・相互作用ルール・合併症・文書種別・国・疾患)。触る
  ファイル、漏らすと失敗するテスト、実行する確認を示します。
- [`DESIGN.md`](DESIGN.ja.md) — `docs/architecture/` 配下の
  architecture 文書への landing pointer。architecture decision
  record (AD-1 〜 AD-74) は
  [`docs/architecture/adr-history.md`](docs/architecture/adr-history.ja.md)
  と、[`docs/architecture/design-principles.md`](docs/architecture/design-principles.ja.md) /
  [`docs/architecture/architecture-notes.md`](docs/architecture/architecture-notes.ja.md) の要約表にある。
  日本語版: [`DESIGN.ja.md`](DESIGN.ja.md)。
- [`AGENTS.md`](AGENTS.md) — repo 全体の規約と invariant
  ([AGENTS.md convention](https://agents.md) 準拠の
  canonical AI-agent instruction; `CLAUDE.md` は本 file への
  thin pointer)。
- [`.github/TEMPLATE_MODULE_README.md`](.github/TEMPLATE_MODULE_README.md)
  — 新モジュールディレクトリの boilerplate。
- [`docs/design-guides/documentation-and-code-quality-policy.md`](docs/design-guides/documentation-and-code-quality-policy.ja.md)
  — ドキュメント言語 pairing (英語 + 日本語)、source code コメント
  言語ルール、self-contained OSS quality 標準、定数 documentation
  ルール、dead-code 衛生。全 PR は本ポリシーに対して review されます。

---

## セットアップ

```bash
git clone https://github.com/TomoOkuyama/clinosim.git
cd clinosim
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Sanity check:

```bash
clinosim --help
pytest tests/unit -q -n 4   # CI が走らせるディレクトリ。green 必須
```

unit スイートは約 25,000 件のテストで、テスト時間の合計は約 38 分 (`.test_durations`、
CI ランナーで毎晩計測、直列)。そのため `-n <ワーカー数>` (pytest-xdist、`dev`
extras に含まれる) を付けて実行する。CI では 2 shard、`-n 4` で 1 shard あたり約
15〜20 分。shard の切り方とローカルでの再現方法は
[`docs/development/testing.md`](docs/development/testing.ja.md#ci-のシャード分割) にある。

---

## ワークフロー

1. **非自明な変更はまず issue を開く** — scope とアプローチに合意
   してから時間を投じるため。バグ報告・機能要望・臨床データの修正
   (自分で読んだ出典が必須)・リファクタリングは専用の issue フォームあり。
2. **`master` から fork + branch**。descriptive な branch 名
   (`fix/…` / `feat/…` / `docs/…`) を使う。
3. **小さく focus した commit**。1 PR = 1 論点は mega-diff より
   遥かにレビューしやすい。
4. **commit に sign off (DCO — 必須)**。下記
   [DCO](#dco--signed-off-by-必須) 参照。
5. **PR を開く前に local で test 実行**:

   ```bash
   pytest tests/unit -q -n 4   # 必須 (CI のディレクトリ)
   pytest tests/integration -q -n 4           # simulator / output / FHIR
                                              # コード経路に触るとき推奨
                                              # (直列のテスト時間合計は約 2.8 時間。
                                              # CI は 4 shard で 1 shard あたり 10〜17 分)
   pytest tests/invariants -q                 # record invariants (CI の gate)
   ```

   lint / format / 型チェック (CI と同じ command。merge をブロックする):

   ```bash
   make lint                                  # ruff check + ruff format --check on clinosim/, tests/, scripts/
   make typecheck                             # mypy clinosim/
   vulture clinosim/ .vulture-whitelist.py --min-confidence 60   # 未使用コード
   ```

   CI は `ruff==0.17.6` と `vulture==2.16` を固定している。ローカルでも同じ版を使えば、
   ローカルで通ることが CI で通ることになる。vulture 用の `make` target は無い。

6. **changelog の項目は `CHANGELOG.md` ではなく PR 本文に書く** — PR テンプレートの `## Changelog` 節に、ユーザー向けの bullet を書く (CIF が変わる変更は「CIF drift, a MINOR-class change」と明記)。PR で `CHANGELOG.md` は編集しない: どの PR も `[Unreleased]` の同じ行に追記するため、開いている他の PR と必ず衝突する。メンテナがリリース準備のときに、merge 済み PR の `## Changelog` 節から `[Unreleased]` をまとめる ([リリースチェックリスト](docs/development/release-checklist.ja.md) 第 1 節)。docs-only / CI-only の PR は「none」と書く。
7. **PR を開く** — PR テンプレートが checklist を案内する: issue 行、リファクタリング (byte-identical の証拠、golden 無変更) か挙動変更 (`CIF changes:` 段落、変更前後の数値、profile ごとの golden 差分) か、臨床数値・コード・用量すべての出典、実行した check。[`.github/CODEOWNERS`](.github/CODEOWNERS) が path を domain に対応付ける。maintainer が対応する domain ラベル、`refactoring` / `behavior-change`、出典が無いときは `needs-source` を付ける。maintainer が 1 人の間は必須 approval 数は 0、code-owner review は off のまま。2 人目の maintainer か、その path の domain owner が決まった時点で、その path の code-owner review を on にする。
8. **merge 前に CI が green**。master の ruleset が必須とするチェックは 2 つ:
   - `CI result` — [`ci.yml`](.github/workflows/ci.yml) の gate job
     (unit / integration の各 shard、`Static checks (ruff, format, mypy, vulture, build)`、
     `Fast tests (narrative regression, e2e)`、
     `Record invariants (corpus + US/JP p=200 seed=42)`) がすべて成功したときだけ通る
   - `Signed-off-by check`

   merge-block しないが実行されるもの:
   - `mkdocs build` (docs サイトが読むファイルを変更した PR のみ)
   - `JP compliance gate (JP-CLINS lab + JP Core)` /
     `US Core narrow compliance gate` (FHIR 出力に影響する path を変更した
     PR のみ実行)
   - `Unit test coverage combine (informational)` (master への push のみ)
   - `Refactoring diff (corpus, US and JP cohorts)`
     ([`refactor-diff.yml`](.github/workflows/refactor-diff.yml)。`refactoring`
     ラベルの PR のみ。出力が変わらないことの証明)

   nightly workflow
   ([`.github/workflows/nightly.yml`](.github/workflows/nightly.yml)) は、
   再現性チェック、Python 3.11 の unit-test 互換性、遅い e2e テスト、
   臨床整合性 audit、record invariants を実行し、`.test_durations` を更新する。
   Full workflow は [`.github/workflows/`](.github/workflows/) 参照。

---

## DCO — Signed-off-by (必須)

CLA の代わりに
[Developer Certificate of Origin](https://developercertificate.org/)
(DCO) を採用。全 PR 上の全 commit は author に一致する
`Signed-off-by:` trailer を持つ必要があります。これはあなたが本
プロジェクトのライセンスで変更を提供する権利を持つ声明です。

**commit の sign 方法**:

```bash
git commit -s -m "your message"
# または、branch 内の全 commit を自動 sign:
git config format.signOff true
```

Trailer 形式:

```
Signed-off-by: Jane Doe <jane@example.com>
```

**branch の retro-sign** (maintainer が merge する前に):

```bash
git rebase --signoff origin/master
# 単一 commit なら:
git commit --amend --signoff --no-edit
git push --force-with-lease
```

`DCO` GitHub Actions job は trailer 欠落 commit があれば merge を
block します。

**GitHub の Web エディタの場合** (Git は不要): このリポジトリは Web でのコミットに sign-off を必須にしているため、GitHub がアカウントの名前とコミット用のメールアドレスでこの行を自動で付けます。アドレスを見せたくない場合は、GitHub のメール設定で「Keep my email addresses private」を選ぶと no-reply アドレスが使われます。以前のコミットに行がない場合は、PR にその旨を書いてください。メンテナが手伝います。

**臨床の方など開発者でない方へ:** 1 つの値の訂正は、[臨床データ訂正フォーム](https://github.com/TomoOkuyama/clinosim/issues/new?template=clinical_data_correction.yml) で issue にすればメンテナが適用します。Web エディタでデータファイルを編集する方法もあります。ローカルでの確認は省略して CI に任せて構いません。変更が出力を動かす意図のものであれば、メンテナが回帰テストの golden を再生成し、失敗したチェックの対応も手伝います。詳しくは [`docs/clinical/README.ja.md`](docs/clinical/README.ja.md#git-を使わない場合の手軽な方法) と [変更がチェックに失敗したとき](docs/clinical/when-a-check-fails.ja.md) を参照してください。

---

## 良い PR とは

- **具体的なバグ報告 or 機能要望と紐づく** (issue link)。動機となる
  問題が無い「Refactor X for readability」は通常良い PR ではない。
- **Issue は行ごとに書く**: PR が完全に直す Issue は `Addresses #N`、一部だけ直す Issue は `Part of #N`。PR は必須チェック通過後に GitHub の auto-merge で merge され、`Close addressed Issues` ワークフローが `Addresses #N` の Issue を閉じる (`Part of #N` は開いたまま)。否定文でも発火するため GitHub の closing keyword (`Closes`、`Fixes`) は使わない。
- **無関係な変更を混ぜない**。1 バグを直しつつ 400 file を reformat
  しない — pre-existing な lint / format 負債は別 issue で消化
  ([`good first issue`](https://github.com/TomoOkuyama/clinosim/labels/good%20first%20issue))。
- **バグを捕らえたはずの test** (fix の場合) または新挙動を exercise
  する test (feature の場合)。simulation 経路に触る変更は determinism
  check が必須 — 最も簡単なのは同一 seed で 2 回実行して byte-diff。
- **PR 本文の changelog 項目** (`## Changelog`) — diff で何が変わったかではなく、ライブラリ
  ユーザーにとって何が変わったかを記す。`CHANGELOG.md` 自体はリリース時にまとめる。
- **doc 更新** — 新モジュール / YAML field / CLI subcommand / 公開
  API 表面を追加する変更で必須。

---

## コーディング規則

すべての変更はこの規則に従います。各規則の詳細は、リンク先の拘束力のある仕様書に定義されています。

1. **コードとデータの分離。** 国・年齢・性別で異なる値や、調整可能な臨床・統計の値は、出典を明記して YAML に置きます。コードはそれを参照するだけで、国・年齢・性別の分岐で値を選びません。国ごとに異なるアルゴリズムは名前付きの実装とし、YAML で選択します。詳細は [実装規則: グランドデザイン](docs/design-guides/implementation-rules.ja.md#グランドデザイン-コードとデータの分離) と [設定・参照データ仕様](docs/design-guides/configuration-and-reference-data-spec.ja.md)。
2. **多言語出力。** 利用者に見える文字列はすべて、カタログまたは多言語の表から出力箇所で解決します。英語は必須で、ある言語が欠けたときのフォールバックです。キー・生のコード・スラッグを出力してはいけません。JP の出力は日本の電子カルテとして自然な日本語にし(ラテン文字は日本の記録でもそう書くものだけ)、英語のみのコード体系は `coding.display` を英語のまま、日本語のラベルを `.text` に入れます。詳細は [コードマッピング仕様 §5](docs/design-guides/code-mapping-and-localization-spec.ja.md#5-多言語対応) と [§6](docs/design-guides/code-mapping-and-localization-spec.ja.md#6-フォールバック規則)。
3. **コード。** 権威ある出典で確認したコードだけを使います。コード表に登録し、`clinosim.codes` / `clinosim.locale.loader` で解決します。コード中にリテラルで書きません。詳細は [コードマッピング仕様 §8](docs/design-guides/code-mapping-and-localization-spec.ja.md#8-コードの追加変更手順) と [§9](docs/design-guides/code-mapping-and-localization-spec.ja.md#9-禁止パターン)。
4. **国の扱い。** 国や出力言語は `is_jp` / `lang_for` でのみ判定します。国による分岐は、国のプロファイルが必須とする構造を出力するかどうかだけを決め、値を選んではいけません。詳細は [コードマッピング仕様 §5](docs/design-guides/code-mapping-and-localization-spec.ja.md#5-多言語対応) と [モジュールガイド](docs/CONTRIBUTING-modules.ja.md)。
5. **決定性。** 共有の乱数ストリームから新たに乱数を引きません。新しい乱数は、対象のエンティティから導いたシードか、ハッシュによる抽選から得ます。詳細は [決定性・乱数仕様](docs/design-guides/determinism-and-rng-spec.ja.md#2-乱数を引く)。

---

## Documentation + code コメント言語ポリシー

全 PR は
[`docs/design-guides/documentation-and-code-quality-policy.md`](docs/design-guides/documentation-and-code-quality-policy.ja.md)
に対して review されます。要点:

- ドキュメント file は言語ペアで提供: 英語 `README.md` + 日本語
  `README.ja.md` (`docs/` 配下も同じ)。
- 英語ドキュメント内リンクは英語ドキュメントを指し、日本語
  ドキュメント内リンクは日本語ドキュメントを指す。
- README + issue body は self-contained。session 識別子 / 内輪の
  代名詞 / gitignore file への参照は禁止。
- source code コメントは英語 default。日本語は JP-Core / JP-CLINS
  profile invariant、JLAC10 / JJ1017 / MEDIS code system 固有事項、
  日本語 authoritative source の verbatim 引用のみ許可。
- 全 scalar 定数 / threshold / magic number は名前付与 + docstring
  (purpose / unit / source) 付与し、ポリシーに従った適切な場所に
  配置。
- YAML ファイルには 7 行の平易なヘッダを、Python モジュールには平易な第 1 段落の docstring を置きます。規則はポリシー §4.1 にあり、`python scripts/check_comments.py --ratchet` で確認できます。
- CI が dead-code baseline (`ruff` F401 / F841) と DCO signoff を
  強制。
- 仕様書の表・共有ヘルパーカタログ・README の追記専用の節への新しい行は、共有の表を編集せず、[`docs/design-guides/pending-rows/`](docs/design-guides/pending-rows/README.ja.md) に断片ファイルとして追加する。断片は定期的な統合で表へ移す。

ドキュメント追加 / 変更を含む PR は開く前に完全なポリシーを一読
してください。

---

## バグ報告 + 機能要望

[issue templates](https://github.com/TomoOkuyama/clinosim/issues/new/choose)
を使用。不具合とデータ品質の Issue には、[`docs/development/issue-severity.ja.md`](docs/development/issue-severity.ja.md)
の定義に従って重大度 (Critical、High、Medium、Low) を書く。セキュリティ問題は [`SECURITY.ja.md`](SECURITY.ja.md) 参照
— 公開 issue は **開かないでください**。

---

## Code of Conduct

参加は [Code of Conduct](CODE_OF_CONDUCT.ja.md) の対象。

---

## Licensing

全 contribution は [MIT License](LICENSE) の条件で licensed される。
DCO で commit を sign することにより、当該コードを本ライセンス下で
提出する権利を保持する旨を宣言します。

英語版: [`CONTRIBUTING.md (English)`](CONTRIBUTING.md)。
