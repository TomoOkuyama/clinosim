# コード display の権威ソース同期

**Status**: 稼働中。display の cross-check は YJ、ICD-10 (WHO、英語)、ICD-10 (MHLW、日本語) を対象とする。LOINC と ICD-10-CM の display は、無改変で同梱した提供元のファイルから読む (「Coverage by code system」参照)。ほかの code system は cross-check しない。

## なぜ

`clinosim/codes/data/*.yaml` は、シミュレータが出力するすべてのコードについて、
`(code, en, ja, …)` を持つキュレーション済みの対応表を同梱している。このしくみを
入れる前は、キュレーションした `display` と権威ある出典 (SNOMED CT International、
WHO ICD-10、MHLW の YJ / MEDIS の用語集、HL7 / IETF の言語タグ) とのずれは、
FHIR validator が特定のリソースを指摘して初めて分かり、1 件ずつ潰すしかなかった。
全件の検証実行で 6 つのコード体系にわたり数千件の display エラーが出たため、
いまは出典のスナップショットと display を体系的に突き合わせている。

## 原則

1. **出力する display の正は、キュレーション済みデータ。** `clinosim/codes/data/` の
   YAML が、同梱する display 文字列そのものの正である。出典の推奨語が長い場合などに、
   臨床上の略記を使う小さな上書きは、文書化した許可リスト (allowlist) を通せば認める。
2. **出典は機械で検証できる。** 同梱するすべての display は、出典の推奨語または
   登録された同義語と一致するか、臨床上の根拠付きで許可リストに載っていなければならない。
3. **断片だけを同梱する。** clinosim が出力するコードだけを同梱する。権威スナップショット
   も同じ範囲に絞る (体系あたり数百コード) ので、同梱サイズは小さいままである。
4. **黙ったずれは CI で落とす。** cross-check テストが最後の防御である。
5. **refresh はメンテナーの作業であり、実行時の処理ではない。** シミュレータは
   生成時に用語サーバーへ問い合わせない。

## 構造

```
clinosim/codes/
  data/*.yaml                           # curated source of truth
  authoritative/
    README.md                           # index + fetch provenance
    icd10_who_tx.json                   # ICD-10 WHO、英語 display
    icd10_mhlw_2013_ja.json             # ICD-10 MHLW、日本語 display
    yj_medis_hot_20261031.json          # YJ (MEDIS HOT マスター抽出)
    yj_medis_hot_used.json              # clinosim が使う YJ コード (is_verified_yj)
    <system>_<source>.json              # その他の snapshot (一覧は README.md)
  loader.py                             # lookup() は不変
tests/unit/codes/
  test_display_matches_authoritative.py # cross-check
  authoritative_override_allowlist.yaml # 臨床略記の上書き (許可リスト)
scripts/
  refresh_authoritative_yj_used.py      # 抽出スクリプト (clinosim が使う YJ コード)
```

## Snapshot 形式

各スナップショットは、`metadata` ブロックと `concept` リストを持つ JSON である。`concept` リストには、clinosim が現在出力するコードだけを、差分が安定するようソート順で入れる。

```json
{
  "metadata": {
    "source_package": "fhir.tx.support.r4 0.37.0",
    "source_url": "http://hl7.org/fhir/sid/icd-10",
    "source_file": "CodeSystem-icd-10.json",
    "source_content_mode": "complete",
    "extracted_at": "2026-07-19",
    "clinosim_codes_total": 492,
    "clinosim_codes_in_source": 361,
    "clinosim_codes_missing_from_source": ["S67.2"]
  },
  "concept": [{"code": "A04.7", "display": "Enterocolitis due to Clostridium difficile"}]
}
```

`metadata.clinosim_codes_missing_from_source` 配列は抽出時に権威ソースが載せていなかった clinosim コードを記録する。検証不能 (テストは SKIP) だが、この記録により将来の refresh で fetch を広げるかギャップを許容するかを判断できる。上の例は WHO ICD-10 の snapshot (`icd10_who_tx.json`) で、`clinosim_codes_in_source` も持つ。自身の code-system テストだけが読む snapshot (例: `yj_mhlw_snapshot.json`、`shinryo_koui_ssk_20261013_ja.json`) はこれらのキーを持たないことがあり、項目を `concept` でなく `codes` の下に並べることがある。

## Cross-check の判定

キュレーション済み YAML の `(system, code)` の組ごとに、次の順で判定する。

1. スナップショットにそのコードが無い、またはキュレーション側に比較する言語の display が無い → **SKIP** (`unverifiable` として数える。検証失敗ではない)。
2. キュレーション済みの display が、スナップショットの `display` または `designation[].value` の同義語のどれかと一致する → **PASS**。
3. `clinosim_display` がキュレーション済みの文字列と等しく、`lang` が比較する言語であり、文書化した `rationale` と `registered_at` を持つ許可リストの項目がある → **PASS (allowlisted)**。
4. それ以外 → **FAIL**。ずれたコードと権威側の display を列挙して示す。

テストは体系ごとの件数 (`verified` / `allowlisted` / `unverifiable`) を参考情報として出力する。メンテナーはスナップショットを更新するたびに、カバー範囲の広がりを確認できる。登録に `verify_mode: "presence"` を指定すると、各コードが出典に存在するかだけを検査する (キュレーションした display が意図した略記である体系向け)。現在これを使う体系は無い。

