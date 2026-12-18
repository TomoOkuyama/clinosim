# healthcare_system — 医療制度コンフィグ

## 目的
他のモジュールが国ごとの挙動を切り替えるために参照する、国単位のコンフィグ一式を提供する。現在その中身は、臨床実践のパラメータ 1 つ (検査オーダー頻度の倍率) だけである。このモジュールは他に依存しない設定提供専用のモジュール (葉のモジュール) である。

実装済みのローダー、ファイル構成、利用側は [`README.ja.md`](README.ja.md) にある。

## 入力
- 国コード: `"JP"` または `"US"` (`SimulatorConfig.country`)。
- 読み込むファイルは国プロファイル (`clinosim/locale/<cc>/country.yaml`) の `healthcare_system` キーが指す (JP は `japan`、US は `us`)。

## 出力
- `HealthcareSystemConfig` (`clinosim/types/config.py`)。フィールドは 2 つの Pydantic モデル。

| フィールド | 型 | 既定値 | JP | US |
|---|---|---|---|---|
| `country` | `str` | 必須 | `"JP"` | `"US"` |
| `lab_frequency_multiplier` | `float` | `1.0` | `1.3` | `0.8` |

値は `clinosim/config/japan.yaml` と `clinosim/config/us.yaml` にある。このシミュレータのモデリング上の選択であり、裏付けとなる公表値はない。

## 依存
- 他の `clinosim.modules.*` には依存しない。ファイル名を引くために国プロファイル (`clinosim/country_profile.py`) を読む。

## 内部設計

モジュールの実体は `loader.py::load_healthcare_config(country)` だけである。`country_profile(country).healthcare_system` からファイル名を決め、`clinosim/config/<name>.yaml` を `yaml.safe_load` で読み、`HealthcareSystemConfig(**data)` を返す。結果は `@lru_cache(maxsize=2)` でキャッシュされ共有されるため、呼び出し側は変更してはならない。国プロファイルがない国、または `healthcare_system` を持たない国は `KeyError`、ファイルがなければ `FileNotFoundError` になる。利用者による上書きの層はない。モデルが宣言していないキーは YAML に書いても読まれない。

## 確定仕様

### 1. `lab_frequency_multiplier`

シミュレータは `clinosim/simulator/engine.py` で `load_healthcare_config(config.country)` を呼び、モデルを `healthcare` として下流に渡す。読むのは入院の日次ループ (`clinosim/simulator/daily_loop.py`) だけで、この倍率をその日の検査頻度係数の初期値として使う。係数にはさらに重症度・退院間近・週末・後期安定の各係数 (`daily_loop.py` の `LAB_FREQ_MULT_*` 定数) が掛かり、`place_daily_lab_orders` (`clinosim/modules/order/engine.py`) に渡る。そこでは、プロトコルの検査の頻度が `daily` のとき、実効頻度は `japan_modifier * 係数` (検査ごとの `japan_modifier`、既定 `1.0`) となり、`1.0` 未満ならその日はその検査を `1 - 実効頻度` の確率で省く。`1.0` 以上でもオーダーは増えない。頻度が `every_3_days` の検査は倍率の影響を受けない。

したがって US の `0.8` は日次のモニタリング検査を間引き、JP の `1.3` は、他の係数や検査の `japan_modifier` で積が `1.0` を下回らない限り、プロトコルの基準どおりに保つ。

## 未実装

以前の草稿の仕様書は、もっと大きな国別コンフィグを列挙していた。次のものは `HealthcareSystemConfig` のフィールドでも `clinosim/config/{japan,us}.yaml` のキーでもない。

- 退院後のフォロー間隔・受診遵守率、服薬アドヒアランス、リハビリ転院率。
- 画像検査頻度の倍率、目標在院日数の倍率、再入院ペナルティ、防衛医療係数、事前承認、社会的入院率。
- 償還のパラメータ (DPC の期間別係数、MS-DRG の支払いと再入院ペナルティ) と自己負担率。
- 検診プログラムのパラメータ、療養先移行の確率、利用者が渡す部分上書き YAML。

実在する国別データは別の場所にあり、国ごとに `clinosim/locale/<cc>/` の 1 ファイルとなっている。人口プロファイルと受診行動のパラメータは `demographics.yaml`、保険の区分は `identity.yaml`、退院基準・施設退院・手術までの時間は `care_practice.yaml`、診療所の休診日は `clinic_calendar.yaml`。コード体系は国プロファイルと `clinosim/codes` で国ごとに決まり、在院日数は疾患プロトコルで決まる。

## 設計メモ
- 国別の挙動の唯一の情報源は YAML である。これらの値について、モジュール内で国を分岐するコードは書かない。
- `HealthcareSystemConfig` のキーは、それを読むコードと同時にしか追加しない。誰も読まないキー (`discharge_criteria`、`target_los_multiplier`、`*_code_system`) は削除した。
