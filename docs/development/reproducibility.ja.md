# 再現性

clinosim は **同じバージョンと同じオプションから同じデータ** を出力することを保証します。
clinosim のバージョンと `(seed, config, country, start, end, population)`
タプルが同じなら **byte-identical 出力** です。別のバージョン (PATCH リリースを含む) は
別のデータを出力することがあります ([バージョニング](../getting-started/versioning.ja.md))。壁時計 / git 依存メタデータ (`fhir_r4/manifest.json` /
`fhir_r4/_generator_metadata.json` / `cif/metadata.json` /
narrative-pass `manifest.json`) は差分あり想定、
それ以外は完全一致でなければなりません。

## いつでも検証

```bash
bash scripts/reproduce.sh
```

スクリプトは locale ごと (デフォルト US + JP。JP は `--allow-legacy`
付きなので JP-CLINS パッケージが無くても動く。nightly はパッケージを
取得するので、そこでは JP もリリースと同じコードパスで走る) に
`clinosim simulate --format fhir` を 2 つの分離した temp ディレクト
リへ 2 回実行、各 NDJSON + CIF JSON を sha256 化し、hash リストを
diff します。exit 0 = byte-identical、exit 1 = 決定性回帰 (該当
ファイル名が出力)。

## 環境変数 override

| 変数 | デフォルト |
| --- | --- |
| `CLINOSIM_REPRO_COUNTRIES` | `US JP` |
| `CLINOSIM_REPRO_POPULATION` | `50` |
| `CLINOSIM_REPRO_SEED` | `42` |
| `CLINOSIM_REPRO_START` | `2026-01-01` |
| `CLINOSIM_REPRO_END` | `2026-03-31` |
| `CLINOSIM_REPRO_KEEP_OUTPUT` | (未設定) — 成功時 temp dir を残すなら設定 |

## CI 強制

- master への全 push と全 PR で、
  [`.github/workflows/ci.yml`](https://github.com/TomoOkuyama/clinosim/blob/master/.github/workflows/ci.yml)
  の integration ジョブ内で
  [`tests/integration/test_full_reproducibility.py`](https://github.com/TomoOkuyama/clinosim/blob/master/tests/integration/test_full_reproducibility.py)
  が `scripts/reproduce.sh` を実行。決定性回帰があればコードがランド
  する前に merge gate を trip。
- [`.github/workflows/nightly.yml`](https://github.com/TomoOkuyama/clinosim/blob/master/.github/workflows/nightly.yml)
  の専用 `reproducibility` ジョブが毎日 (およびリリース切り出し前など
  `workflow_dispatch` で) スクリプトを実行。

## 基礎となる不変条件

AD-16 ([設計原則](../architecture/design-principles.ja.md)) より:

- 各モジュールは master seed から sub-seed を派生; `random.random()`
  やグローバル RNG state 禁止。
- `--seed` は全コマンドで `[0, 4294967295]` (`0` から `2**32 - 1`) の整数、dataset manifest の `seed` も同じ範囲。派生 sub-seed は seed を `[0, 2**32)` に畳み込むため、`2**32` の倍数だけ異なる 2 つの seed は派生ストリームを共有してしまう。範囲外の値は usage error。
- 決定性とは、同じオプション (シード・人口・日付・国・各種ノブ) なら
  どのマシンでも出力がバイト一致することである (AD-74。AD-59 の
  per-order lab RNG 分離は廃止)。コード・YAML・オプションの
  変更で他の患者のデータが変わってよい。その PR にどの出力がなぜ
  動いたかを書く。リファクタリングのみの変更はバイト差分 0 を示す。
- seeded code path を触る全 commit は merge 前に
  `bash scripts/reproduce.sh` で検証必須。これは同じオプションが同じバイト列を返すことを確かめるもので、他の出力が変わらないことは求めない。

## クロスプラットフォーム byte-identity

上記不変条件は **同じ CPU アーキテクチャ内** の byte-identity を保証する
(Mac ARM 2 runs 同一、x86 Linux 2 runs 同一)。**アーキテクチャ跨ぎ** の
identity には追加保証が必要 — sampling アルゴリズム内部の transcendental
関数が全プラットフォームで同一に丸められること。`numpy.random.Generator.beta`
/ `.normal` / `.exponential` は `libm` の `log` / `exp` / `pow` / `cos` を
経由し、IEEE 754 は基本演算 + `sqrt` に対してのみ正しい丸めを保証する
— transcendental は対象外。Apple Silicon と glibc の `libm` は末尾数 ULP
で異なり、この 1 ULP shift が numpy RNG cursor を全下流サンプリングで
ずらす。

clinosim は `clinosim.determinism` を提供 — 前述 3 variate の
bit-identical drop-in で、以下 2 primitive のみに依存する:

- `rng.random()` (numpy PCG64 の整数演算)
- `mpmath.{log, exp, cos}` at 128-bit precision (pure Python 整数演算)

小さな proxy が simulator entry で `np.random.default_rng(seed)` を wrap
し、下流 call site は `rng.beta(...)` API のまま。**user 操作不要** —
module は default で有効。

Mac ARM (macOS 26、Python 3.12.7、numpy 2.5.1、mpmath 1.3.0) vs H100
x86 Ubuntu (Python 3.12.3、numpy 2.5.2、mpmath 1.4.1) で再生成検証: US
p=100 s=42 → 24/24 file 一致、US p=500 s=42 → 25/25 file 一致。

## 決定性が壊れたとき

`scripts/reproduce.sh` が回帰を報告したら:

1. diff を読む — 該当ファイル名と `+/-` sha256 行が出力される。
2. 2 つの temp 出力を直接 diff して実コンテンツ差を確認
   (`export CLINOSIM_REPRO_KEEP_OUTPUT=1` して再実行)。
3. 最頻の原因は Python 組み込み `hash()` の文字列適用
   (`PYTHONHASHSEED` によるソルト) — `hashlib.sha256(...).hexdigest()`
   に置換。

新しいコードの決定性ルールは
[決定性と RNG の仕様](../design-guides/determinism-and-rng-spec.md) にあります。