## 上書きの許可リスト

許可リストの各項目には次を必ず書く。

- `lang`: 上書きが適用される display の言語フィールド (`en` / `ja`)。
- `clinosim_display`: `clinosim/codes/data/<system>.yaml` が出力する文字列そのもの。
- `authoritative_display`: スナップショットにある文字列 (レビュー担当者向け)。
- `rationale`: 臨床上またはキュレーション上の理由 (自由記述)。ガイドライン、学会のスタイルガイド、具体的な臨床慣行を引用する。
- `registered_at`: 上書きをレビューした日付 (ISO YYYY-MM-DD)。

許可リストのファイルは、コード体系ごとに 1 つのキーを持つ。`yj` と `loinc` は空である (YJ の display はすべて MEDIS の販売名と一致し、LOINC の display はすべて LOINC の designation である)。`snomed-ct` には 2 項目 (`227037002`、`256349002`) があり、clinosim が意図する概念とは別の概念を指すアレルゲンのコードである。古い CIF を読み込めるように残してあり、置き換えを追跡している。許可リストは、下に示す登録済みの体系の cross-check が読む。

## Refresh の手順 (メンテナー)

1. 出典の新しい版を入手する。各出典のマニフェスト項目 (`clinosim/codes/sources.yaml`) が `refresh_script` または手作業の `refresh_procedure` を示す。`clinosim terminology refresh SOURCE_ID` はスクリプトを実行し、スクリプトが無ければ手順を表示する ([用語ソース仕様](terminology-sources-spec.ja.md) 第 4d 節)。
2. スクリプト (現在は YJ コード用の `scripts/refresh_authoritative_yj_used.py`) を実行するか、そのコード体系のスナップショットの手作業の手順に従う。
3. `git diff clinosim/codes/authoritative/` で、変わった項目を確認する。
4. コードごとに仕分ける。
   - **権威側の新しい display が、キュレーション済みの display と一致するようになった** → 対応不要。display が逆方向から収束した。以前ずれていたコードも cross-check の対象になる。
   - **キュレーション側を直す必要がある** → `clinosim/codes/data/<system>.yaml` の display を直し、テストを再実行する。
   - **意図的に変えている** (日本の臨床略記と出典の推奨語の差) → 臨床上の根拠を付けて許可リストに追加する。
5. スナップショットの差分と、キュレーション済みデータ・許可リストの変更を 1 つの PR にまとめる。各レジストリファイルの display の出どころは `clinosim/codes/display_provenance.yaml` に記録している ([用語ソース仕様](terminology-sources-spec.ja.md) 第 8a 節)。

## Coverage by code system

| System | Source | 状態 |
| --- | --- | --- |
| YJ | MEDIS HOT マスター抽出 (`yj_medis_hot_20261031.json`) | cross-check 済 |
| ICD-10 (WHO) | `fhir.tx.support.r4` ICD-10 CS (`icd10_who_tx.json`)、`en` display | cross-check 済 |
| ICD-10 (MHLW) | 厚労省 基本分類表 2013 (`icd10_mhlw_2013_ja.json`)、`ja` display | cross-check 済 |
| LOINC | LOINC 2.83 のリリースファイル (無改変で同梱、`clinosim/codes/upstream/`。スナップショットなし) | 提供元のファイルから読む |
| ICD-10-CM | CDC FY2027 code descriptions、無改変で同梱 (`clinosim/codes/upstream/`、snapshot なし) | 所有者のファイルから読む |
| BCP-47、MEDIS keyNo、RxNorm、JLAC10 | このフレームワークでは cross-check しない | 対象外 |

「cross-check 済」は `_SYSTEMS_UNDER_CROSS_CHECK`
(`tests/unit/codes/test_display_matches_authoritative.py`) に登録済みという意味。
`clinosim/codes/authoritative/` の他の snapshot (RxNorm、厚労省 YJ マスター、
医科診療行為マスター) は、この cross-check ではなくそれぞれの code system のテストが読む。

cross-check に system を加えるには、1 つの `authoritative/<system>_<source>.json`、
`_SYSTEMS_UNDER_CROSS_CHECK` へのエントリ、および (スキーマが異なる場合)
`_build_authoritative_display_map` への小さな拡張が必要。

## このしくみが **しない** こと

- **実行時の用語解決。** clinosim は生成時に用語サーバーへ問い合わせない。検証はテスト時に行う。
- **新しいコードの追加。** 必要な言語の `display` を持たないコードを足すことは、別のカバレッジの問題である (`tests/unit/codes/test_diagnosis_code_coverage.py` とその周辺のテスト)。cross-check は、存在する display だけを検証する。
- **翻訳の品質保証。** 英語だけの出典 (WHO の ICD-10 は日本語を持たない) に対する `ja` の訳は、clinosim がキュレーションするフィールドである。訳の品質は下流のレビュー担当者が評価し、cross-check は関与しない。

---

**Note**: JA 版と英語版に不整合を発見した場合は、[英語版](code-display-authoritative-sync.md) を canonical とし JA 側を修正すること。
