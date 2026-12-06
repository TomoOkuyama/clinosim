# Recipe: 検査の追加

英語版: [`lab.md`](lab.md)。索引: [`README.ja.md`](README.ja.md)。

**追加するもの。** 1 つの分析物: LOINC と JLAC10 コードとその権威 snapshot、国ごとの code mapping、定数 (単位、変動、基準値)、基準範囲、表示名。オーダーは別の手順です (疾患 protocol の `labs`、panel、monitoring list で名指しする)。検査が従う規則は [`docs/design-guides/lab-orders-and-results-spec.md`](../design-guides/lab-orders-and-results-spec.md) にあり、このページはファイルの場所を示します。

**実例。** `Zinc`。コミットしない使い捨てコピーに US と JP で追加しました。LOINC `5763-8` ("Zinc [Mass/volume] in Serum or Plasma"、tx.fhir.org の `$lookup` で読了、LOINC 2.83) と JLAC10 分析物 `3I030` (亜鉛、略称 Zn、JSLM master v137 の分析物コード シートで読了)。例の基準範囲 (60-120 ug/dL) と基準値 (90) は仮置きで出典ではありません。実際の項目は出典を引きます。亜鉛は `physiology/` のどこにもモデル化されていないので、値は基準値に通常のノイズを乗せたもの (`baseline_normals`) です。患者の状態に値が従う検査 (プロカルシトニン、`physiology/_lab_derivation_thresholds.py`) は曲線のモデルも要ります (末尾参照)。

## 触るファイル

| # | ファイル | 入れるもの | 欠けた・誤ったときに失敗するもの |
|---|---|---|---|
| 1 | `clinosim/codes/data/loinc.yaml` | `5763-8`: `en` (snapshot の designation の 1 つ、通常は LONG_COMMON_NAME) と `ja` | 手順 2 が無い: `tests/unit/codes/test_replaced_codes_3157.py::test_every_registered_code_is_in_the_authoritative_snapshot` (`['5763-8'] == []`)。designation でない `en` (`Zinc level`): `tests/unit/codes/test_display_matches_authoritative.py::test_curated_displays_match_authoritative` |
| 2 | `clinosim/codes/authoritative/loinc_2_83_tx.json` | `$lookup` が返す形の `concept` 行 (`display`、`short_display`、`designation`、`status`) と、1 増やした `metadata.clinosim_codes_total` | 同じ `test_replaced_codes_3157.py` のテスト (総数を上げるまで `assert 373 == 374`) |
| 3 | `clinosim/codes/data/jlac10.yaml` | `3I030`: `en` と `ja`。`ja` は master の名称をそのまま含む | `tests/unit/codes/test_jlac10_master_3164.py::test_every_registered_analyte_code_is_in_the_master` |
| 4 | `clinosim/codes/authoritative/jlac10_jslm_137.json` | JSLM master の `concept` 行 `{code, display, abbreviation, display_en}` | 同じテスト |
| 5 | `clinosim/locale/us/code_mapping_lab.yaml`、`clinosim/locale/jp/code_mapping_lab.yaml` | `Zinc: "5763-8"` と `Zinc: "3I030"` (内部の検査名が他のあらゆる場所でのキー) | JP 行だけで手順 3 が無い: `tests/unit/codes/test_jp_lab_codes_2261.py::test_every_mapped_jp_lab_resolves_and_has_a_jlac10_display` と `tests/unit/codes/test_codes_jlac10.py::TestJLAC10Integrity::test_every_mapped_code_exists`。US 行だけでは何も失敗しなかった |
| 6 | `clinosim/modules/observation/reference_data/lab_constants.yaml` | 例では `biological_cv`、`analytical_cv`、`precision`、`units` (UCUM)、`baseline_normals` を記入。`physiologic_limits` と `panic_thresholds` は検査が持つ場合のみ。節内の全分析物に `units` が要る (`LabConstants` が読み込み時に検査) | **何も失敗しない**: 検査をオーダーしてこのファイルに触れないと、stay はエラーなく、Zinc の結果なしで生成された (FHIR 出力に Zinc Observation がゼロ) |
| 7 | `clinosim/locale/us/reference_range_lab.yaml`、`clinosim/locale/jp/reference_range_lab.yaml` | 単位付きの範囲と、`text` の出典。出典が性別・年齢別の行を示す場合はその行 | **何も失敗しない**: Observation は `referenceRange` なし、interpretation `N` で出力される |
| 8 | `clinosim/locale/shared/lab_display.yaml` | `zinc: {en: Zinc, ja: 亜鉛}`: narrative、LLM context、レポート結論が表示する名前 | FHIR Observation には影響しない (その text は code table から来る)。narrative は内部名に fallback する |

例で不要だったもの: `clinosim/modules/observation/reference_data/lab_aliases.yaml` (別表記の名前のときだけ)、`lab_panels.yaml` (検査が panel に属すときだけ)、`pediatric_reference_ranges.yaml` (小児に固有の範囲があるときだけ)。

手順 6 と 7 は黙って失敗するので、あえて載せています。オーダーされたのに結果が出ない検査、範囲なしで結果が出る検査は、どのテストも名指ししない品質上の欠落です。毎回下の出力を確認してください。

## 手順

1. コードは出典 (LOINC は tx.fhir.org か LOINC browser、JLAC10 は JSLM master) から読む。記憶から書かない。
2. 手順 1 から 5 (コードと snapshot)、次に 6 から 8。
3. protocol で検査をオーダーし、stay を生成 (`clinosim test-disease <disease_id> -n 2 --country US --format fhir-r4 --output <dir>`、`--country JP` も) して Observation を読む。
4. 下の確認を実行する。

## 確認

```bash
pytest tests/unit/codes tests/unit/codes/test_codes_jlac10.py tests/unit/codes/test_jp_lab_codes_2261.py tests/unit/locale tests/unit/modules/observation/test_lab_constants_yaml_2302.py
```

生成した FHIR で、Observation が LOINC コード (US)、JLAC10 と LOINC コード (JP)、UCUM の `valueQuantity`、`referenceRange`、妥当な interpretation を持つこと。全 unit suite (`pytest tests/unit tests/modules tests/simulator`) は、例で 8 手順すべてを入れた状態で通りました。

## 値が患者に従うとき

`baseline_normals` は physiology がモデル化しない分析物の値です。疾患や薬剤が動かす検査は、患者の生理状態から導出されます (`clinosim/modules/physiology/engine.py`、閾値は `_lab_derivation_thresholds.py`。モデルの仕様は [`clinosim/modules/physiology/SPEC.md`](../../clinosim/modules/physiology/SPEC.md))。規則は lab-orders spec §2 にあります。

## 記載すべき出典

コードは権威出典 (snapshot の行が根拠)、基準範囲はその根拠の学会または添付文書を `text` に、基準値と変動は元の論文または表 (出典の無い定数を見つけたら変更せず pull request に列挙する)。
