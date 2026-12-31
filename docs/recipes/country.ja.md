# Recipe: 国の追加

英語版: [`country.md`](country.md)。索引: [`README.ja.md`](README.ja.md)。

**追加するもの。** 国のフォルダ `clinosim/locale/<cc>/` と、その外にある 4 つの項目。完全な手引き (profile の項目、implementation、FHIR profile、テスト チェックリスト) は [`docs/add-your-country.ja.md`](../add-your-country.ja.md) で、表「What fails loudly and what falls back」が、ファイルが欠けたときの挙動を述べます。このページは scaffold を実測した手順です。

**実例。** `XX`。`clinosim/locale/us/` のコピーで `country.yaml` を `code: XX` にし、コミットしない使い捨てコピーで実施。値は US のままでした。実際の国は全値を出典付きの自国のデータに置き換えますが、scaffold はそれを検査しません。

## 触るファイル

例が止まった順です。

| # | ファイル | 入れるもの | 無いと失敗したもの |
|---|---|---|---|
| 1 | `clinosim/locale/<cc>/` (`us/` のコピー) と `country.yaml` (`code`、`healthcare_system`、`fhir_profiles`、`features`) | 国の profile。このファイルがあれば国が存在する (国からディレクトリへの map は無い) | フォルダのファイル欠落: `docs/add-your-country.ja.md` の表 (`addresses.yaml`、`care_practice.yaml`、`population_genetics.yaml` では実行が止まる。他は fallback するか値が黙って欠ける) |
| 2 | `clinosim/config/<stem>.yaml` | `healthcare_system` が指す医療制度 config | 例は `us` を再利用しており、この手順は確認していない |
| 3 | `clinosim/locale/shared/naming_rules.yaml` | トップレベルの `xx:` ブロック | 最初の患者で `load_naming_rules` (`clinosim/locale/loaders/demographics.py`) が `KeyError: 'xx'` |
| 4 | `clinosim/modules/population/reference_data/anthropometric_reference.yaml` の `pediatric_growth` | 年齢・性別ごとの身長・体重・頭囲の `XX:` ブロック | 読み込み時に `pediatric_growth countries must be the supported countries ['JP', 'US', 'XX'], got ['JP', 'US']` |
| 5 | `clinosim/modules/encounter/reference_data/minor_burn.yaml` と `minor_laceration.yaml` の `diagnosis_variants[].codes` | 各 variant に `xx:` のコード | `ValueError: invalid encounter condition YAML: minor_burn.yaml` |
| 6 | 国の code files と mapping (`clinosim/codes/data/`、`code_mapping_*.yaml`) | 権威 snapshot を伴う登録済みコード | `tests/unit/codes/test_diagnosis_code_coverage.py`。[薬剤の追加](drug.ja.md)、[検査の追加](lab.ja.md) 参照 |
| 7 | `tests/unit/docs/test_configuration_spec_guards.py::test_unvalidated_locale_yamls_list_only_shrinks` と、その一覧 `tests/unit/unvalidated_locale_yamls.txt` | 新フォルダの全 YAML が model を持つか、この一覧に載る (一覧は縮むものなので model を優先) | テストが model の無いフォルダの全ファイルを名指しする |
| 8 | `tests/unit/modules/disease/test_disease_entry_completeness.py` (`_DISEASE_TABLES`) | `demographics.yaml` の `disease_incidence` (各項目の `risk_factors` を含む) と `seasonal_modifiers` を `us` と `jp` と同様に宣言し、国に値が無い疾患は理由付きで allow-list に | `test_every_per_disease_table_is_declared`: "a YAML mapping keyed by disease ids is not declared in _DISEASE_TABLES: [('clinosim/locale/<cc>/demographics.yaml', ('disease_incidence',)), ...]" |
| 9 | `tests/unit/core/test_country_profile_3140.py::test_supported_countries_are_the_profile_directories` | 固定 tuple `('JP', 'US')` に新しいコード | `assert ('JP', 'US', 'XX') == ('JP', 'US')` |
| 10 | 名前付き implementation、または clinosim が知らない FHIR profile | コア編集 (`clinosim/country_profile.py` の `IMPLEMENTATION_MODULES`)。プロファイルファミリーはデータ (`fhir_profile_families.yaml`) で、新しいのはそのビルダーコードだけ | 未確認 |

手順 1、3、4、5 の後、`clinosim simulate --country XX --population 5 --seed 42 --format fhir-r4` は最後まで走りました。例に対する全 unit・module・simulator suite は 7 テストが失敗しました。3 つは手順 7 から 9、他の 4 つ (`tests/unit/modules/test_target_los_config_resolver.py` の `test_unknown_country_raises`、`tests/unit/modules/identity/test_identity.py` の `test_unsupported_country_raises`、`tests/unit/countries/test_country_checks_use_countries_2838.py` の `test_a_country_without_a_profile_has_no_code[XX]`、`tests/unit/countries/test_country_policy_3143.py::test_third_country_fails_loudly_where_its_data_is_missing`) は `XX` を存在しない国のコードとして使っており、これは recipe ではなく例のコードの性質です。実際の自国のコードを使い、テストがそれを未対応として名指ししていればテストを変更してください。

## 手順

1. フォルダをコピーして `code` を設定し、上のコマンドを実行して止まるたびに直す (手順 3 から 5)。
2. scaffold の全値を、出典付きの自国の値に置き換える。ここが仕事の大半で、何も検査しない。
3. `docs/add-your-country.ja.md` のテスト チェックリスト (2 回実行のバイト比較を含む) を実行する。

## 確認

```bash
clinosim simulate --country XX --population 5 --seed 42 --format fhir-r4 --output <dir>
pytest tests/unit/docs/test_add_your_country_scaffold.py tests/unit/locale tests/unit/codes/test_diagnosis_code_coverage.py
```

## 記載すべき出典

フォルダの全表は出典をコメントに書く: 人口統計と氏名は国の国勢調査や registry、基準範囲は国の臨床検査の学会、code mapping はコード体系の権威。`us/` からコピーして置き換えていない値は仮置きで、pull request にそう書きます。

## 関連

[`docs/add-your-country.ja.md`](../add-your-country.ja.md)、[`docs/reference/extension-guide.ja.md`](../reference/extension-guide.ja.md)。
