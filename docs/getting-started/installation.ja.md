# インストール

## ユーザーとして (推奨)

PyPI からパッケージ版をインストール:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install clinosim
clinosim --help
```

未リリースの変更を追う場合は GitHub から直接インストール:

```bash
pip install "git+https://github.com/TomoOkuyama/clinosim.git@master"
clinosim --help
```

## 開発者として (dev deps 付き editable install)

```bash
git clone https://github.com/TomoOkuyama/clinosim.git
cd clinosim
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## 要件

- Python 3.11+
- 主要依存: numpy / scipy / pydantic / pyyaml / httpx / mpmath
- **JP 生成 (`--country JP`)** には JP-CLINS FHIR パッケージ
  (`clinical-information-sharing#1.13.0` + `jpfhir-terminology#2.2606.0`)
  が必要。`fhir` CLI キャッシュ (`~/.fhir/packages/`) に導入するか、
  `CLINOSIM_JP_CLINS_PKG_DIR` で指定する。パッケージは clinosim にも PyPI
  パッケージにも同梱されていないため、`clinosim terminology fetch --country jp`
  で利用者自身が取得する (ダウンロード
  URL・バージョン・SHA256 は [JP-CLINS](../jp-clins.ja.md) 参照)。無い場合、
  JP 実行 (`dataset build jp-100` / `jp-1000` を含む) はエラー終了する。
- **オプション:**
    - ローカル LLM narrative 生成用 Ollama
    - `clinosim[parquet]` extra (pyarrow + pandas) は予約のみ: CIF の
      Parquet 出力は未実装 (設計段階) で、CIF は JSON で書き出される
    - `mkdocs serve` でこの文書サイトをローカルビルド:
      `pip install "clinosim[docs]"`

## Sanity check

データセットプリセットはパッケージに同梱されるため (元はリポジトリ直下の
`datasets/`)、`clinosim dataset` は pip インストールでもソースチェック
アウトでも使えます。

```bash
clinosim --help                                 # トップレベル CLI バナー
clinosim dataset list                           # 同梱プリセット 4 件
clinosim dataset build jp-100 --output ./test   # ~30 秒の smoke ビルド
```
