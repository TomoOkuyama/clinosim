# tests/ の規約

`clinosim` のテストスイートの基準文書。ここにあるのは規則のみで、理由は各リンク先の
後続ドキュメントにある。規則とこのファイルが食い違う場合はこのファイルが優先する。
英語版 [`README.md`](README.md) と内容を揃えて保つこと。

## ディレクトリ構成 — `clinosim/` をミラーする

`tests/` 配下のパスは `clinosim/` 配下のパスをミラーする。

| テストファイル                           | 対象                                  |
| ---------------------------------------- | ------------------------------------- |
| `tests/unit/output/test_foo.py`          | `clinosim/modules/output/foo.py`      |
| `tests/unit/simulator/test_bar.py`       | `clinosim/simulator/bar.py`           |
| `tests/integration/test_baz_chain.py`    | `clinosim/` の複数モジュールにまたがる連鎖 |

`tests/unit/` 直下に `test_*.py` は無い (Issue #4593 で直下の 583 ファイルを移した)。
**テストは、対象のコードをミラーするディレクトリに置く**。`clinosim/modules/<module>/` には
`tests/unit/modules/<module>/` (output モジュールは従来の `tests/unit/output/`)、
`simulator`・`codes`・`locale`・`types`・`eval`・`audit`・`countries`・`benchmarks`・`dataset`・`log`・
`age_bands`・`api` には `tests/unit/<package>/`、`clinosim/` 直下のモジュール (`determinism`・`seeding`・
`timeutil`・`datafiles`・`country_profile`・`fired_counters`) には `tests/unit/core/`、`scripts/` には
`tests/unit/scripts/`、仕様書や文書のガードには `tests/unit/docs/`、リポジトリ全体の検査 (モジュール境界、
コードとデータの分離、loose fields、パッケージング、リテラル走査) には `tests/unit/repo/`、複数モジュールに
またがる連鎖には `tests/integration/` を使う。`tests/unit/` 直下にファイルを追加しない。

ガード `tests/unit/docs/test_test_layout_guard.py` がこれを強制する。`tests/unit/test_*.py` 直下のファイル数と、
ローカルの `_patient`・`_stay`・`_record` ビルダーの数を現状で凍結する
(合計と内容キーは `tests/unit/layout_ratchet_baseline.json` にあり、形式は
`tests/unit/ratchet_baseline.py` の共有ラチェット形式)。直下に新しいファイルを足す、または
ローカルビルダーを新設するとテストが失敗し、使うべきディレクトリまたは fixture が表示される。
ファイルをミラー先のディレクトリへ移すことは新規追加とは数えず、削除にベースライン編集は不要である。
合計は `python -m tests.unit.layout_ratchet --write` で下げる (nightly ジョブまたはメンテナが実行し、
機能変更の中では行わない)。

## 1 つのモジュールのテストを実行する

1 つのモジュールの単体テストは `tests/unit/modules/<m>/` にあり、`python -m pytest tests/unit/modules/<m> -q -n 3`
で実行できる。一部のモジュールには旧来のディレクトリ (`drug_safety`・`observation`・`order`・`document`・
`longitudinal`・`output` の `tests/unit/<m>/`)、`tests/integration/` にも
テストがある。次の 1 コマンドで全てを実行できるので、どこに存在するかを知る必要はない。

```bash
python -m pytest tests/unit tests/integration -k <m> -q -n 3
```

`<m>` は `clinosim/modules/` 配下のモジュールディレクトリ名 (例: `drug_safety`)。`-k` はテストの
ファイル名・ディレクトリ名・クラス名・関数名に対する大文字小文字を区別しない部分一致なので、短い名前は
それを含む他のテストも選ぶ (`hai` は `hai` モジュール以外にも一致する)。また名前に含まれない
モジュールのテストは選ばれない。必要に応じて `-k "<m> or <関連語>"` で組み合わせる。ツリー全体の収集には
最初のテストが走るまでに約 16 秒かかる。省くには、そのモジュールに存在するディレクトリだけ
(`ls -d tests/unit/<m> tests/unit/modules/<m>` で確認) を `python -m pytest` に渡す。

14 コアの Mac で `-n 3` (スレッド変数は 1) として測定した値:

| モジュール | コマンド | テスト数 | 実時間 |
| --- | --- | --- | --- |
| `immunization` | `python -m pytest tests/unit/modules/immunization -q -n 3` | 306 | 3.2 秒 |
| `drug_safety` | `python -m pytest tests/unit/modules/drug_safety tests/unit/drug_safety -q -n 3` | 549 | 3.9 秒 |

ディレクトリのみの形式は速いが、integration のテストを含まない。プルリクエストを出す前には
完全なコマンドを実行すること。CI は変わらず全ディレクトリを実行する。

## レコード不変条件 — `tests/invariants/`

「自分の規則はすべての患者で成り立つ」を書く場所 (Issue #3983)。系統ごとのモジュール (`temporal.py`、`medication.py`、`labs.py`) が 1 件の構造 CIF レコード (`cif.py::RecordView`) に対する純粋な検査を持ち、規則 id で `registry.py` に登録する。`run.py` は `tests/refactor_corpus/` の強制シナリオコーパスと US・JP のコホートを生成し、`<source>/<rule>` ごとの違反数を縮小専用のベースライン `baseline.json` と比べる (増えれば失敗、減れば通過)。各部分の実行場所:

| 部分 | コマンド | 段階 |
| ---- | -------- | ---- |
| 手組みレコードでの検査とベースラインの処理 | `pytest tests/unit/invariants` | 単体テスト (すべての PR、約 2 秒) |
| 許容表のモデルとローダー | `pytest tests/unit/modules/encounter/test_temporal_allowances_3983.py` | 単体テスト |
| コーパスとコホートに対するすべての不変条件 | `pytest tests/invariants` (または例も表示する `python -m tests.invariants --examples 3`) | 夜間 (`nightly.yml`、約 70 秒) |
| 手組みの FHIR リソースでの FHIR アダプタとレポート規則 | `pytest tests/unit/invariants/test_fhir_record_invariants_4043.py` | 単体テスト |

不変条件の追加: 新しいモジュール `tests/invariants/rules/<rule>.py` に `check(view) -> Iterable[Violation]` を書き、そこで `register_invariant(Invariant(rule, description, check))` により登録する。モジュールはパッケージの import 時に自動で見つかるため、共有ファイル (`__init__.py`、`baseline.json`) は編集せず、規則を追加する並行 pull request が衝突しない。それを破るレコードで単体テストを書く。`baseline.json` は 0 でない合計だけを保持し、載っていない規則は 0 として読むので、違反のない規則はベースラインの変更が要らない。すでに違反がある規則は `python -m tests.invariants --write --enter <rule>` で入れる (既存の件数は下がる方向にしか動かない)。受診の終了後に記録されて正当な項目種別は、理由とともに `clinosim/modules/encounter/reference_data/rules/temporal_allowances.yaml` に書く。`CLINOSIM_INVARIANTS_OUTPUT=DIR` を設定すると、`pytest tests/invariants` は `--out DIR` で生成済みの出力を再利用する。

両方の層 (Issue #4043): コホートは CIF と FHIR R4 で生成し (コーパスは常に両方を書く)、すべての規則を CIF レコード (ソース `<source>`) と FHIR エクスポート (ソース `fhir_<source>`) に 1 回ずつ適用する。`fhir.py` は FHIR NDJSON から Patient ごとに 1 件のレコードの形を、FHIR が記述している内容から組み立てる: 各 Encounter 自身の `period` (ED ブリッジと入院 Encounter は 2 つの窓)、各リソース自身の Encounter 参照、id には構造キーの識別子。規則は `RecordView` に対して 1 回だけ書く。FHIR だけが記述する部分 (`observations`、`reports`) はあるときに読み、CIF レコードのレポートは `RecordView.reports` が導く (`reports.py`: レポートより前に依頼、レポートより前に結果、結果より前に検体、レポートごとに 1 つの Encounter)。`fhir_<source>` にだけある違反は出力層の欠陥である。単体テストは `fhir.py::sample_resources` (ED 経由の入院のきれいな滞在) から FHIR リソースを作り、1 つの項目を変える。

## CIF 形状ガード — `tests/unit/output/test_cif_schema_shape_4596.py`

`CIFMetadata` または `CIFPatientRecord` (`clinosim/types/output.py`) のトップレベルのフィールドを追加・削除・改名するプルリクエストは、`CIF_SCHEMA_VERSION` について判断するまでこのガードで失敗する。バージョンごとのフィールド集合はデータとして `tests/unit/output/cif_shape_table_4596.yaml` に記録されている。フィールドの追加は表に 1 行足すだけでバージョンは上げない。削除・改名は (旧バージョンの読み手がファイルを誤読するため) バージョンを上げ、表に新しい項目を足す。どちらかを `CHANGELOG.md` に書く。規則は `clinosim/modules/output/SPEC.md` の「CIF schema version」にある。`cif/metadata.json` を読むコードはすべて、`cif_schema_version` が無いデータセットと、未知のキーがあるデータセットで動き続けなければならない (`tests/unit/output/test_cif_metadata_readers_tolerance_4596.py`)。

## マーカー方針 — パスが正

現状の pytest マーカー (`unit` 約 745 件、`integration` 約 221 件) は飾りである。CI はマーカーではなく
ディレクトリ (`tests/unit/**` → unit など) で選択する。モジュールごとの
`pytestmark = pytest.mark.unit` の定型句は追加しない (ディレクトリが同じ事実を表す)。
マーカーはパスで表せない横断的な選択にだけ使う。

## マーカーの語彙

`pyproject.toml [tool.pytest.ini_options] markers` で宣言する。

| マーカー      | 意味                                                               |
| ------------- | ------------------------------------------------------------------ |
| `unit`        | 高速、fixture 以外のファイルシステムを使わない                     |
| `integration` | 複数モジュールの連鎖、tmp ファイルシステムを使ってよい             |
| `e2e`         | シミュレーション全体の実行、低速                                   |
| `regression`  | AD-66 α-min narrative regression スイート (opt-in)                 |
| `serial`      | 共有ファイルシステム/グローバル状態を変更する — xdist は単一ワーカーで実行 |

`slow` はマーカーではない。シャーディングはマーカーではなく `.test_durations` による実行時間ベースで行う。
PR の CI は unit と integration のスイートを、`scripts/ci_split_by_file.py` でテストファイル単位の
シャードに分割する (ファイルの重みは `.test_durations` 内のそのテスト群の実行時間の合計で、
ファイルは長い順に最も負荷の小さいシャードへ詰める)。`pytest.mark.slow` は追加しない。

同じファイルに `unit` と `integration` のマーカーを混在させない。integration のケースは
`tests/integration/` に置く。

## Fixture 方針

- **患者 fixture**: 新しいテストで `PatientProfile` を作るには、標準の `patient_factory` fixture
  (`tests/conftest.py`、Issue #567 で追加) を使う。`tests/fixtures/patient_profiles/` の 6 つの YAML
  プロファイルには `load_patient_profile(profile_id)` を使う (ローダーは現在 `tests/regression/` に限定、
  unit からの利用は Issue #567 の後続対応待ち)。新しいローカルの `_patient()`・`_stay()`・`_record()` ヘルパーを
  追加してはならない (上記のレイアウトガードが新規追加を失敗させる)。既存の重複は後続 PR で移行する。
- **stay / record fixture** (Issue #4591): `stay_factory` (`tests/factories/stays.py` の `build_stay`) は強制 stay
  (`run_forced`) を実行して `CIFPatientRecord` を返す (`count > 1` ならリスト)。`record_factory`
  (`tests/factories/records.py` の `build_record`) は最小の `CIFPatientRecord` を返す。ヘルパー名は `build_*` とし、
  `_stay` / `_record` / `_patient` にしない (レイアウトガードがこの名前を数える)。**経路は seed を選ぶのでなく強制して
  到達する**: 3 日目の出血・死亡・深部静脈血栓が必要なテストは、それを
  (`complications={"gi_bleeding": 3}`、`death_day=4`、`alive_through_day=3`、`hai={...}`) で宣言し、
  到達を示す fired-counter のパス (`expect=["..."]`) も書く。ファクトリは発火しなかったパスを名指して失敗し、
  seed を走査しないので、乱数列を動かす後続 PR で経路が黙って消えることはない。`death_day` と
  `alive_through_day` は `ForcedScenario` のテスト専用フィールドで、母集団実行は設定しない。分布を検証するテスト
  でない限り既定 seed のままにする。
- **Bundle-context**: `BundleContext` が必要な integration テストでは、`tests/integration/_sr_helpers.py` の
  共有ビルダーを使う。
- **国/ロケール**: 既定は US (`AGENTS.md § Country / locale convention` に従う)。JP 固有の fixture は
  `is_jp(country)` で分岐し、コホート生成には環境変数 `CLINOSIM_JP_CLINS_PKG_DIR` が必要。
  パッケージを読む unit テスト (変数が無いと skip) は `.github/workflows/jp-clins-lab-compliance-gate.yml` の
  最終ステップに列挙し、pin したパッケージで実行する。unit ジョブは変数を設定しない。

## 数値許容誤差

`abs(x - y) < eps` より `pytest.approx(value, abs=…)` を優先する。複数のテストが同じ不変条件
(例: 「分布の合計は 1」) を検証する場合は、ファイル間で**同じ**許容誤差を使う。合計 1 の既定の絶対
許容誤差は `1e-9` で、正当な理由なしに緩めない。

後続 (Issue #567 関連): `tests/_numerics.py` が `assert_sums_to_one(seq, atol=1e-9)` と
`assert_close(a, b, rel_tol=1e-9)` を公開する予定。入ったらそちらへ移行する。

## アサーションメッセージ

`assert x, "msg"` は、失敗した行だけでは何の不変条件か分からない場合にだけ付ける。自明なアサーション
(`assert result == expected`) にはメッセージを付けない (pytest が十分な差分を出す)。

## `.test_durations` の更新

リポジトリ直下の実行時間ファイルが PR CI のシャード分割を決める (`scripts/ci_split_by_file.py` が
テストファイルごとに合計する)。nightly ワークフロー (`.github/workflows/nightly.yml`) が `ci.yml` と
同じ構成でシャードごとに測定し、更新用の PR を作成 (または更新) する。この PR は `GITHUB_TOKEN` で
作られるため、その `pull_request` の実行 (`ci.yml`、`dco.yml`) は承認待ちになる。nightly ジョブが
これらを承認し (トークンに承認権限がない場合は、承認の代わりにブランチ上で両ワークフローを起動し)、
auto-merge を設定する。チェックが通ればメンテナの作業なしに更新が入る。
エントリのない新しいテストファイルは、次の nightly 実行まで平均的なファイルの重みで扱われるので、
PR 自身がこのファイルを更新する必要はない。

## 関連バックログ

- **レイアウト整理** (トップレベル → ミラー): Issue #567
- **`patient_factory` fixture**: `tests/conftest.py` に追加済み (Issue #567)
- **`_patient()` ヘルパーの移行** (既存の別々の複製 → 標準 fixture): Issue #567 後続
- **unit での `load_patient_profile(profile_id)` 公開** (現在は `tests/regression/` に限定): Issue #567 後続
- **数値許容誤差ヘルパーモジュール**: Issue #567 後続
- **マーカー強制 `conftest.py`** (パスから自動付与): Issue #567 後続

後続のいずれかが入ったら、上の該当節を更新する。
