# Recipe: 薬剤の追加

英語版: [`drug.md`](drug.md)。索引: [`README.ja.md`](README.ja.md)。

**追加するもの。** 薬剤カタログの 1 項目 (内部 `drug_id`、英語名と日本語名、RxNorm と YJ の code table への pointer、薬剤 class) と、その項目が指す code table の行と権威 snapshot の行。カタログにある薬剤はまだ誰にも投与されません。疾患 protocol、予防投与 rule、rule ファイルで `drug_id` を名指しして使います (下記「使う」)。これは別の変更です。

**実例。** `fondaparinux`。コミットしない使い捨てコピーに追加しました。RxCUI `321208` (RxNav `/REST/rxcui/<name>` と `/historystatus`、status Active、term type IN、2026-12-06 に読了)。YJ `3339400G2025` (アリクストラ皮下注２．５ｍｇ)。MHLW 薬価基準収載品目リスト `tp20260612-01_05.xlsx` と MEDIS HOT master `MEDIS20261031.TXT` で読了。下の表は、この例が必要とした内容を、最初に落ちたテストの順に並べたものです。

## 触るファイル

| # | ファイル | 入れるもの | 欠けた・誤ったときに落ちるテスト |
|---|---|---|---|
| 1 | `clinosim/codes/data/drugs.yaml` | 項目: `names.en` と `names.ja`、`codes.rxnorm`、経路 class (`oral`、`injection` など) ごとの `codes.yj`、`classes` (薬剤が属する全 class。rule は class で照合する)、`aliases`、`default_interval_hours`、`default_route`。スキーマはファイル冒頭 | RxCUI だけの項目: `tests/unit/codes/test_rxnorm_codes_name_their_drug.py::test_every_rxcui_is_current_and_names_its_drug` ("missing from the RxNav snapshot") と `tests/unit/codes/test_drugs_catalog_1792.py::test_every_rxnorm_pointer_resolves_against_rxnorm_yaml` |
| 2 | `clinosim/codes/authoritative/rxnorm_rxnav_snapshot.json` | RxNav の `historystatus` が返す形の `concept` 行 `{code, status, name, tty}` を 1 行 | `test_every_rxcui_is_current_and_names_its_drug` (失効した RxCUI や薬剤名と語を共有しない名前もここで落ちる) |
| 3 | `clinosim/codes/data/rxnorm.yaml` | RxCUI の表示名 `en` と `ja` (表示名の商品名装飾は FHIR 出力時に除かれる) | `test_every_rxnorm_pointer_resolves_against_rxnorm_yaml` |
| 4 | `clinosim/codes/data/yj.yaml` (JP のみ) | YJ コードと `en` (一般名)、`ja` (MHLW リストの製品名をそのまま) | `tests/unit/codes/test_jp_yj_class_codes_name_their_drug.py::test_catalog_yj_codes_name_their_drug` と `tests/unit/codes/test_yj_used_subset_4026.py` |
| 5 | `clinosim/codes/authoritative/yj_mhlw_snapshot.json` (JP のみ) | MHLW 薬価基準収載品目リストの `codes.<YJ>` = `{ingredient, product}` | `test_catalog_yj_codes_name_their_drug` (そのコードで `KeyError`) |
| 6 | `clinosim/codes/authoritative/yj_medis_hot_used.json` (JP のみ) | 手で編集しない。手順 4 の後に `python scripts/refresh_authoritative_yj_used.py --source h<YYYYMMDD>/MEDIS<YYYYMMDD>.TXT --fetched <date>` を実行する。MEDIS master は [`clinosim/codes/authoritative/README.md`](../../clinosim/codes/authoritative/README.md) の「Verifying a new YJ code」のとおりに取得する。コードが master に無ければ書き込まずに止まる | `tests/unit/codes/test_yj_used_subset_4026.py::test_every_catalog_and_registry_code_is_in_the_subset` と `::test_gate_answers_match_the_full_file`。`::test_subset_records_its_master_edition` は版と取得日を固定しているので、別の日に更新するとその固定値を編集することになる |
| 7 | `tests/unit/codes/test_codes_yj_hot7_split.py` (JP のみ) | 固定された YJ コード総数 (docstring に過去の変更が列挙されている) | `TestFileSeparation::test_split_preserves_total_count` |
| 8 | [`clinosim/codes/authoritative/README.md`](../../clinosim/codes/authoritative/README.md) の表と [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md) | 更新が記録した master の版と取得日 (「Verifying a new YJ code」の手順 4) | テストでは検査されない |

