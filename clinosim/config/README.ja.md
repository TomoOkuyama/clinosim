# `clinosim.config` — 実行時設定 YAML

## 目的

`clinosim.config` は **YAML のみの Python パッケージ** です:
`__init__.py` は空で、ディレクトリの存在意義は import 隣接の安定した
パスに一連の実行時設定ファイルを配置することにあります。YAML は
病院キャパシティ・運用、国別デフォルト (US / JP)、LLM プロバイダ設定
を記述し、`clinosim.simulator` が起動時に読み込みます。

これらのファイルは `clinosim` Python パッケージ内部に同梱されるため、
インストール済 wheel からは `importlib.resources` で (またはソース
ツリーからは文字列パスで) データファイルパスを別途用意することなく
アクセス可能です。

## スコープ

- **In scope**: 病院設定 YAML、国別デフォルト YAML (`us.yaml` /
  `japan.yaml`)、LLM サービス YAML (base + プロバイダ別 override)。
- **Out of scope**: 参照臨床データ (`clinosim/modules/*/reference_data/`)、
  locale 固有データ (`clinosim/locale/`)、ユーザー作成データセット
  プリセット (repo-root `datasets/`)、リリース成果物設定
  (`pyproject.toml`)。

## 公開 API

Python API はありません。`__init__.py` は意図的に空。consumer は
それぞれのローダーで YAML を読みます:

- `hospital_*.yaml` — `clinosim.simulator._setup._load_hospital_ops`
  (`--hospital-config` の明示パス) または
  `clinosim.modules.facility.hospital_state.load_hospital_operations`
  (既定の `hospital_operations.yaml`)。いずれも読み込み時に
  `clinosim.modules.facility.hospital_config.HospitalConfig` を
  `load_validated_yaml` 経由で検証 (どの階層でも未知のキーは不可。
  エラーはファイル名を示す)。
- `japan.yaml` / `us.yaml` —
  `clinosim.modules.healthcare_system.loader.load_healthcare_config`
  → `clinosim.types.config.HealthcareSystemConfig`。
- `llm_service*.yaml` — `clinosim.simulator.cli_narrate` (または
  `--llm-config` の明示パス)。
- `determinism.yaml` — `clinosim.determinism`。
- `fhir_load.yaml` — `clinosim.simulator.fhir_load` (`clinosim load`)。
- `pediatric_cutoff.yaml` — `clinosim.age_bands.pediatric_upper_age_years`。

## 決定性

該当なし — 本パッケージは静的データを同梱するのみで実行時ロジックを
持ちません。YAML は consumer が遅延的にロードします。あるファイルの
バイト内容はロードのたびに同じインメモリ dict を生成します
(プロジェクトが用いる safe-loader サブセットについては YAML ライブ
ラリの決定性が保証されます)。

## 依存

パッケージレベルではなし。consumer 側で `pyyaml` を用意します。

## 定数と設定

### `hospital_operations.yaml` — デフォルト 50 床コミュニティ病院

検査・画像・処置の患者待ち時間を決めるリソースキャパシティ・スタッ
フ配置・日次パターンを定義。別の病院形状をシミュレートしたい場合は
コピーして調整。

主要トップレベルキー:

