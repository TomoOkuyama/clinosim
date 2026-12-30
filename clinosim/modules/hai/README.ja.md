# `clinosim.modules.hai` — HAI 発症サンプリング + culture + lab lift

## 概要

CDC NHSN の per-line-day risk rate に基づき、encounter ごとに医療関連
感染 (HAI) 事象 — CLABSI / CAUTI / VAP — をサンプリングし、
`record.extensions["hai"]` に書き込み、既存 FHIR builder が自動 emit
できるよう companion `MicrobiologyResult` を生成し、新 infection を
反映すべく既存 WBC + CRP 観測値を closed-form 順方向 delta で持ち上げる
モジュール。

[`clinosim.modules.device`](../device/README.ja.md) (POST_ENCOUNTER
order=70、line-days 生成)、
[`clinosim.modules.antibiotic`](../antibiotic/README.ja.md)
(POST_ENCOUNTER order=85、empirical regimen)、observation
microbiology emitter と組み合わさり、本モジュールは 4 モジュール
HAI cascade の中核。

## Scope

- **In scope**: `sample_hai_onset` — `extensions["device"]` line-days
  上で device ごとに CDC NHSN per-line-day risk サンプリング (`cvc` →
  CLABSI、`indwelling_catheter` → CAUTI、`mechanical_ventilator` →
  VAP。累積 risk `1 - (1 - per_day_risk)^line_days`、onset 日は
  `[2, line_days)` で uniform、抜去日なしは line_days = 7);
  `_sample_organism` — `hai_organisms.yaml` からの organism 選択;
  `_add_days` date helper; `apply_hai_lab_lift` —
  closed-form WBC + CRP 順方向 delta。`_hai_lift_delta` は
  `derive_lab_values` の CRP + WBC 式を鏡像化 (状態は
  `state_history[day_index]` と `state_history[day_index + 1]` の間の採血時刻の状態
  (`physiology.engine.state_during_stay`、CRP は採血の遅れ分前、Issue #4546) から取り、`round_to_precision` +
  `determine_flag` を再適用。enricher ではなく
  `clinosim/simulator/inpatient.py` が POST_ENCOUNTER 段階の後に呼ぶ); 6 YAML
  すべての load 時検証 (`engine.py` の Pydantic model `HaiOrganisms` /
  `HaiRates` / `HaiCodes` /
  `HaiSpecimens`、`__init__.py` の `load_hai_antibiogram`
  内 inline check、`lab_lift.py` の `_validate_hai_lab_lift_config`);
  `hai_antibiogram.yaml` による culture ごとの S/I/R susceptibility
  draw; `HAI_TYPES` canonical 定数。
- **In scope (audit)**: [`audit.py`](audit.py) — per-module
  AD-60 audit plug-in。合成 CAUTI の `lift_firing_proof` を登録し
  runtime が生成する closed-form delta を再現、canonical-constants + structural-obs-codes
  check + clinical-acceptance cohort gate (CAUTI WBC delta ≥ 1500、
  CRP delta ≥ 25、CLABSI / VAP 各 ≥ 3000 / ≥ 50)
  も含む。gate は検査結果の件数でなくイベント (その感染のある encounter)
  の件数で判定し、5 件未満は INFO を出すだけで WARN / FAIL にしない。
- **Out of scope**: device line-days 生成
  ([`device`](../device/README.ja.md))、empirical / narrowing
  抗菌薬 regimen 構築
  ([`antibiotic`](../antibiotic/README.ja.md))、culture の FHIR
  `Observation` / `DiagnosticReport` emission
  ([`output/fhir_r4/labs/`](../output/fhir_r4/) —
  `fhir_r4/labs/microbiology.py`)、ServiceRequest emission
  ([`order`](../order/README.ja.md))。

## Public API

```python
# パッケージ __all__ (11 名)
from clinosim.modules.hai import (
    HAI_TYPES,                                     # ("clabsi", "cauti", "vap")
    load_hai_antibiogram,                          # () -> dict (@lru_cache, validated)
    sample_hai_onset,                              # (device, rate_cfg, rng) -> (occurred, onset_day_offset | None)
    load_hai_rates,                                # () -> dict (@lru_cache)
    hai_culture_order_id,                          # (encounter_id, hai_id) -> HAI culture order の order id (engine.py)
    hai_icd10_code,                                # (hai_type) -> HAI 種別の ICD-10 code
    load_hai_codes,                                # () -> dict (@lru_cache)
    load_hai_organisms,                            # () -> dict (@lru_cache)
    load_hai_specimens,                            # () -> dict (@lru_cache)
    enrich_hai,                                    # POST_ENCOUNTER entry (enricher.py から)
    cut_at_snapshot,                               # (record, snapshot_dt) -> None; HAI event + その culture order + culture の AD-32 切り詰め (snapshot.py)
)
# パッケージからは再 export されない:
from clinosim.modules.hai.lab_lift import (
    apply_hai_lab_lift,                            # (record, encounter, state_history, admission_datetime, country)
                                                   #   -> int (変更した observation 数。lab_results を mutate)
    _hai_lift_delta,                               # closed-form WBC / CRP delta
)
```

## 決定論

- サブ seed オフセット `0x4841` (`"HA"`) —
  [`clinosim/seeding.py`](../../seeding.py) の
  `ENRICHER_SEED_OFFSETS["hai"]` に登録済み。
- 患者単位サブ RNG: `derive_sub_seed(master_seed, offset, patient_id)`
  — 患者主 RNG 未消費 (AD-16)。
- Lab lift は決定論的 (closed-form delta、rng draw 無し)。state
  snapshot 入力は pre-lift state history で完全決定するため、
  lift 適用 / 不適用は WBC / CRP 観測値そのもの以外は byte-clean。
- **Canonical `HAI_TYPES = ("clabsi", "cauti", "vap")`** — 小文字
  文字列を常に使うこと。旧 UPPERCASE YAML キー + lowercase enricher
  書き込みが本番で lift 全体を silent no-op にした。YAML integrity test + 本 canonical 単一情報源で
  この種の regression を防ぐ。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`,
  `get_or_create_container`, `normalize_probabilities`。
- `clinosim.modules.physiology._lab_derivation_thresholds` —
  `derive_lab_values` と共有する WBC 式定数。
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`。
- `clinosim.modules.antibiotic` — `ANTIBIOTIC_LOINC_LOOKUP`
  (enricher が culture の susceptibility 書込時に、
  `load_hai_antibiogram` が検証時に消費)。
- `clinosim.modules.observation.engine` — `round_to_precision`,
  `determine_flag` (lift 後に再適用)。
- `clinosim.modules.observation.microbiology` —
  `workup_culture_order` (enricher で lazy import)。
- `clinosim.modules.device.engine` — `load_devices_config`
  (`engine.py` で lazy import。`hai_rates.yaml` の各
  `source_device_type` が `devices.yaml` の device を指すことを検証)。
- `clinosim.audit.registry` (`audit.py` 経由) — AD-60 audit 登録。
- `clinosim.determinism` — 患者単位 sub-RNG 用の `default_rng`。
- `clinosim.fired_counters` — `count` (リファクタリング検証用の発火カウンタ `hai.event.<type>`、Issue #3976。乱数を消費しない)。
- `clinosim.codes` — `code_exists` (YAML model での code 検証)。
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`。
- `clinosim.locale` — `loader.load_code_mapping` (`engine.py`)、
  `loader.lab_codes` (`audit.py`)、`i18n.t` (enricher)。
- `clinosim.types.device` — `DeviceRecord`、`clinosim.types.hai` —
  `HAIEvent`、`clinosim.types.microbiology` — `MicrobiologyResult`,
  `SusceptibilityResult`、`clinosim.types.encounter` — `Order`,
  `OrderStatus`, `OrderType`。
- `numpy`, `pydantic` (`engine.py` の reference YAML model)。
- `clinosim.modules.observation` — 追加で `clamp_to_physiologic_limits`。
- `clinosim.modules.physiology` — 追加で `WBC_BASE`, `WBC_CIRCADIAN_AMPLITUDE`, `WBC_CIRCADIAN_HOUR_OFFSET`, `WBC_CIRCADIAN_HOUR_PERIOD`, `WBC_HIGH_INFLAMMATION_LEUKOPENIA_SCALE`, `WBC_HIGH_INFLAMMATION_THRESHOLD`, `WBC_INFLAMMATION_SCALE`, `WBC_LEUKOPENIA_FLOOR`, `pediatric_lab_scale`。
- `clinosim.modules.clinical_course` — `terminal_course.drop_reports_after_death`、`terminal_course.record_death_time` (enricher 内の遅延 import。死亡後に院内感染の培養を報告しない、Issue #4448)。

## 定数と設定

- **`HAI_TYPES`** — 全 submodule import 前に `__init__.py` で定義
  される canonical 小文字 tuple (enricher.py との循環 import 回避)。
- **6 YAML** ([`reference_data/`](reference_data/)) に per-validator
  6-layer sibling sweep (Issue #121-#122):
  - `hai_organisms.yaml` — HAI type 別 organism SNOMED カタログ。
  - `hai_rates.yaml` — per-line-day HAI risk rate (CDC NHSN 2018-2020)。
  - `hai_codes.yaml` — HAI type 別 condition コード (ICD-10 + SNOMED)。
  - `hai_specimens.yaml` — HAI type 別 specimen type。
  - `hai_antibiogram.yaml` — organism × antibiotic S/I/R rate
    (`__init__.py` の `load_hai_antibiogram` が load し、hai enricher と
    antibiotic の narrow ladder validator が消費。`HAI_TYPES` + `hai_organisms.yaml`
    + `ANTIBIOTIC_LOINC_LOOKUP` に対し 3-way validate)。
  - `hai_lab_lift.yaml` — `_hai_lift_delta` が使う HAI type 別
    WBC + CRP delta parameter。
- **7-layer system-level silent-no-op 防御** (canonical URIs + ID prefix + validator ordering +
  reverse-coverage (forward + staleness) + writer / reader 共有
  `HAI_EVENT_ID_SYSTEM`) — 7-layer + per-validator 6-layer pattern の
  詳細は [`AGENTS.md`](../../../AGENTS.md) HAI-cascade 節を参照。

## ディレクトリ構造

```
clinosim/modules/hai/
  __init__.py                    HAI_TYPES canonical 定数 + load_hai_antibiogram + engine loader / enrich_hai の再 export
  engine.py                      sample_hai_onset + loader + validator + _sample_organism
  enricher.py                    POST_ENCOUNTER enrich_hai
  lab_lift.py                    apply_hai_lab_lift + _hai_lift_delta
  snapshot.py                    cut_at_snapshot (HAI event + その culture order + culture の AD-32 snapshot 切り詰め)
  audit.py                       AD-60 audit plug-in — lift_firing_proof
  reference_data/
    hai_organisms.yaml           organism SNOMED カタログ
    hai_rates.yaml               per-line-day HAI risk rate
    hai_codes.yaml               HAI type 別 ICD + SNOMED code
    hai_specimens.yaml           HAI type 別 specimen type
    hai_antibiogram.yaml         organism × antibiotic S/I/R
    hai_lab_lift.yaml            WBC + CRP delta parameter
```

## Enricher 配線

[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
で登録:

- `name="hai"`, `stage=POST_ENCOUNTER`, `order=80`,
  `enabled=lambda c: True`。`device` (order=70) の後に走り
  `extensions["device"]` が用意された状態で発火。
- `audit.py` module は import 時に AD-60 audit framework に登録。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) | POST_ENCOUNTER order=80 登録。 |
| Audit registry | [`clinosim/modules/hai/audit.py`](audit.py) | AD-60 audit plug-in — lift_firing_proof + canonical / structural / clinical check。 |
| Antibiotic enricher | [`clinosim/modules/antibiotic/enricher.py`](../antibiotic/enricher.py) | empirical regimen 選択のため `extensions["hai"]` を read。 |
| Inpatient simulator | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | POST_ENCOUNTER 段階を実行し、続けて `apply_hai_lab_lift` を呼ぶ。終了日での切り詰め (`cut_at_snapshot`: 終了日より後の HAI event とその culture order・culture) は、後で出力時の表示 `simulator/snapshot_view.py` が行う。 |
| Observation microbiology emitter | [`clinosim/modules/observation/microbiology.py`](../observation/microbiology.py) | HAI 由来 culture に `Observation.specimen.reference` と `HAI_EVENT_ID_SYSTEM` identifier を emit。 |
| FHIR microbiology / diagnostic-report / servicerequest / document chain | 下記 integration test 参照 | HAI cascade emission の end-to-end。 |

## テスト

```bash
pytest tests/unit -k "hai" -q
pytest tests/integration -k "hai" -q
clinosim audit run -d <cohort_dir> --module hai
```

個別ファイル:

- [`tests/unit/modules/hai/test_hai_yaml_validators.py`](../../../tests/unit/modules/hai/test_hai_yaml_validators.py)
  — 6-layer per-validator sibling sweep。
- [`tests/unit/modules/hai/test_hai_engine.py`](../../../tests/unit/modules/hai/test_hai_engine.py)
  — `sample_hai_onset` + organism サンプリング。
- [`tests/unit/modules/hai/test_hai_enricher.py`](../../../tests/unit/modules/hai/test_hai_enricher.py)
  — POST_ENCOUNTER enricher 決定論 + `extensions["device"]` 消費。
- [`tests/unit/modules/physiology/test_derive_lab_values_hai.py`](../../../tests/unit/modules/physiology/test_derive_lab_values_hai.py)
  — lab-lift closed-form と `derive_lab_values` の一致。
- [`tests/unit/modules/hai/test_forced_scenario_hai.py`](../../../tests/unit/modules/hai/test_forced_scenario_hai.py)
  — `ForcedScenario.force_hai_event` 決定論的注入。どの入院でもその型の感染が記録されない強制実行は `ValueError` になる (ICU 滞在中に対応するデバイスが 2 日以上留置されていない)。
- [`tests/unit/codes/test_hai_codes_coverage.py`](../../../tests/unit/codes/test_hai_codes_coverage.py)
  — ICD / SNOMED coverage。
- [`tests/integration/test_hai_susceptibility_chain.py`](../../../tests/integration/test_hai_susceptibility_chain.py)
  — susceptibility chain の end-to-end。
- [`tests/integration/test_audit_hai_module.py`](../../../tests/integration/test_audit_hai_module.py)
  — AD-60 audit run integration。
- [`tests/integration/test_servicerequest_chain.py`](../../../tests/integration/test_servicerequest_chain.py),
  [`test_document_chain.py`](../../../tests/integration/test_document_chain.py)
  — cross-module emission。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
