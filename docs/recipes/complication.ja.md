# Recipe: 合併症の追加

英語版: [`complication.md`](complication.md)。索引: [`README.ja.md`](README.ja.md)。

**追加するもの。** 疾患 protocol の `complications:` の下のブロック 1 つと、全合併症 token が要る 2 つの表の行: 表示名 (英語と日本語) と診断分類 (コード化、非診断イベント、または保留)。合併症は token (ブロックの `name`、小文字、単語を `_` でつなぐ) で、日次ループが入院日に発火させることがあります。stay への影響はブロックの `state_impact`、`actions`、`monitoring_labs` です。

**実例。** `influenza_respiratory_failure`。コミットしない使い捨てコピーの `clinosim/modules/disease/reference_data/influenza.yaml` にブロックを追加しました。例は `J96.00` でコード化しました (コード files と診断 mapping に登録済み)。新しいコードは `AGENTS.md` の「Diagnosis code coverage」の連鎖が要りますが、例では確認していません。

## 触るファイル

| # | ファイル | 入れるもの | 欠けた・誤ったときに落ちるテスト |
|---|---|---|---|
| 1 | `clinosim/modules/disease/reference_data/<disease_id>.yaml` の `complications:` | ブロック: `name`、`description`、`probability_per_day` と `onset_day_range` (または `parent_complication` と `probability_given_parent`)、`risk_factors`、`state_impact`、`actions`、`monitoring_labs`。キーと型は `clinosim/modules/clinical_course/complication_entry.py` の entry model | 綴りを誤ったキー (`monitoring_lab`) は読み込み時に `influenza.yaml: invalid complication blocks: ... Extra inputs are not permitted` で失敗 (`tests/unit/modules/clinical_course/test_complication_entry_model_4138.py`、`tests/unit/modules/disease/test_disease_yaml_key_coverage.py`) |
| 2 | `clinosim/locale/shared/narrative_complications.yaml` | `influenza_respiratory_failure: {en: ..., ja: ...}`。日本語名は英語 slug ではない | 手順 1 だけ: `tests/unit/locale/test_complication_labels_3300.py::test_every_emitted_complication_has_en_and_ja[influenza_respiratory_failure]` と完全性 gate (下記) |
| 3 | `clinosim/modules/clinical_course/reference_data/complication_diagnosis_codes.yaml` | 次のいずれか: `codes:` (token から内部診断コード)、`non_diagnosis:` (疾患を指さないイベントや治療の影響)、`pending:` (疾患に近いがコード未決定の token)。protocol が別にコード化する token は `protocol_codes:` | 手順 1 だけ: `tests/unit/modules/clinical_course/test_complication_conditions_remaining_3872.py::test_every_declared_token_is_coded_or_explicitly_classified` と gate。`tests/unit/modules/clinical_course/test_protocol_complication_codes_3907.py` が `protocol_codes` を守る |
| 4 | 新しいコードの code files: `clinosim/codes/data/icd-10-cm.yaml`、`icd-10.yaml`、`clinosim/locale/{us,jp}/code_mapping_diagnosis.yaml` | `AGENTS.md` の「Diagnosis code coverage」参照 | `tests/unit/codes/test_diagnosis_code_coverage.py` (例では未確認) |
| 5 | `clinosim/modules/clinical_course/reference_data/complication_actions.yaml` | 新しい実行アクションのときだけ。このファイルに無い `actions` 文字列は、ループが実行しない臨床メモ (ファイル冒頭がどの種類が実行されるかを述べる) | 新しい実行種類はコード: [`clinosim/modules/clinical_course/README.ja.md`](../../clinosim/modules/clinical_course/README.ja.md) の「合併症アクションの種類の追加」と `clinosim/modules/clinical_course/complication_handlers/` |
| 6 | `tests/refactor_corpus/scenarios/<NNN>_<id>.yaml` (新規ファイル。番号はメンテナが割り当てる) | 強制 stay: `force_complications: [{name: influenza_respiratory_failure, day: 3}]` と、経路の fired counter の `expect:` | `python tests/refactor_corpus/run_corpus.py check <counters file>` |

手順 2 と 3 を足すと、手順 1 だけで失敗した 4 テスト (既存の 2 つと完全性 gate の 2 ケース) は通りました。例はその後に全 suite では回していません。

## 完全性 gate

`tests/unit/modules/disease/test_disease_entry_completeness.py` は合併症ごとの表を、必須 (合併症名または親、およびマージ stay のキーのための全疾患 id に表示名が要る。宣言された全 token に分類が要る) または任意 (`monitoring_labs`、`actions`: 合併症が持たなくてもよい) として宣言しています。必須の項目が無いと、gate は表と token を名指しして失敗します。解消は、項目を足すか、同じファイルのその表の allow-list に token を理由付きで足すかです。合併症の表の allow-list は現在空です。

## 手順

1. ブロック (手順 1)。出典をコメントに。発生率と発症窓は引いた研究を示す。
2. 手順 2 と 3 (新しいコードなら 4)。
3. 確認を実行し、生成した stay (`clinosim test-disease <disease_id> -n 3 --country US` と `--country JP`) の記録に合併症が出るのを読む。

## 確認

```bash
pytest tests/unit/locale tests/unit/modules/clinical_course tests/unit/modules/disease tests/unit/modules/disease/test_disease_yaml_key_coverage.py tests/unit/codes/test_diagnosis_code_coverage.py
```

## 記載すべき出典

日あたり発生率、発症窓、リスク因子の乗数は元の論文または registry、診断コードは権威表 (CMS、WHO、MHLW。[`docs/CONTRIBUTING-modules.ja.md`](../CONTRIBUTING-modules.ja.md) のとおり)。出典の無い定数を見つけたら変更せず pull request に列挙します。

## 関連

[`clinosim/modules/clinical_course/README.ja.md`](../../clinosim/modules/clinical_course/README.ja.md) (stay 内の拡張点: 退院基準と合併症アクションの種類)、[疾患の追加](disease.ja.md)。
