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
- **JP 生成 (`--country JP`)** には日本の用語体系 (ICD-10 の名称、医科診療行為マスター、JP Core / JP-CLINS の FHIR パッケージ) が必要。clinosim にも PyPI パッケージにも同梱されていないため、`clinosim terminology fetch --country jp` で一度だけ取得する。無い場合、JP 実行 (`dataset build jp-100` / `jp-1000` を含む) は、このコマンドを示すエラーで終了する。US 生成に取得は不要。保存先、オフラインでの使い方、更新は[用語体系の取得と更新](terminologies.ja.md)を参照。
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
clinosim dataset build jp-100 --output ./test   # 約 1 分の smoke ビルド
```
