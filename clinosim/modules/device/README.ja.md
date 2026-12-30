# `clinosim.modules.device` — ICU デバイス配置

## 概要

POST_ENCOUNTER always-on の AD-55 Module。ICU 転棟した患者の入院
encounter に対して ICU デバイス (中心静脈カテーテル、
膀胱留置カテーテル、機械換気) を配置し、結果を
`CIFPatientRecord.extensions["device"]` に書き込む。下流の
[`clinosim.modules.hai`](../hai/README.ja.md) が line-days を消費する
(CDC NHSN の per-line-day risk baseline)。

## Scope

- **In scope**: `place_devices_for_encounter` の per-encounter 評価
  (入院中の最悪 physiology state + 意識障害 (GCS < 13) + 挿管 procedure
  + YAML 条件 → device 集合。留置日 = 最初の挿入 procedure またはカテーテル
  order、無ければ ICU 転棟日。抜去日 = そのデバイスの適応が終了した日、
  終了しなければ退院日 ([`device_removal.py`](device_removal.py))。
  同型の ICU デバイスが無い入院で挿入 procedure / order により入れた
  尿道・中心静脈カテーテルにも `origin="insertion"` の `DeviceRecord` を
  作る (HAI サンプリング対象外))、`load_devices_config` YAML loader、POST_ENCOUNTER
  `enrich_device` enricher。
- **Out of scope**: デバイス line-days からの HAI event サンプリング
  ([`clinosim.modules.hai`](../hai/README.ja.md))、デバイス関連抗菌薬
  ([`clinosim.modules.antibiotic`](../antibiotic/README.ja.md))、
  FHIR `Device` / `DeviceUseStatement` emission
  ([`clinosim.modules.output`](../output/README.ja.md))。

## Public API

```python
from clinosim.modules.device import (
    load_devices_config,             # () -> dict (@lru_cache, Pydantic 検証済み)
    place_devices_for_encounter,     # (record, encounter, devices_config) -> list[DeviceRecord]
)
from clinosim.modules.device.engine import place_home_devices  # (record, devices_config) -> list[DeviceRecord] — 在宅デバイス (CPAP)
from clinosim.modules.device.enricher import enrich_device
from clinosim.modules.device.device_removal import (
    DeviceRemovalRules,              # reference_data/device_removal.yaml のモデル
    load_device_removal_rules,            # () -> DeviceRemovalRules (キャッシュ)
    to_date,                         # (value) -> date | None — datetime・date・ISO 文字列を日付にする
    placing_date,                    # (rule, record, encounter) -> date | None — 最も早い挿入処置またはカテーテルのオーダー
    surgery_dates,                   # (record, encounter) -> list[date]
    removal_date,                    # (rule, *, placed, admitted, discharged, states, operations) -> (date | None, 適応)
    extubation_date,                 # (record, encounter) -> date | None — 最後の人工呼吸中の測定の次の測定の日
    noninvasive_ventilation_dates,   # (record, encounter) -> (最初の日, 抜去日 | None) | None
)
```

内部 helper (`engine.py`): `_evaluate_indications`,
`_indications_met`, `_altered_consciousness_for_encounter`,
`_peak_state_for_encounter`。

## 決定論

- 配置は決定論的で RNG を draw しない — device 集合は record の
  純関数。enricher も RNG を作らないので、患者主 RNG は乱さない
  (AD-16)。
