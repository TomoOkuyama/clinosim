# 権威コードシステム snapshot

各スナップショットとレジストリファイルの版は [`../sources.yaml`](../sources.yaml) に 1 か所だけ列挙している ([仕様](../../../docs/design-guides/terminology-sources-spec.ja.md))。以下の表は説明であり、版の正本ではない。

権威コードシステム display の機械可読 snapshot。
`clinosim/codes/data/*.yaml` を元の terminology ソースに対して検証
するために使用。これらは **検証リファレンス** であり、source of
truth ではない — clinosim が emit する内容の source of truth は
`clinosim/codes/data/*.yaml` に留まり、これは小さな意図的な臨床
override を許容する (下の allowlist に登録)。

同伴ドキュメント: [`docs/design-guides/code-display-authoritative-sync.ja.md`](../../../docs/design-guides/code-display-authoritative-sync.ja.md)。

どの表示文がどのスナップショットと一致し、どれが clinosim 自身の文言か、名指しの出典のものかは、レジストリファイルと言語ごとに [`../display_provenance.yaml`](../display_provenance.yaml) に記録している (仕様 §8a)。`tests/unit/codes/test_display_provenance_4818.py` がこれらのファイルと突き合わせるので、レジストリのコードを持たないスナップショットはそこで見つかる。

## ファイル

| File | Source | Fetched | Notes |
| --- | --- | --- | --- |
| `rxnorm_rxnav_snapshot.json` | RxNav (NLM) `/REST/rxcui/{code}/historystatus` | 2026-12-12 (RxNav データ 2026-12-07) | clinosim 同梱の全 RxCUI (`rxnorm.yaml` / `drugs.yaml` / US 薬剤マッピング) の status / name / term type。`tests/unit/codes/test_rxnorm_codes_name_their_drug.py` がオフラインで読む。 |

snapshot の件数は clinosim の emit 範囲に合わせて増えるため上表には
記載しません。件数は `len(json.load(open(path))["concept"])` で数えて
ください。

## 新しい YJ コードの照合

clinosim が emit する YJ コードは、clinosim が無改変で同梱している厚労省の薬価基準収載品目リスト
(`clinosim/codes/upstream/tp*.xlsx`、source `yj-mhlw-price-list`) の行でなければならない。リストにないコードは使わない
(収載品のない薬は JP-CLINS eCS の `nocoded` スライスか文字のみで出力し、コードを作らない)。コードを追加する手順:

1. 薬剤カタログが意図する製品 (成分、剤形、規格) をリストで探す。薬価基準収載医薬品コードの列が YJ コード、規格が規格、
   品名が製品名である。先発品を優先し、なければ銘柄を持たない統一名収載の行を採る。
2. コードを `clinosim/codes/data/yj.yaml` に (clinosim 自身の `en` とともに。日本語名はリストから読むので `yj.yaml` に
   `ja` は置かない)、薬が使う場合は `drugs.yaml` の `codes.yj` にも追加する。
3. レジストリかカタログのコードがリストにないと `tests/unit/codes/test_yj_used_subset_4026.py` が失敗する。

カタログの薬の錠剤・カプセルの他の規格 (`codes/data/yj_strengths.yaml`) は同じリストの規格の列から読む。
`python scripts/refresh_yj_strengths.py` が表を書き直し、`--check` が検証し、`--discover` が表にない同系統の製品を表示する。

## Content mode: `fragment`

各 snapshot はソース CodeSystem の `content` セマンティクスを継承。
`content == "fragment"` の場合、snapshot に無いコードでもソース
terminology 上では **valid でありうる** — tx-server の partial リス
ティングが単にそれを持たないだけ。cross-check テストは欠落コードを
*検証不能* (SKIP) として扱い、*invalid* (FAIL) とはしない。
`metadata.clinosim_codes_missing_from_fragment` フィールドが fragment
の外にある clinosim コードを正確に記録し、将来の snapshot refresh で
fetch を広げるかを判断できるようにする。

## Cross-check セマンティクス

権威 snapshot にエントリを持つ全 `(system, code)` ペアについて、
cross-check テストは clinosim-curated display が以下のいずれかに一致
することを assert:

- 権威 `display` (preferred term)、または
- 権威 `designation[].value` エントリのいずれか (synonym)、または
- ドキュメント化された臨床根拠を持つ override allowlist のエントリ。

Drift (curated display ≠ 権威 かつ allowlist に無し) は CI fail。
これは silent-no-op 防御の 5 層目。

## Refresh workflow

1. `../sources.yaml` の該当ソースの版 (edition) を変更。
2. `clinosim terminology refresh <source id>` を実行 (先に `--dry-run`)。RxNorm は
   `scripts/refresh_rxnorm_scd.py` が、YJ の規格表は
   `scripts/refresh_yj_strengths.py` が作り直す (「新しい YJ コードの照合」を参照)。
   スクリプトの無いソースは手作業の手順 (マニフェストの `refresh_procedure`) を表示する。
3. snapshot ファイルの diff を検査。
4. 変更エントリごと:
   - Now 一致 → curated データが既に正しく、clinosim 変更不要。
   - Now 一致、curated が古い → `clinosim/codes/data/*.yaml` を更新。
   - 意図的な divergence (臨床略記 override) → 臨床根拠付きで
     allowlist に追加。
5. PR: snapshot diff + allowlist / YAML 編集 + cross-check テスト
   refresh。

## ここに **属さない** もの

- 完全な CodeSystem 定義 (structure、filter、hierarchy) — これらは
  clinosim ではなく tx-server に存在。
- 権威ソースが持たない locale 翻訳 — これらは
  `clinosim/codes/data/*.yaml` の `ja` / 他言語キー下に存在し、
  clinosim-curated と見なされる (上流に対する検証不可)。
- clinosim が決して emit しないコード — fragment は shipped snapshot
  を小さく保つため clinosim の emit surface に意図的にスコープ限定。
