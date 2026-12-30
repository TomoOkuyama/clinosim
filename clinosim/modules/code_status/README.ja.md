# `clinosim.modules.code_status` — 蘇生方針 (コードステータス) 付与

## 概要

重篤な encounter に対し 4 段階の蘇生方針 tier
(Full Code / DNR / DNR + DNI / Comfort care) を **encounter 単位で決定的に**
サンプリングし、`CIFPatientRecord.code_status` (SNOMED code の文字列、
非該当時は空文字列) として書き込む AD-55 Base (always-on) モジュール。
下流の FHIR + CSV adapter が同 field を読み、survey カテゴリの
`Observation` と `code_status.csv` を出力する。

## Scope

- **In scope**: 国別 (context × 年齢帯) の weight テーブルから 1 tier を
  サンプリング。encounter 単位のサブ RNG を用い、主シミュレーション乱数列は
  乱さない (AD-16)。
- **付与ゲート** (`enricher._qualifies`):
  - `encounter_type == "inpatient"` → 常に付与。
  - `encounter_type == "emergency"` → `deceased` または `icu_transferred`
    のときのみ付与 (実 EHR では多くの ED encounter で明示的な
    code-status 記録がないことを反映)。
  - それ以外の encounter → 付与なし (`code_status = ""`)。
- **context 決定**: 死亡 → `terminal`、ICU 転棟あり → `icu`、それ以外 →
  `routine`。年齢帯が高く重症 context ほど DNR / Comfort に偏る。
- **気道の意思決定**: enricher は入院経過の後に動くため、
  日次ループが先に「患者が挿管を拒否しているか」を決める。
  `sample_airway_declined(age, country, rng)` は入院の RNG からの 1 回の抽選で、
  最初の気道処置の判断時に行い結果を run に保持する (`_Run.airway_decided`)
  ので、再度尋ねても同じ答えになる。確率
  (`airway_declined_probability(age, country)`) は
  `declines_intubation` が付いた tier (`dnr_dni` と `comfort`) の ICU 文脈
  重みの割合。拒否した患者は気道閾値を越えても挿管されず
  (`CIFPatientRecord.sample_airway_declined`)、enricher は拒否 tier のみから抽選する
  (`airway="declined"`)。挿管のあった入院は拒否 tier 以外のみから抽選する
  (`airway="intubated"`)。いずれも抽選は 1 回のままで、どちらでもない入院は
  従来どおり。DNAR 患者の挿管の手技記録には、蘇生方針と、人工呼吸が期間を
  区切った試み (タイムリミテッド・トライアル) であることを記載する。
- **Out of scope**: DNR による治療計画の変化 (該当時は
  [`clinosim.modules.clinical_course`](../clinical_course/README.ja.md))、
  FHIR `Consent` serialization や multi-slot な事前指示書ドキュメント
  ([`clinosim.modules.output`](../output/README.ja.md))。

## Public API

`__init__.py` は意図的に空。呼び出し側は engine + enricher から直接 import する:

```python
from clinosim.modules.code_status.engine import (
    assign_code_status,   # (age, context, country, rng, *, airway="") -> SNOMED code str
    assign_tier,          # 同上、tier dict (key, snomed, en, ja, declines_intubation) を返す
    sample_airway_declined,      # (age, country, rng) -> bool
    load_reference,       # -> {observable_snomed, age_bands, tiers}
    load_rates,           # (country) -> {context: {age_band: [w_full, w_dnr, w_dnr_dni, w_comfort]}}
)
from clinosim.modules.code_status.enricher import enrich_code_status
```

`assign_code_status` は与えられた `rng` に対し決定的。enricher は下記の
ゲート + サブ seed 導出でこれをラップする。

## 決定論

- サブ seed オフセット `0x4353` (`"CS"`)。
  [`clinosim/seeding.py`](../../seeding.py) の
  `ENRICHER_SEED_OFFSETS["code_status"]` に登録済み。
- encounter 単位 RNG: `derive_sub_seed(master_seed, offset, encounter_id)`。
  同 encounter は常に同一 tier をサンプリングし、患者主 RNG 列を消費しない。

## 依存