- サブ seed オフセット `0x4445` (`"DE"`) は
  [`clinosim/seeding.py`](../../seeding.py) の
  `ENRICHER_SEED_OFFSETS["device"]` に予約されたままで、
  消費されない。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`,
  `get_or_create_container`。
- `clinosim.codes` — `code_exists` (`devices.yaml` の SNOMED code が
  登録済みであることを検証)。
- `clinosim.datafiles` — `load_data_yaml`。
- `clinosim.fired_counters` — `count` (リファクタリング証明用のカウンタ)。
- `clinosim.modules.critical_care` — `escalation.icu_escalation_needed` (抜去規則は ICU 水準のケアが要らなくなるのを待つ)、`oxygen_course.load_oxygen_course_rules` (人工呼吸器と NIV のデバイス)。どちらも `device_removal.py` の遅延 import。
- `clinosim.codes.snomed_concepts` — `SURGICAL_PROCEDURE`、`clinosim.timeutil` — `parse_iso_datetime`。
- `clinosim.types.device` — `DeviceRecord`。
- `clinosim.types.encounter` — `Encounter`, `EncounterType`。
- `clinosim.types.output` — `CIFPatientRecord`。
- `clinosim.types.clinical` — `PhysiologicalState` (peak state
  評価入力)。
- `pydantic` — `devices.yaml` のスキーマ検証。
- `clinosim.modules.clinical_course.predicates` — `DEVICE_PLACEMENT`、`named_conditions` (`engine.py`、モジュールレベルの import: 配置条件の名前は条件名レジストリの項目、Issue #4490)。`clinosim.fired_counters` — `count_each` も。
- `clinosim.modules.physiology` — `perfusion_acute_reading` (`engine.py`): `hypoxia` 適応は慢性の不足分を除いた灌流を読む (Issue #4539)。

## 定数と設定

`noninvasive_ventilator` entry (Issue #3705) は配置基準を持たない: ICU デバイスではなく、入院の測定が最初に NIV デバイスを持った日に配置し、最後の NIV 測定の次の測定の日に外す (`device_removal.py::noninvasive_ventilation_dates`)。

`home_cpap` entry (Issue #3837) は在宅デバイス: `place_home_devices` が、慢性疾患に `home_for_conditions` の接頭辞 (`G47.3` 閉塞性睡眠時無呼吸。フォローアップの継続治療が CPAP 療法) を持つ全患者に `origin="home"` の `DeviceRecord` を作る。配置日は最初に記録された CPAP 療法 Procedure (`therapy_procedure_types`) の日、なければ疾患の発症日で、除去日は持たない。感染サンプリングの対象外 (`origin != icu_stay`)。乱数は使わない。

- [`reference_data/devices.yaml`](reference_data/devices.yaml) —
  デバイスカタログ (`cvc`, `indwelling_catheter`,
  `mechanical_ventilator`、`noninvasive_ventilator`)。各 entry は `snomed_code`、
  `any: [token, ...]` 節の list である
  `placement_criteria` を持つ (いずれかの節のいずれかの token が
  成立すれば配置)。現状の条件: CVC ← `severity_moderate_plus`、
  膀胱留置カテーテル ← `severity_moderate_plus` または
  `altered_consciousness`、人工呼吸器 ← `intubated`。配置確率や
  line-days 分布は持たない。`load_devices_config` は `engine.py` の
  Pydantic model `_DevicesConfig` でファイルを検証する (未知キー、
  未登録 SNOMED code、`INDICATION_TOKENS` 外の条件 token は load 時に
  失敗)。
- indication token (`_evaluate_indications`):
  `severity_moderate_plus` (gate 通過時は常に真)、
  `altered_consciousness` (encounter の vital に GCS < 13 がある)、
  `hypoxia` (最悪 perfusion < 0.4 または oxygenation impairment ≥ 0.6)、
  `intubated` (encounter に `intubation` procedure がある)、
  `high_respiratory_demand` (respiratory fraction > 0.7)。`hypoxia` と
  `high_respiratory_demand` は算出され (配置理由に記録され) るが、現状
  どの yaml 条件も使わない。token は条件名レジストリの device 配置の
  項目 (`clinosim/modules/clinical_course/predicates.py::NAMED_CONDITIONS`、
  Issue #4490) で、`INDICATION_TOKENS` はそこから読む。5 つとも
  `devices.yaml` に書ける (`docs/design-guides/condition-vocabulary-spec.ja.md` 参照)。
- Gate: ICU デバイスは `record.icu_transferred` が真かつ encounter type が
  `EncounterType.INPATIENT` の場合のみ。挿入 procedure / order のカテーテルは
  入院 encounter であれば対象。
- [`reference_data/device_removal.yaml`](reference_data/device_removal.yaml)
  — デバイス型ごとの留置契機と抜去の適応 (術後: 最終手術の翌日、厳密な
  intake / output またはモニタリング: 最低留置日数後)。いずれも ICU レベルの
  ケアが不要になってから。出典は CDC / HICPAC の CAUTI ガイドライン (2009) と
  血管内カテーテル感染予防ガイドライン (2011)、日数はモデル上の選択
  (Issue #3516)。

## ディレクトリ構造

```
clinosim/modules/device/
  __init__.py                        load_devices_config + place_devices_for_encounter 再 export
  engine.py                          indication 評価 + デバイス配置
  device_removal.py                  カテーテルの留置契機・抜去日・抜管日・NIV の日 (Issue #3516, #3535, #3705, #4000)
  enricher.py                        POST_ENCOUNTER enricher
  reference_data/
    devices.yaml                     デバイスカタログ + indication 条件
    device_removal.yaml              カテーテルの留置契機と抜去の適応
```

**`audit.py` は存在しない** — 検証は下記 test で担保。

## Enricher 配線

[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
の `register_builtin_enrichers` で登録:

- `name="device"`, `stage=POST_ENCOUNTER`, `order=70`,
  `enabled=lambda c: True`。
- `hai` (order=80) の前に実行し、HAI enricher が line-days を読む
  時点で `extensions["device"]` が既に存在するようにする。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) `register_builtin_enrichers` | POST_ENCOUNTER order=70 登録。 |
| HAI enricher | [`clinosim/modules/hai/enricher.py`](../hai/enricher.py) | `extensions["device"]` の line-days を CDC NHSN per-line-day HAI onset サンプリングに使用。 |
| FHIR `Device` builder | [`clinosim/modules/output/fhir_r4/procedures/device.py`](../output/fhir_r4/procedures/device.py) | `extensions["device"]` の entry ごとに `Device` + `DeviceUseStatement` を 1 件ずつ emit (id は `DeviceRecord.device_id` から導出した opaque id)。 |

## テスト

```bash
pytest tests/unit -k "device_engine or device_enricher" -q
```

個別ファイル:

- [`tests/unit/modules/device/test_device_engine.py`](../../../tests/unit/modules/device/test_device_engine.py)
  — indication 評価。
- [`tests/unit/modules/device/test_device_enricher.py`](../../../tests/unit/modules/device/test_device_enricher.py)
  — enricher 決定論 + encounter-type gating。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