この例で必要なかったもの (実測):

- `clinosim/locale/us/code_mapping_drug.yaml`: 薬剤の code mapping はカタログとこのファイルの和集合なので、行が無くても `drug_code("fondaparinux", "US")` は `("rxnorm", "321208")` を返した (`clinosim/locale/loaders/demographics.py::load_code_mapping`)。カタログの `names.en` と異なる内部薬剤名のときだけ行を足す。JP の薬剤 mapping ファイルは無く、JP コードは `codes.yj` から来る。
- `clinosim/codes/data/rxnorm_scd.yaml`: 注文の用量から RxNorm の臨床薬剤を選ぶ表。無くてもテストは落ちなかった。用量で製品を選ばせたいときに `python scripts/refresh_rxnorm_scd.py` で作る。
- `clinosim/codes/data/yj_strengths.yaml`: 錠剤・カプセル用 (注射には無い)。

YJ コードの無い薬剤はエラーではありません。JP の注文は JP-CLINS eCS の `nocoded` slice で出力されます。

## 使う

薬剤は `drug_id` で名指しします。疾患 protocol (`drugs.first_line`、`post_op`、`discharge_oral` など)、`clinosim/modules/prophylaxis/reference_data/prophylaxis_rules.yaml`、`clinosim/modules/drug_safety/reference_data/` の rule ファイルのいずれかです。綴りを誤った id (例の `hip_fracture` protocol での `fondaparinx`) はエラーなく読み込まれ、ファイルと行を示す `tests/unit/codes/test_catalog_referential_integrity_1792_phase6.py::test_every_drug_id_reference_resolves_against_catalog` が検出します。protocol で薬剤を使うと生成物が変わります。これは独自の根拠 (コホート比較、regression golden) を要する挙動変更です。

## 手順

1. コードは権威出典 (RxNav、MHLW リスト、MEDIS master) から読む。記憶からコードを書かない。
2. 手順 2、3、5、次に 1 と 4、次に 6 と 7。
3. 下の確認を実行する。

## 確認

```bash
pytest tests/unit/codes tests/unit/codes/test_drugs_catalog_1792.py tests/unit/codes/test_catalog_referential_integrity_1792_phase6.py tests/unit/codes/test_codes_yj_hot7_split.py
```

全 unit suite (`pytest tests/unit tests/modules tests/simulator`) は、例の手順 1 から 3 (US のみ) で 23500 件が通りました。JP の行を足すと失敗したのは手順 7 の固定値だけで、これを更新して上の対象テストで確認しました。

## 記載すべき出典

RxCUI は RxNav (snapshot の行が根拠)、YJ コードは MHLW 薬価基準収載品目リストと MEDIS master の版、rule が依拠する class の付与は rule が引く添付文書またはガイドライン。

## 関連

[`clinosim/codes/README.ja.md`](../../clinosim/codes/README.ja.md) (code table)、[`clinosim/codes/data/drugs.yaml`](../../clinosim/codes/data/drugs.yaml) の冒頭 (スキーマ)、[`clinosim/codes/authoritative/README.md`](../../clinosim/codes/authoritative/README.md) (snapshot)、新しい class が要る薬剤は [相互作用 rule の追加](interaction-rule.ja.md)。
