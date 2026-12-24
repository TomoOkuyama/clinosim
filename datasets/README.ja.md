# clinosim datasets

プリセット合成 EHR データセット。各サブディレクトリは 1 つの **名前
付きプリセット** — 固定 clinosim バージョンでの出力を一意に決定する
小さな YAML spec (`spec.yaml`) + データセットカード (`README.md`)。

プリセットを使う前に、共通の[データシート](../docs/reference/datasheet.ja.md) (動機、構成、想定する用途と対象外の用途、既知の限界、保守)、[データを使うときの手引き](../docs/reference/using-the-data.ja.md) (正解データと観測データ、ラベル漏れ、分割、決定性、時刻、識別子、読み込みレシピ)、[検証と限界](../docs/reference/validation-and-limitations.ja.md)を読んでください。

## 利用可能プリセット

| Preset | Country | 人口 | 期間 | narrative | FHIR ファイル展開後 (コミット `8bd762ed9`) |
| --- | --- | ---: | ---: | --- | ---: |
| [`us-100`](us-100/README.ja.md)   | US | 100  | 3 ヶ月 | テンプレート、英語   | 7.7 MB |
| [`us-1000`](us-1000/README.ja.md) | US | 1000 | 6 ヶ月 | テンプレート、英語   | 201 MB  |
| [`jp-100`](jp-100/README.ja.md)   | JP | 100  | 3 ヶ月 | テンプレート、日本語 | 9.1 MB |
| [`jp-1000`](jp-1000/README.ja.md) | JP | 1000 | 6 ヶ月 | テンプレート、日本語 | 171 MB  |

全 4 プリセットは seed 42 で `--format fhir` を使用 (HL7 FHIR R4
Bulk Data Access NDJSON、ResourceType ごとに 1 ファイル)。「人口」は
サンプルされる診療圏の大きさです。出力に入るのは期間内に 1 件でも
レコードがある人だけなので、患者数はそれより少なくなります (例:
`us-100` は 100 人中 50 人)。
サイズはコミット `8bd762ed9` のビルドの値で、バージョンで変わります。
プリセットごとの患者数とリソース数は[データシート](../docs/reference/datasheet.ja.md#構成)にあります。
4 つともテンプレート narrative のみです (LLM が書いた文章は含みません)。

## ローカルでデータセットをビルド

各プリセットは単一コマンドでビルド:

```bash
clinosim dataset list                          # 利用可能プリセット一覧
clinosim dataset build jp-100 --output ./jp-100-out
```

これは `clinosim simulate` の薄いラッパー — 等価なロングフォームは:

```bash
clinosim simulate \
    --country JP --population 100 --seed 42 \
    --start 2026-01-01 --end 2026-03-31 \
    --output ./jp-100-out --format fhir
```

出力は、同じ clinosim バージョンと同じオプションなら、時刻まわりの
メタデータファイル (`fhir_r4/manifest.json`、`fhir_r4/_generator_metadata.json`、
`cif/metadata.json`、narrative の `manifest.json`) を除いて別のビルドと
一致します。これが決定性の契約で、`reproducibility` CI ジョブが全 push で
確認しています ([再現性](../docs/development/reproducibility.ja.md)参照)。

JP プリセットは、`clinosim terminology fetch --country jp` で取得した日本の用語体系 (JP-CLINS・JP Core・JP-eCheckup・jpfhir-terminology の各パッケージ、厚生労働省の ICD-10 日本語名、医科診療行為マスター) を使ってビルドされます。そのため検査 Observation は JP-CLINS CoreLabo コード体系の 17 桁 JLAC10 コードを持ちます。JP プリセットを再ビルドするには、先に `clinosim terminology fetch --country jp` でこれらを一度取得します ([用語体系の取得と更新](../docs/getting-started/terminologies.ja.md))。無い場合、ビルドはこのコマンドを示すエラーで止まります。同じ clinosim バージョンで同じ版なら、同じバイト列になります。

## 作り済みデータセットは配布しません

リリースにデータセットのファイルは添付されません。プリセットには、他の組織が権利を持つコードと表示名が入るため、データは利用者が自分で生成します。所有者がライセンスを求める内容は、利用者自身のライセンスの下で使ってください。US プリセットは事前のダウンロードが要りません。JP プリセットは、clinosim が同梱しない日本の用語体系 (JP-CLINS・JP Core・JP-eCheckup・jpfhir-terminology の各パッケージ、厚生労働省の ICD-10 日本語名、医科診療行為マスター) を一度取得してからビルドします。

```bash
clinosim dataset build us-100 --output ./us-100-out

clinosim terminology fetch --country jp
clinosim dataset build jp-100 --output ./jp-100-out
```

プリセットの内容は clinosim のバージョンで変わります
([リリース番号がデータに意味すること](../docs/getting-started/versioning.ja.md#リリース番号がデータに意味すること)参照)。ビルドに使ったバージョンを記録してください。

## 倫理と免責

同梱される全データセットは **完全に合成**。clinosim は実患者データ、
PHI、PII を取り込み・参照・再現しません。出力は **臨床用途を意図
していない**、いかなる診断・治療・ケア判断にも依拠してはならない。
詳細は
[プロジェクトレベル免責](../README.ja.md#clinosim) 参照。

## データに含まれる用語体系

出力には、第三者の用語体系のコードと表示名が含まれます (例: US は ICD-10-CM、
LOINC、SNOMED CT、RxNorm、CPT。JP は厚生労働省の日本語名を持つ ICD-10、JLAC10、
YJ コード、MEDIS-DC のマスター)。MIT ライセンスが覆うのは clinosim 自身の
コードとデータで、用語体系の内容は各所有者に帰属します。所有者と版は
[`NOTICE`](../NOTICE) と [`THIRD_PARTY_TERMINOLOGIES.ja.md`](../THIRD_PARTY_TERMINOLOGIES.ja.md)、
国別の一覧は[データシート](../docs/reference/datasheet.ja.md#配布)にあります。データセットを利用・
再配布する人は、それらのコードと文言について必要なライセンスを自分で確認する責任を
負います。

## 引用

データセットが研究で使用される場合、リポジトリルートの
[`CITATION.cff`](../CITATION.cff) 経由で基礎となる clinosim release
を引用し、clinosim のバージョンとプリセット名を併記してください。

## 新規プリセット追加

1. `datasets/<name>/spec.yaml` を `name` / `country` / `population`
   / `seed` / `start` / `end` で作成。
2. `datasets/<name>/README.md` データセットカード (HuggingFace
   frontmatter + 本文) とその `README.ja.md` を追加し、
   [データシート](../docs/reference/datasheet.ja.md)にプリセットを加える。
3. `clinosim dataset build <name>` — 成功必須。
4. `bash scripts/reproduce.sh` — green 維持必須。

以上。CLI にコード変更不要 — spec は実行時に読み込まれる。
