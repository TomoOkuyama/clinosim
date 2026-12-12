# ドキュメント + コード品質ポリシー

**Status**: Active
**適用対象**: 本リポジトリへの変更を提出する全 contributor (人間および
自動化 agent) の全 pull request。
**強制**: reviewer が PR review でコンプライアンスを check、一部
ルール (§6 の dead-code baseline、§7 の signed-off commits) は CI で
強制。

本ドキュメントは、このプロジェクトでドキュメントがどう書かれ、ソース
コード品質がどう維持されるかの single source of truth。
[`AGENTS.md`](../../AGENTS.md) (自動 agent 向け)、
[`CONTRIBUTING.md`](../../CONTRIBUTING.ja.md) (人間 contributor 向け)、
トップレベル READMEs から参照される。

ポリシーは
[`docs/superpowers/specs/2026-08-09-doc-code-quality-campaign-design.md`](../superpowers/specs/2026-08-09-doc-code-quality-campaign-design.md)
で設計された campaign の一部として批准。

---

## 目次

1. [ドキュメント言語](#1-ドキュメント言語)
2. [文書間リンク (言語一貫性)](#2-文書間リンク-言語一貫性)
3. [self-contained OSS 品質](#3-self-contained-oss-品質)
4. [ソースコードコメント言語](#4-ソースコードコメント言語)
5. [定数と設定](#5-定数と設定)
6. [Dead-code 衛生](#6-dead-code-衛生)
7. [Contributing ワークフロー](#7-contributing-ワークフロー)
8. [ポリシー変更方法](#8-ポリシー変更方法)

---

## 1. ドキュメント言語

プロジェクトドキュメントの全パートは英語または日本語のいずれか、
ファイル言語はファイル名接尾辞で識別。

| ファイル位置 | 言語 | 必須 |
| --- | --- | --- |
| Root `README.md` | 英語 | Yes |
| Root `README.ja.md` | 日本語 | Yes |
| 各パッケージ/モジュールディレクトリ `README.md` | 英語 | Yes |
| 各パッケージ/モジュールディレクトリ `README.ja.md` | 日本語 | Yes |
| `docs/**/*.md` (canonical 英語文書) | 英語 | Yes |
| `docs/**/*.ja.md` (日本語 mirror 文書) | 日本語 | 英語文書が user-facing または contributor-facing (純粋な内部設計ノートではない) の場合 |

**ファイル名規約**: デフォルト (接尾辞なし) は常に英語。日本語版は
`<name>.ja.md` 接尾辞 — 例: `README.ja.md`、`installation.ja.md`。
他の言語混合接尾辞規約は導入しない。

**規則**: 新規 user-facing または contributor-facing ドキュメントを
英語で追加するときは、同ディレクトリに `.ja.md` 接尾辞で日本語版
を追加。英語版更新時は同 PR で日本語版も更新 (または follow-up
Issue を起票し PR description に link)。

---

## 2. 文書間リンク (言語一貫性)

- **英語** 文書内のリンクは **英語** 文書を指す。
- **日本語** 文書内のリンクは **日本語** 文書を指す。
- ターゲット文書が片方言語のみに存在するとき、リンクは他言語を指し
  ても良いが、リンクテキストに言語マーカーを含める (例: 日本語
  文書内で `[foo (英語)](foo.md)`)。翻訳追加の follow-up Issue を
  起票。
- 外部リンク (GitHub Issues、上流 spec、RFC) は任意言語で、マーカー
  不要。

---

## 3. self-contained OSS 品質

全 READMEs、ドキュメントファイル、Issue body はリポジトリ / 履歴の
事前 context なしの初 contributor に理解可能でなければならない。

**リポジトリコミット文書または Issue body で禁止**:

- Session または conversation 識別子 (`session-NN`、"last session"、
  "previous session" 等)。
- Insider 代名詞 ("you and I"、"as we discussed"、"私"、"あなた")。
- ローカル / gitignored ファイルへの参照 (例: `.resume-prompt.md`、
  個人ノート、scratchpad ファイル)。
- 定義への link なしの unexplained プロジェクト内部 jargon。
- 絶対日付なしの相対時間表現 ("yesterday"、"recently" → `YYYY-MM-DD`
  を使用)。

**各 README で必須**:

- Purpose 文 — このモジュールが何をするか、一文で。
- Scope boundaries — 何をしないか; 他モジュールが代わりに何をするか。
- Public API surface — 何を export するか; caller が何を import すべ
  きか。
- Dependencies — 他のどのモジュール / 外部システムを使うか。
- Constants and configuration — [§5](#5-定数と設定) 参照。
- Testing pointer — モジュールのテスト実行方法。
- Ownership / area lead — 単一 owner がなければ `maintainers@` で
  可。

新規モジュール README は
[`.github/TEMPLATE_MODULE_README.md`](../../.github/TEMPLATE_MODULE_README.md)
の boilerplate から開始。

---

## 4. ソースコードコメント言語

**デフォルト: 英語**。全コメント (line comment、docstring、TODO/FIXME
マーカー、block comment) は英語。以下の明示的許可カテゴリに該当する
場合のみ日本語コメント許可。コメント・docstring・YAML ヘッダの内容規則は
[§4.1](#41-yaml-データファイルと-python-のコメント規則) にあります。

**日本語コメント許可カテゴリ**:

1. **JP-Core / JP-CLINS プロファイル不変条件。** 日本の医療プロファ
   イル制約 (例: "JP eCS requires
   `MedicationRequest.status='completed'`") を文書化するコメントで、
   周囲の変数 / 要素名が日本語 spec 語彙 (`検体検査`、`処方せん`、
   `救急` 等) 由来なら、日本 locale contributor が spec テキストを
   相互参照できるよう日本語許可。
2. **JLAC10 / JJ1017 / MEDIS コードシステム固有事項。** 日本の
   コードシステムエントリ (5 軸 JLAC10、JJ1017 procedure code、
   MEDIS drug master、YJ code、HOT code) を引用または説明するコメント
   は元の日本語テキストを含めてよい。
3. **日本の権威ソースからの逐語引用** (厚生労働省通知、JAHIS
   technical report、jpfhir.jp implementation guide)。ソースを日本語
   で引用し、英語のみの読者が navigate できるよう英語 1 行 gloss を
   追加。

**他の全コメントは英語必須**、以下を含む:

- Simulator core (`clinosim/simulator/`)
- Audit / eval / benchmark ハーネス
- 非 JP モジュールのビジネスロジック
- Test ファイル
- CLI help 文字列 (翻訳には gettext スタイル locale ファイルを使用)

spec テキストを引用せず単に "Japanese output" や "JP handling" と
述べるコメントは日本語例外 **に該当しない** — 英語で書く。

### 4.1 YAML データファイルと Python のコメント規則

YAML データファイルと Python ソースに、1 つのコメント方針を適用します。clinosim も医療情報学も知らない読者が、ファイルや関数が何で、生成データの何を変え、医学用語や数値が何を意味するかを読み取れることが目的です。この節は §4 (コメント言語) を補うもので置き換えません。言語の規則は §4 を両方に適用し、YAML のみ下記の拡張があります。ここと上の規則が食い違う場合、この節が扱う点 (ヘッダ・docstring・キーコメントの内容) はこの節が、言語は §4 が優先します。

**YAML ヘッダ (`clinosim/` 以下の全 YAML と `datasets/*/spec.yaml`)。** 最初のキーの前 (`---` があればその後) のコメント行に、7 つのラベルを本文付きで書きます。

| ラベル | 内容 |
|---|---|
| `What it is:` | 1〜3 文の平易な説明 (専門用語なし)。 |
| `Affects:` | ファイルを変えると生成物のどこが変わるか。 |
| `Read by:` | 読み込むモジュール / ローダ (メンテナ向け)。 |
| `How to edit:` | 安全な編集のルール。編集はテキストのみ。 |
| `Units:` | 全数値の単位。数値がなければ `n/a`。 |
| `Source:` | `metadata.sources` の項目、名前を挙げた権威、または "modelling choice of this simulator"。 |
| `Terms:` | 使う用語・略語の平易な意味、または [`docs/reference/glossary.ja.md`](../reference/glossary.ja.md) への参照とそのファイル固有の用語 (小さなファイルは `n/a` 可)。 |

メンテナの履歴 (Issue 番号、決定 ID、出典メモ) は、7 ラベルの下の `History:` または `Notes:` に残す。内容は削除しないが、次の段落に従って自己完結した文に書き直す。

**コメントはすべて自己完結させる。** YAML と Python のすべてのコメントと docstring (`History:` と `Notes:` を含む) に適用し、§3 に従う。コメントは意味を自分の言葉で述べる。そのファイルだけを持つ読み手が、Issue・pull request・他の文書・git の履歴を開かずに理解できなければならない。Issue や PR の番号、決定 ID、リンクは、詳しい情報への参照として説明の後に添えてよいが、説明の代わりにはしない (「#123 参照」ではなく「出典の表が日数で報告しているため日単位に丸める (Issue #123)」と書く)。セッションや会話のラベル、内輪の参照 (「前に話した通り」「前回の修正」)、ローカルや gitignore されたパス、日付のない相対的な時間表現はコメントに書かない。それが指していた事実に置き換える。

**YAML キーコメント。** 医学・統計の用語や略語の初出、キー名から単位が自明でない数値パラメータ、列挙された文字列値 (各値の意味)、順序に意味のあるリストにコメントが必要です。繰り返し構造 (48 個の encounter ファイル、disease ファイル) は、エントリごとではなく、ヘッダの `Terms:` かディレクトリの `README.md` / `README.ja.md` の「ファイルの読み方」に 1 回だけ書きます。

**Python。** `clinosim/` 以下では、全モジュールに docstring を置き、第 1 段落でそのモジュールが何をし、生成物のどこに影響するかを平易に書きます。臨床・統計ロジックを持つ公開関数・クラスの docstring には、規則を平易に、引数と戻り値の単位、臨床数値の出典 (または "modelling choice") を書きます。医学用語・略語はモジュール内の初出で説明するか、[`docs/reference/glossary.ja.md`](../reference/glossary.ja.md) にリンクします。インラインコメントは what でなく why を書きます。コードに残る数値定数 (他は YAML へ、§5) には単位と出典を付けます。private ヘルパ (先頭 `_`)、property、2 文以下の関数には docstring を求めません。テストモジュールには目的を 1 行で書いた docstring を置き、臨床 docstring の規則は免除されます。

**コメントに書いてはならないもの。** モジュール docstring の第 1 段落と、YAML の `What it is:`・`Affects:`・`Units:` には内部ラベルを書きません。Issue 番号、決定 ID (`AD-nn`)、セッション名、PR 番号、YAML では RNG・golden・内部パスの用語も不可です。履歴は下 (`History:` / `Notes:` または後段の段落) か git に残します。

**言語。** §4 のとおり既定は英語。YAML では、日本固有の内容 (`locale/jp`、日本のコード体系・コード対応表) と、日本の権威資料の逐語引用 (英語の注釈付き) に限り日本語を追加できます。`What it is:` と `Affects:` は常に英語です。Python は §4 の 3 カテゴリのみです。

**長い説明の置き場所。** ファイル群のディレクトリ README、共通用語は [`docs/reference/glossary.ja.md`](../reference/glossary.ja.md)、規則は仕様書。コメントはそれらを指し、繰り返しません。

**確認方法。** `python scripts/check_comments.py` が YAML と Python の両方を 1 コマンドで確認します (`--ratchet` は開発時、`--measure` はパッケージ別の件数)。`python scripts/check_yaml_comment_only.py` は、ドキュメントだけの YAML 編集でデータが変わっていないことを確かめます。ガードは `tests/unit/repo/test_comment_standard.py` で、2 つの許可リスト (`yaml_header_allowlist.txt`, `python_docstring_allowlist.txt`) は縮小のみ可能です。適合したファイルや項目はリストから外し、新規ファイルは適合させます。リリース時は両リストが空です ([リリース前チェックリスト](../development/release-checklist.ja.md))。レビュー項目は[臨床内容の編集と確認](../clinical/editing-and-checking.ja.md)にあります。

関連: YAML の規則とガードは [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md) §2 に載せています。

---

## 5. 定数と設定

患者 state / 臨床ロジック / リソース出力 / user-visible 数値に影響
する全スカラ定数、閾値、cutoff、magic number は:

1. **命名** — 式中に bare リテラルとしてインライン化しない。
2. **docstring 注釈** で:
   - purpose — 何を意味するか、
   - unit — mg/dL、日、count、probability、…、
   - source / rationale — 臨床参考文献、spec section、経験的
     チューニング、design ADR または外部ソースへの link。
3. **配置** は §5.1 の規則に従う。

docstring なしの bare `MAGIC_NUMBER = 42` は review-blocker。

### 5.1 YAML か Python か

値が何をキーにしているか、誰が変えるかで決める。

**YAML** — データ。モジュールの `reference_data/`、`clinosim/locale/<country>/`、
`clinosim/config/` に置き、[コードマッピング仕様](code-mapping-and-localization-spec.ja.md)
§3 の書式 (`metadata.kind`、`clinosim.datafiles.load_data_yaml`) で書いて読み込み、
参照するすべての識別子に対して読み込み時に検証する:

- ドメインの識別子 (疾患 ID・コード・薬剤キー・年齢帯・性別・国) をキーにする表:
  ルール表、dispatch 表、疾患ごとのパラメータ;
- ドメインの専門家が公開統計に合わせて調整する疫学・較正値: 有病率、発症率、
  レート、分布;
- 国によって異なる値。
- ガイドライン・添付文書・統計が示す測定値のカットオフ、用量、年齢帯、基準。
  出典はファイルの `metadata` に書く。

**Python** — アルゴリズムの定数。読むコードの隣の private モジュールに置く:

- 1 つの式の係数・指数・下限・区切り値で、その意味が式そのものであるもの
  (式と切り離して変えても意味がない);
- RNG の salt と seed offset;
- YAML キーの fallback 既定値 (YAML の値が優先)。`_<topic>_defaults.py` か
  モデルの既定値のどちらか一方に置き、両方には置かず、`.get(key, default)` で
  繰り返さない;
- enum、dict キー、書式文字列。

Python に置くと、型検査され、名前で辿れ、使う場所で文書化され、コードと
食い違いうる読み込み段がない。モジュール名は `_<topic>_thresholds.py`
(区切り値・係数) または `_<topic>_defaults.py` (YAML の fallback) とする。
モジュールの API に属する定数はその `__init__.py`、型付き設定モデルは
`clinosim/types/config.py` に置く。

ドメインの識別子をキーにする Python の表はデータなので YAML に移す。
式の係数の表は、長くても Python に残す。

国・年齢・性別で**値を選ぶ**分岐 (`if is_jp(country): x = ...`、
`if age < 18: ...`) は、それらをキーにする表をコードで書いたものなので、同じ
規則に従う: 値は YAML に移し、コードは表を引く。プロファイルや仕様が要求する
構造の違いだけがコードの分岐に残る ([実装ルールのグランドデザイン](implementation-rules.ja.md#グランドデザイン-コードとデータの分離))。

---

## 6. Dead-code 衛生

- CI は merge-blocking の `Static checks (ruff, format, mypy, vulture, build)` ジョブで
  `ruff check` (F401 未使用 import・F841 未使用 local を含む) を error として
  実行。これが baseline。
- CI はまた `vulture` を 60% confidence で
  ([`.vulture-whitelist.py`](../../.vulture-whitelist.py) の
  プロジェクトレベル by-design whitelist に対して) 全 PR で実行
  (merge-blocking の `Static checks` ジョブのステップ)。既存 whitelist エン
  トリでカバーされない新規 finding はジョブ fail。
- Whitelist はカテゴリ分け。新規エントリ追加時は正しいカテゴリ
  (dataclass / Pydantic field; Protocol / ABC signature; test-only
  public API; test 参照 constants; あるモジュールが set し別モジュ
  ールが read する属性; 削除保留候補) 配下に配置。完全カテゴリ定義
  はファイル header 参照。
- 60% 閾値は偵察後に選択: 80% では tree が 1 finding しか出さない
  (ruff F401 が 80-99% 帯を支配する未使用 imports クラスを既に sweep
  しているため)、60% がこの codebase に有用な signal 帯。
- Dead code 削除時は完全削除を優先。"removed by X" のようなプレース
  ホルダコメントを残さない — commit 履歴が権威的記録。

---

## 7. Contributing ワークフロー

- `master` に直接 commit 禁止。全変更は branch + PR + CI + merge で
  ランド。
- 全 commit は sign off (`Signed-off-by:` trailer)。DCO CI ジョブが
  trailer 欠如の commit を merge から blocking。
- 全 commit は `ruff format` clean かつ `ruff check` clean。
- PR あたり 1 論理変更。無関係リファクタを bundle しない。
- User-facing 挙動変更は CHANGELOG エントリ必須。
- Test plan は各 PR description で必須。

完全な contribution ワークフロー (local セットアップ、DCO signoff
機構、CI ジョブ説明) は [`CONTRIBUTING.md`](../../CONTRIBUTING.ja.md)
参照。

---

## 8. ポリシー変更方法

本ポリシーは codebase の大部分と将来の全 PR を統治。変更は routine
ではない。変更を提案するには:

1. 変更、その動機、既存コード / ドキュメントへの期待される影響を
   記述する GitHub Issue を open。
2. PR を open する前に方向性について maintainer 合意を得る。
3. PR は本文書を更新、下流ポインタ (`AGENTS.md`、`CONTRIBUTING.md`、
   両トップレベル READMEs) を更新、以下の `## 変更履歴` エントリを
   日付 + 1 文サマリで追加。
4. 変更がポリシーを厳しくする場合、既存コード / ドキュメントが
   コンプライアンス外に落ちるものに対する follow-up Issue を起票
   し、mixed standard で放置せず codebase を追いつかせる。

### 変更履歴

- **2026-08-09** — Policy 作成。
  [`docs/superpowers/specs/2026-08-09-doc-code-quality-campaign-design.md`](../superpowers/specs/2026-08-09-doc-code-quality-campaign-design.md)
  campaign 設計 spec の §2 から抽出。
- **2026-11-04** — §5.1 を追加: どの定数を YAML に置き、どれを Python
  モジュールに置くか。
- **2026-11-10** — §5.1 にコードとデータの分離規則を追加 (国・年齢・性別で
  値を選ぶ分岐は YAML へ移す)。§6 に `ruff check` を実行する merge-blocking
  CI ジョブの名前を明記。
- **2026-11-25** — §6 に、ruff・format・mypy・vulture・ビルドを実行する
  merge-blocking の `Static checks` ジョブを明記。
- **2026-12-03** — §5.1 に YAML とコードの配置規則を明記: 出典のある測定値は
  YAML に置き、YAML キーのフォールバック既定値は 1 か所にだけ置く。
