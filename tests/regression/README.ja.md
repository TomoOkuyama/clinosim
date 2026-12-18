# `tests/regression/` — patient profile golden 回帰テスト

profile ごとの golden snapshot がバイト単位で一致することを確認する pytest の opt-in 階層です。必要なときに実行する (`pytest tests/regression -m regression`) ほか、すべての pull request でも実行されます (`.github/workflows/ci.yml` の `Fast tests` ジョブ)。profile ごとに生成したコホート全体をメモリに読み込むため、通常の `pytest` の対象には**含まれません**。`-m` の式が `regression` を選ばない限り、`conftest.py` がここのテストをすべて skip します。

## ここに置くもの

- **golden ファイルの整合性**: `tests/fixtures/patient_profiles/*.yaml` の各 patient profile fixture には、文書ごとの golden snapshot `<profile_id>/<variant>/<document_id>.json` があります (`<variant>` は `template` または `llm-<tag>`、例 `llm-mock`。1 文書 1 ファイル)。`clinosim regenerate-goldens --profile <id>` の出力が、コミット済みの golden と同じ文書を同じ内容で持つことを確認します。文書が足りない、余分にある、内容が違う場合は失敗し、失敗メッセージが golden ファイル (`<profile>/<variant>/<document_id>.json`) と、その profile と variant の `regenerate-goldens` コマンドを示します。golden の差分を確認するには、変わったファイルを読みます。1 ファイルが 1 文書です。
- **比較の厳密さ**: `test_golden_comparison.py` は比較そのものの挙動 (不足・余分・変更) を固定し、`test_profile_golden_integrity.py` は profile と golden ディレクトリの対応を固定します。
- **narrative の回帰**: `test_narrative_profiles.py` は fixture に narrative generator を走らせ、コミット済みの narrative snapshot と比べます。

## ここに置かないもの (`tests/e2e/` に置く)

- コホート全体のシミュレーション実行 (`clinosim simulate --country US --population 100 ...` のようなもの)。
- コホート横断の不変条件 (R 値・P 値の分布、薬剤構成の集計確認など)。
- コホート全体の出力の形 (CIF・CSV・FHIR ファイル) のテスト。

2 つのディレクトリを分けているのは、pytest マーカー (`regression` と `e2e`) が別々の CI パイプラインに対応するためです。

| マーカー | 通常の実行に含まれるか | CI ジョブ | 対象 |
| --- | --- | --- | --- |
| `regression` | opt-in のみ | すべての pull request (`ci.yml` の fast tests) | patient profile golden の一致 |
| `e2e` | 通常の unit の実行には含まれない | 速いファイルはすべての pull request、遅いファイルはナイトリー (`nightly.yml`) | コホート全体のシミュレーション統合 |

マーカーの全一覧は `AGENTS.md` の「Testing conventions」を、どのジョブがどのテストを走らせるかは [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) と [`.github/workflows/nightly.yml`](../../.github/workflows/nightly.yml) を参照してください。

## ここにテストを足すとき

1. 新しいテストが、広いコホートではなく patient profile fixture に固定されていることを確認する。
2. テスト関数に `@pytest.mark.regression` を付ける。
3. `regenerate-goldens` を最新にしたうえで `pytest -m regression -k <new_test> -q` が問題なく通ることを確認する。

コホート全体を見るテストなら、代わりに `tests/e2e/` に置いてください。

英語版: [`README.md`](README.md)。
