# 変更がチェックに失敗したとき

英語版: [`when-a-check-fails.md`](when-a-check-fails.md)。目次: [`README.ja.md`](README.ja.md)。

データファイルを編集して PR (プルリクエスト) を出したところ、PR のチェックが赤くなった。このページは、よくある 3 種類の失敗が何を意味し、誰が直すかを説明します。どれも、臨床的な編集が間違っているという意味ではありません。

## ご自身で読み取れる 2 つの失敗

### ファイルが読み込めない

データファイルは、プログラムが読み込むときに検査されます。構造に誤りがあると、実行はその場で止まります。`clinosim/modules/disease/reference_data/sepsis.yaml` をわざと壊して `clinosim test-disease sepsis -n 1 --seed 42` を実行した 2 つの例です。

- **未知または綴り違いのキー** (ここでは `target_los:` を `target_losx:` にした場合)。長い Python のトレースバックが出て終了します。最後の数行を読んでください。

  ```
  pydantic_core._pydantic_core.ValidationError: 1 validation error for DiseaseProtocol
  target_losx
    Extra inputs are not permitted [type=extra_forbidden, ...
  ```

  モデル名の下の行が、許可されていないキーです。このメッセージにはファイル名が出ません。実行した疾患 (`sepsis`) からファイルが分かり、キー名からどの行かが分かります。綴りを直してください。新しい項目を足すつもりだった場合は、キーを消します (新しいキーの追加は開発者の作業です。[コードにあるもの](editing-and-checking.ja.md#コードにあるものと変更の依頼方法) を参照)。

- **未知の条件名** (ここでは `ckd` を `CKD` と書いた場合)。メッセージにファイル名、ファイル内の位置、名前が出ます。置き換えられた名前の場合は、書くべき名前も出ます。

  ```
  ValueError: sepsis.yaml: severity.modifiers[0].condition: unknown severity modifier condition 'CKD'; write 'ckd' (docs/design-guides/naming-spec.md section 4) (register it in clinical_course/modifier_conditions.py, ...)
  ```

  条件名は閉じた一覧から選びます ([`docs/design-guides/condition-vocabulary-spec.ja.md`](../design-guides/condition-vocabulary-spec.ja.md))。一覧にある名前を使ってください。必要な条件が一覧になければ、訂正 issue を起こしてください。名前の追加は開発者の作業です。

GitHub 上では、同じ失敗が赤いユニットテストのジョブとして表示されます。ジョブのログを開き、`validation error` か `unknown` を検索してください。上のコマンドでローカルでも再現できます (インストールは [README](../../README.ja.md))。

### テストが許さない値

いくつかのテストは臨床的な整合性を守っています (たとえば、疾患ファイルに書いた薬剤が薬剤表にあること、コードがコード表にあること)。メッセージに足りない項目が書かれます。新しい項目をどのファイルに載せる必要があるかは、[`docs/recipes/`](../recipes/README.ja.md) の該当ページに全部載っています。

## メンテナが対応する失敗: 回帰テストの golden

### golden とは

一部のテストは、決まった例示患者の集まり (`tests/fixtures/patient_profiles/` のプロファイル。それぞれ疾患、重症度、国、シードが決まっています) を生成し、生成した記録文を文書ごとに、保存してあるコピー (**golden**) と比べます。golden は、期待される出力をリポジトリの `tests/fixtures/patient_profiles/<プロファイル ID>/template/` に保存したもの (文書 1 件が JSON 1 ファイル) にすぎません。編集がそのプロファイルの患者の出力を変えると、比較は失敗します。プロファイルが使う疾患の臨床訂正なら、変わるのは当然です。この失敗は「保存してあるコピーが古い」という通知であって、何かが壊れた報告ではありません。

失敗は次のように表示されます (`acute_mi` の英語の主訴を変えた場合)。

```
Failed: Narrative regression for us_inpatient_acute_mi (template): 0 changed, 38 missing, 38 extra document(s).
If intentional, run `clinosim regenerate-goldens --profile us_inpatient_acute_mi` + commit.
  MISSING  us_inpatient_acute_mi/template/doc-ENC-FORCED-0001-426420671490-01.json (golden file exists, the run did not produce this document)
```

文書のファイル名には内容の短いハッシュが含まれるため、記録文が変わると名前も変わり、多数の文書が「missing」と「extra」として並びます。まず「If intentional, run ...」の行を読んでください。プロファイルとコマンドが書かれています。

### 誰が再生成するか

プロジェクトの運用: 外部の貢献者の変更が意図したもの (値を意図的に変え、出力がそれに応じて動いた) であれば、メンテナが golden を再生成して PR のブランチにコミットします。または、PR でメンテナによる編集を許可するようお願いすることがあります。ご自身で何かを実行する必要はありません。PR の本文に、該当する疾患の出力が変わる見込みであることを書いてください。メンテナが対応します。メンテナは golden の差分も読み、変えるつもりだった箇所だけが変わったことを確認します。

### ご自身で再生成する場合

ソースの checkout と Python 環境が必要です ([CONTRIBUTING](../../CONTRIBUTING.ja.md) 参照)。

| golden | コマンド |
|---|---|
| 1 つのプロファイルのテンプレート記録文 | `clinosim regenerate-goldens --profile us_inpatient_acute_mi` |
| 全プロファイルのテンプレート記録文 | `clinosim regenerate-goldens --all` |
| mock の言語モデルプロバイダの記録文 (`llm-mock` フォルダ) | `clinosim regenerate-goldens --profile us_inpatient_acute_mi --provider mock` |

失敗したプロファイルごと、失敗した種別ごとに実行します (既定は `template`。失敗メッセージに種別が書かれています)。コマンドは再生成した golden の数を表示し、他の種別には触れません。その後 `git diff` を読みます。変わったファイル 1 つが文書 1 件で、差分には変えるつもりだった文言だけが含まれるはずです。golden は、データの編集と一緒にコミットします。プロファイル ID は `tests/fixtures/patient_profiles/` 下のフォルダ名です。日本のプロファイルの回帰テスト全体の実行には、[`tests/regression/README.md`](../../tests/regression/README.md) にある JP-CLINS パッケージが必要です。この部分はメンテナが実行できます。golden の存在理由と比較方法は [`tests/regression/README.md`](../../tests/regression/README.md) にあります。

## 提出前に編集の効果を見る

シードを固定すると、2 回の実行の違いは編集だけになります。例は、重症敗血症の日本の在院日数を変えて比べるものです。

1. 編集の**前**に生成します。出力フォルダは毎回新しいものを選んでください。

   ```
   clinosim test-disease sepsis -n 5 --seed 42 --country JP --severity severe --format fhir-r4 -o out/sepsis_before
   ```

   最後の要約に `sepsis  5  (LOS avg 35.8d)` が含まれます (LOS は在院日数)。

2. ファイルを編集し (たとえば `target_los:` > `japan:` > `severe:` > `mean: 35` を `mean: 28` に)、同じコマンドで新しいフォルダに**後**を生成します。

   ```
   clinosim test-disease sepsis -n 5 --seed 42 --country JP --severity severe --format fhir-r4 -o out/sepsis_after
   ```

   要約は `LOS avg 22.4d` になります。

3. 2 つのフォルダを比べます。

   ```
   diff -rq out/sepsis_before out/sepsis_after
   diff out/sepsis_before/fhir_r4/Encounter.ndjson out/sepsis_after/fhir_r4/Encounter.ndjson
   ```

   1 つ目は違いのあるファイルの一覧です (記録文、時刻を含むメタデータ、オーダーなど多数になります)。2 つ目は受診期間を示し、1 人目の入院は 2024-06-15 から 2024-07-16 だったものが 2024-06-15 から 2024-07-06 に変わっています。編集に関係するリソースのファイル (用量なら `MedicationRequest.ndjson`、検査なら `Observation.ndjson`) も同様に開いてください。

見るべき点は、変えた指標が意図した方向に動いたこと、無関係なものが動いていないことです。`--severity` と `--archetype` はシナリオを固定します。`-n` は患者数、`-s` / `--seed` はシードです (既定 42)。在院日数が動けば記録文、オーダー、文書数も動くので、`diff` が大きくなるのは正常です。PR の本文に、前後の数値を書いてください。

生成したフォルダは、終わったらご自身で削除してください。

## 困ったとき

チェックが失敗して原因が分からないときは、失敗したジョブ名とログの最後の数行を PR に書いてください。メンテナが読みます。提出の全体は [編集と確認](editing-and-checking.ja.md#提出) を参照してください。