| キー | 目的 | 例 |
| --- | --- | --- |
| `recommended_population` | 国別のデフォルト catchment 人口 (`US` / `JP` / `default`) | `US: 40000`, `JP: 10000`, `default: 40000` |
| `imaging.wado_base_url` | 画像 Endpoint emit 用 WADO base URL | `https://wado.clinosim.example/dicomweb` |
| `available_departments` | この病院に存在する診療科 | `internal_medicine`, `cardiology`, … |
| `department_rollup` | 細分専門 → 存在する診療科へのマッピング | (ファイル参照) |
| `wards` / `ward_capacity` | 病棟定義と病棟別ベッド数 | (ファイル参照) |
| `resource_capacity` | 分析装置 / スキャナ / OR / ED / 入院ベッド | `inpatient_beds: 50`, `ed_beds: 8` |
| `staffing` | 看護師 / 医師 / 薬剤師人員 | (ファイル参照) |
| `base_processing_time` / `reporting_time` | 発注ごとの base 分と画像読影の報告分 | `lab_routine: 55` |
| `delay_limits` | resource 別の較正済み TAT 上限 (出典付きベンチマーク、Issue #3287) | `lab: {max_load_factor: 1.5, max_delay_minutes: {stat: 60, routine: 120}}` |

### `hospital_small.yaml` / `hospital_large.yaml`

代替病院サイズ:

- `hospital_small.yaml` — 入院ベッド付き **10 床クリニック**、推奨
  catchment `12000`。外来中心 + たまに短期入院というシミュレーション
  向き。
- `hospital_large.yaml` — **200 床地域病院**、ED 20 床、推奨
  catchment `50000`。フルサービス
  教育・地域基幹形状。

いずれも `hospital_operations.yaml` と同じスキーマ。生成時に
`clinosim simulate --hospital-config <path>` で選択。

### 病院ファイルの読み方

3 つの `hospital_*.yaml` は同じ構造です。各ファイルの冒頭ヘッダがファイルの概要を説明し、キーの意味はここで一度だけ説明します。ファイルはテキスト編集のみで、読み込み時に検証されるため、未知のキーや病床数の不整合があると実行が止まります。

| キー | 意味 |
|---|---|
| `hospital_scale` | 病院規模のラベル (small / medium / large)。職員名簿の規模を決めます。 |
| `recommended_population` | 病院が担当する診療圏の人口。既定の人口サイズ。数値、または国別 (`US`, `JP`, `default`)。 |
| `imaging.wado_base_url` | 画像サーバのダミー URL。生成される画像 Endpoint に書かれます。 |
| `available_departments` | 存在する診療科。 |
| `departments_without_physicians` | 医師を持たない部門 (栄養士・ソーシャルワーカー・放射線科・健診センター)。 |
| `department_rollup` | 独自の診療科がない専門領域を、担当する診療科へ対応付けます。 |
| `wards` / `ward_capacity` | 診療科ごとの病棟 ID (`ER`・`OPD*` は病床のない外来エリア) と病棟ごとの病床数。合計は `inpatient_beds + perinatal_beds` に一致する必要があります。 |
| `resource_capacity` | 検査機器・CT/MRI・X 線室・超音波室・手術室・救急ベッド・入院ベッド・周産期 (産科と新生児) ベッドの数。0 はその設備がないことを表します。 |
| `staffing` | 日勤 (8-16 時)・準夜 (16-24 時)・夜勤 (0-8 時) ごとの職種別の充足率 (0.0-1.0)。`weekend_modifier` は土日の倍率。 |
| `daily_patterns` | 予測できる混雑時間帯 (時間帯および/または曜日、0 = 月曜) と、資源の待ち行列に加わる負荷。 |
| `base_processing_time` | 待ちなし・人員充足時に 1 件を処理する分数 (緊急 `stat`・通常 `routine`)。 |
| `delay_limits` | 夜間の混雑で非現実的な待ち時間にならないよう、資源ごとの所要時間に上限を設けます。公表されている検査室ベンチマークで較正 (出典はファイル内)。 |
| `reporting_time` | 放射線科医が画像を読影・報告するまでの分数。 |
| `perinatal_wards` | 分娩経路が入院させる産科病棟と新生児室。 |

### `japan.yaml` / `us.yaml`

国別デフォルト overriding。それぞれ `country: "JP" | "US"` と国別の
臨床実践ノブを宣言:

- `lab_frequency_multiplier` (JP: 1.3、US: 0.8) — 国の実践パターンに
  合わせた per-day 検査オーダー率スケーリング。

### `llm_service.yaml` とプロバイダ override

- `llm_service.yaml` — デフォルト LLM 設定。
- `llm_service.bedrock.yaml` — AWS Bedrock プロバイダ。
- `llm_service.sakura.yaml` — さくらインターネット GPU プロバイダ
  ([`docs/sakura_gpu_setup.md`](../../docs/sakura_gpu_setup.ja.md) 参照)。

LLM サービスがこれらのファイルを消費してプロバイダを切り替える方法は
[`clinosim/modules/llm_service/README.ja.md`](../modules/llm_service/README.ja.md)
参照。

## ディレクトリ構成

```
clinosim/config/
  __init__.py                   (意図的に空)
  determinism.yaml              超越関数精度 (mpmath prec) と RNG proxy
                                の設定 (詳細は clinosim/determinism.py)
  fhir_load.yaml                `clinosim load` の設定 (ロード順・バッチサイズ・再試行)
  pediatric_cutoff.yaml         小児の上限年齢の唯一の値 (18 歳)
  hospital_operations.yaml      デフォルト 50 床コミュニティ病院
  hospital_small.yaml           10 床クリニック
  hospital_large.yaml           200 床地域病院
  japan.yaml                    JP 国別デフォルト
  us.yaml                       US 国別デフォルト
  llm_service.yaml              デフォルト LLM 設定 (Ollama)
  llm_service.bedrock.yaml      AWS Bedrock プロバイダ
  llm_service.sakura.yaml       さくらインターネット GPU プロバイダ
```

## テスト

`tests/unit/modules/facility/test_hospital_config_completeness.py` が同梱の全
`hospital_*.yaml` の完全性・自己整合性を検査します。その他の YAML は
シミュレーションを走らせる全テストで間接的に走行します:
`hospital_*.yaml` はロード時に `validate_hospital_ops` で検査され、
国別 YAML は `HealthcareSystemConfig` にパースされます。壊れた YAML は
それらのテストが即座に失敗します。

## オーナー

`maintainers@` — [`CONTRIBUTING.md`](../../CONTRIBUTING.ja.md) 参照。

英語版: [`README.md`](README.md)。
