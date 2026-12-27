# `clinosim.dataset` — 名前付きプリセットデータセットビルダー

## 目的

`clinosim.dataset` は名前付きプリセット (`jp-100` / `us-1000` …) を
対応する `clinosim simulate` 呼び出しに変換する薄い CLI ラッパーで
す (`simulate` が canonical サブコマンド、`generate` は deprecation
alias として存続)。ユーザーが 6 つのフラグを覚える代わりに 1 つの
短いコマンドを実行すれば、そのプリセットが再現可能なリリースと
なるように存在します。

プリセットは **データセットリリースの版付き公開 API** です。新規プリ
セット追加は、国 / 人口 / seed / 日付範囲 / 出力形式の新しい公式
サポート組合せをメンテナが宣言する方法です。

## スコープ

- **In scope**: プリセット発見 (`list_presets`)、プリセットロード
  + バリデーション (`load_preset`)、`DatasetPreset` 値型、argv 変換
  (`DatasetPreset.as_simulate_args`)、`clinosim dataset list` /
  `clinosim dataset build <name>` CLI サブコマンド。
- **Out of scope**: 自前の生成能力 — ビルダーは `sys.argv` を書き
  換えてプロセス内で `clinosim.simulator.cli.main` を呼び出すことで
  `clinosim simulate` に委譲し、生成コードパスを single-source に
  保ちます。新しいシミュレーション機能追加時にこのパッケージを触る
  必要はありません。

## 公開 API

```python
from clinosim.dataset import (
    DatasetPreset,          # frozen dataclass: name / description / country /
                            #   population / seed / start / end / format
                            #   + .as_simulate_args(output) -> list[str]
    list_presets,           # (presets_dir=None) -> list[str]
    load_preset,            # (name, presets_dir=None) -> DatasetPreset
    add_dataset_subparser,  # (argparse._SubParsersAction) -> None
    dispatch_dataset,       # (argparse.Namespace) -> int (プロセス exit code)
)
```

CLI 使用:

```bash
clinosim dataset list                       # 利用可能プリセット表示
clinosim dataset build jp-100 -o ./jp-100   # プリセット 1 件をビルド
```

JP のプリセットは JP-CLINS パッケージを取得していないと停止する。
`dataset build --allow-legacy` (テストハーネス専用) は同名のフラグを
`simulate` に渡す。

`add_dataset_subparser` は
argparse ツリー構築中の `clinosim/simulator/cli.py::main` から呼び出され、
`dispatch_dataset` はユーザーが `dataset` サブコマンドを選択した
ときにメイン CLI dispatch パスから呼び出されます。

## 決定性

パッケージレベルでは該当なし。このパッケージはレコードを一切生成せ
ず、argv を書き換えて委譲するのみです。ビルド済データセットの決定性
は完全に `clinosim.simulator` (AD-16) から継承されます: あるプリセット
(固定の country + population + seed + 日付範囲 + format) は毎回
バイト同一のコホートを生成します。

## 依存

- `pyyaml` — `datasets/<name>/spec.yaml` ロード用。
- `clinosim.simulator.cli.main` (CLI 解析時の循環 import 回避のため
  `dispatch_dataset` 内部で遅延 import)。
- **`clinosim.modules.*` パッケージへの依存なし。**

## 定数と設定

- **プリセットファイル** は `<repo-root>/datasets/<name>/spec.yaml`
  に配置。各 spec は 8 つの必須キー (`load_preset` で検証) を宣言:
  `name` / `description` / `country` / `population` / `seed` /
  `start` / `end` / `format`。いずれか欠けている `spec.yaml` は
  ロード時に `ValueError`。`seed` が 0 から 4294967295 の範囲外の場合も同じ。
- **ディレクトリ名は `name` と一致必須** — `jp-100/` ディレクトリの
  `spec.yaml` が `name: jp-1000` を宣言していると設定エラーでロード
  時に例外。
- **プリセット置き場の解決** — `_presets_dir()` は
  `clinosim/dataset/presets` があればそれを、なければソースチェック
  アウトのリポジトリ直下 `datasets/` を返します。wheel のビルド時に
  pyproject の `force-include` で `datasets/` をそこへコピーするため
  (#2204)、インストールした wheel でもプリセットが見つかります。
  `list_presets` と `load_preset` はテスト用に `presets_dir` override
  を受け付けます。
- **同梱プリセット** (執筆時点): `jp-100` / `jp-1000` / `us-100` /
  `us-1000`。正式なリストと各プリセットの説明は
  [`datasets/README.md`](../../datasets/README.ja.md) 参照。

## ディレクトリ構成

```
clinosim/dataset/
  __init__.py           パッケージ全体 — DatasetPreset dataclass、
                        list_presets / load_preset /
                        add_dataset_subparser / dispatch_dataset
                        (約 190 行)
```

単一ファイルパッケージ。プリセット本体は `clinosim/` 内ではなく
repo root の `datasets/` に配置。

## テスト

```bash
pytest tests/unit -k dataset -q
```

`clinosim.dataset` を参照するテストファイルは数個。カバレッジは
プリセット YAML バリデーション (`load_preset` エラーパス) と CLI
配線 (`add_dataset_subparser` が期待するサブコマンドを期待する必須
引数で登録すること) が中心。

## オーナー

`maintainers@` — [`CONTRIBUTING.md`](../../CONTRIBUTING.ja.md) 参照。

英語版: [`README.md`](README.md)。