- `clinosim.modules._shared` — `normalize_probabilities` (weight 正規化、`fallback="raise"`)、
  `get_attr_or_key` / `set_attr_or_key` (enricher で dict / dataclass
  両対応アクセス)。
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`。
- `clinosim.codes` — `code_exists` (load 時に全 SNOMED コードの登録を検証)。
  出力する `Observation.code` および `valueCodeableConcept` の表示 lookup は
  FHIR builder (間接) が行う。
- `clinosim.countries` — `load_optional_country_yaml` (国別レートファイル)。
- 他の `clinosim.modules.*` には依存しない。

## 定数と設定

- reference YAML は `engine.py` の model `_CodeStatusConfig`
  (`load_reference`) で検証される。不正な `code_status.yaml` は load 時に
  例外となる。
- [`reference_data/code_status.yaml`](reference_data/code_status.yaml)
  — country-neutral。以下を定義:
  - `observable_snomed: "304251008"` — SNOMED CT observable
    「Resuscitation status」。
  - `age_bands: ["0-49", "50-69", "70-84", "85-120"]`。
  - 4 つの `tiers` (`{key, snomed, en, ja, declines_intubation}`、`dnr_dni` と `comfort` は `declines_intubation: true`):
    - `full_code` — 304252001 (「蘇生処置を行う」)
    - `dnr` — 304253006 (「蘇生処置を行わない」/ DNAR)
    - `dnr_dni` — **同じく 304253006**。SNOMED CT International には
      DNR + DNI 組合せに対する独立 active concept が存在しないため、
      tier ラベル側で DNI を区別しコードは共用する。
    - `comfort` — **同じく 304253006**。緩和ケア方針は蘇生
      しない方針であり、103735009 は処置の概念で蘇生方針の
      値ではない。
  - observable + 蘇生関連コードは 2026-06-22 に `tx.fhir.org` の $lookup
    で active を確認済み (詳細手順は YAML 冒頭コメント)。
- [`clinosim/locale/us/code_status_rates.yaml`](../../locale/us/code_status_rates.yaml)
  および
  [`clinosim/locale/jp/code_status_rates.yaml`](../../locale/jp/code_status_rates.yaml)
  — 国別 `weights[context][age_band] = [full, dnr, dnr_dni, comfort]`。
  合計 1 になる確率分布。`load_rates` は unsupported country に対して
  `{}` を返すため、新規国が黙って US レートを継承することはない
  。このとき
  `assign_code_status` は乱数を引かずに `""` (code status なし) を返す。

## ディレクトリ構造

```
clinosim/modules/code_status/
  __init__.py                   空 (Public API 節参照)
  engine.py                     load_reference / load_rates / assign_code_status
  enricher.py                   POST_RECORDS enrichment (ゲート + サブ RNG)
  reference_data/
    code_status.yaml            country-neutral observable + tiers + 年齢帯
```

**`audit.py` は存在しない** — `ModuleAuditSpec` は現時点で登録していない。
検証は下記 unit + integration test で担保する。

## Enricher 配線

[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) の
`register_builtin_enrichers` で登録:

- `name="code_status"`, `stage=POST_RECORDS`, `order=50`,
  `enabled=lambda c: True`。
- 実行順は `family_history` (order 40) の後、JP 限定の
  `care_level` (order 60) の前。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| CSV adapter | [`clinosim/modules/output/csv_adapter.py`](../output/csv_adapter.py) (`convert_cif_to_csv`) | `record["code_status"]` から `code_status.csv` を書き出し。 |
| FHIR `Observation` builder | [`clinosim/modules/output/fhir_r4/conditions/code_status.py`](../output/fhir_r4/conditions/code_status.py) (`_bb_code_status`) | survey カテゴリの `Observation`、id は encounter id から導出した opaque な `codestatus-<hash>` (identifier に元 key を保持)、`code` = observable 304251008、`valueCodeableConcept` = tier SNOMED、`effectiveDateTime` = 入院日時。JP encounter は追加で `meta.profile = JP_Observation_Common` を付与。 |
| US の事前指示 (Issue #4834) | [`clinosim/modules/output/fhir_r4/conditions/advance_directive.py`](../output/fhir_r4/conditions/advance_directive.py) | 患者の全 record の `record["code_status"]` (と `airway_declined`、`deceased`) を読み、POLST・DNR 指示・治療の意向が入院の蘇生方針と一致するようにする。詳細は conditions の README。FHIR のみで CIF は変わらない。 |
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) | POST_RECORDS 登録。 |

## テスト

```bash
pytest tests/unit -k code_status -q         # engine + data + codes + csv
pytest tests/integration -k code_status -q  # enricher + FHIR 出力
```

個別ファイル:

- [`tests/unit/modules/code_status/test_code_status_engine.py`](../../../tests/unit/modules/code_status/test_code_status_engine.py)
  — サンプリング + 年齢帯選択。
- [`tests/unit/modules/code_status/test_code_status_data.py`](../../../tests/unit/modules/code_status/test_code_status_data.py)
  — YAML shape。
- [`tests/unit/modules/code_status/test_code_status_codes.py`](../../../tests/unit/modules/code_status/test_code_status_codes.py)
  — SNOMED code の authoritative + active concept 検証。
- [`tests/unit/output/test_code_status_csv.py`](../../../tests/unit/output/test_code_status_csv.py)
  — CSV 行出力。
- [`tests/integration/test_code_status_enricher.py`](../../../tests/integration/test_code_status_enricher.py)
  — enricher ゲート + サブ seed 決定論。
- [`tests/integration/test_fhir_code_status.py`](../../../tests/integration/test_fhir_code_status.py)
  — Observation 出力の end-to-end。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
