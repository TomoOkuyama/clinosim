<!-- README.md から抽出 (Issue #568 PR A2)。本ファイルの見出しが変更されたら README のポインタを更新。 -->

# データセット

4 つの名前付きデータセットプリセットが
[`datasets/`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/) 配下に配置 — smoke テストとデモ用の小規模
(US/JP × 100)、ML 開発用の中規模 (US/JP × 1000)。全 seed 42 で
CLI から再現可能にビルド可能:

```bash
clinosim dataset list                                    # プリセット一覧
clinosim dataset build jp-100 --output ./jp-100          # プリセット 1 件をビルド
```

| Preset | Country | 人口 | Period | リリース tarball (v0.7.5) |
| --- | --- | ---: | ---: | ---: |
| [`us-100`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/us-100/)   | US | 100  | 3 ヶ月 | 1.3 MB  |
| [`us-1000`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/us-1000/) | US | 1000 | 6 ヶ月 | 18.7 MB |
| [`jp-100`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/jp-100/)   | JP | 100  | 3 ヶ月 | 0.46 MB |
| [`jp-1000`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/jp-1000/) | JP | 1000 | 6 ヶ月 | 25.5 MB |

各プリセットは HuggingFace 形式のデータセットカード
(`datasets/<name>/README.md`) を同梱し、メタデータ手直しなしで HF
Hub に push 可能。データ構築に使用した正確な clinosim バージョンを
引用してください (リポジトリ直下の `CITATION.cff` 参照)。

プリセットに頼る前に、[データシート](datasheet.ja.md) (動機、構成、用途、限界、
データに含まれる第三者の用語体系)、[データを使うときの手引き](using-the-data.ja.md)
(正解データと観測データ、ラベル漏れ、分割、決定性、読み込みレシピ)、
[検証と限界](validation-and-limitations.ja.md)を読んでください。「人口」は
サンプルされる診療圏の大きさで、出力に入るのは期間内に 1 件でもレコードが
ある人だけです。

タグ付きリリースごとに、CI の release ワークフローは全 4
プリセットをビルドし GitHub Release アセットとして attach するので、
tag 付き dataset は特定 `clinosim` バージョンに pin される。
ローカル再現 (または未リリースの master での再ビルド) には
`clinosim dataset build` を使用。

FHIR サーバ (HAPI FHIR 等) にデータセットをロードするには
[`../fhir-server-ingestion.ja.md`](../fhir-server-ingestion.ja.md)
参照。

---
