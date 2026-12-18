# `tests/e2e/` — エンドツーエンドのシミュレーション統合テスト

代表的なコホートでシミュレーション全体を走らせ、集計結果を確認する pytest の opt-in 階層です (`pytest -m e2e`)。人口を使う実行 (`run_beta`)、seed 42 の構造 golden (`run_alpha`)、forced scenario、US の実行、JP の住民識別子パイプラインを対象にします。

## ここに置くもの

- **コホート全体のシミュレーション**: 小さくても完結したコホート (通常 p=10〜100) で `run_beta(...)` や `run_forced(...)` (`clinosim simulate` が実行するもの) を呼ぶテスト。
- **コホート横断の不変条件**: 集計分布、国による違い (US と JP の在院日数・氏名・コード体系)。
- **出力の形**: そのコホートに対して書かれる CIF・CSV・FHIR ファイル。
- **alpha と beta の engine の不変条件**: seed 42 の構造 golden と、人口を使う実行。

## ここに置かないもの (`tests/regression/` に置く)

- AD-66 の patient profile golden snapshot (profile ごとの narrative と構造のバイト単位の一致)。
- `tests/fixtures/patient_profiles/*.yaml` の 1 つに固定したテスト。

## 実行される場所

- **すべての PR** (`.github/workflows/ci.yml` の `fast-tests` ジョブ): `test_alpha_golden.py` と `test_identity_jp.py` (ローカルで合わせて約 1 分)。
- **ナイトリー** (`.github/workflows/nightly.yml` の `e2e-slow` ジョブ): `test_forced_scenario.py` (ローカルで約 3.5 分)、`test_us_mode.py` (約 6 分)、`test_beta.py` (約 7.5 分)。

新しい e2e ファイルは 2 つの一覧のどちらかに入れます。約 1 分で終わるなら PR のジョブ、そうでなければナイトリーのジョブです。

2 つのディレクトリを分けているのは、pytest マーカー (`e2e` と `regression`) が別々の CI パイプラインに対応するためです。比較表は [`../regression/README.ja.md`](../regression/README.ja.md) にあります。

## ここにテストを足すとき

1. 新しいテストが、profile ごとの golden 確認だけでなく、シミュレーションのパイプライン全体に触れることを確認する。
2. テスト関数に `@pytest.mark.e2e` を付ける。
3. コホートの大きさは控えめに (通常 p ≤ 100)。e2e は CI の中で最も遅い階層です。
4. コミット済みの golden とバイト単位で比較するテストなら、template を意図して変えたあとに誰でも更新できるよう、fixture を再生成する CLI のコマンドをテストの docstring に書く。

英語版: [`README.md`](README.md)。
