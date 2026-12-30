# `clinosim.modules.monitoring` — 慢性薬駆動 monitoring lab pipeline

## 概要

慢性薬が要求する standard-of-care monitoring lab (代表例:
Warfarin → PT-INR) を、POST_RECORDS 時点で患者の encounter に注入し、
lab 発注源の欠落を埋める。本モジュール以前、simulator の lab 発注源は
disease YAML の `laboratory` block、per-encounter admission /
discharge protocol、および antibiotic 起点 order の 3 系統だけで、
`patient.current_medications` を参照するものが無かった。結果として
外来 HTN follow-up のみを持つ warfarin 患者は PT-INR を一度も
持たなかった。

## Scope

- **In scope**: POST_RECORDS 時点で各患者の `current_medications` を
  読み、各薬剤を `medication_monitoring.yaml` の rule に drug catalog
  identity で match し、mapping 上の各 monitoring lab を
  record の target encounter (最初の外来 encounter、無ければ最初の
  encounter) に注入 — ただし同 analyte が lab ごとの `interval_months`
  以内に採取済みなら skip (Issue #2143 — record は患者ごとに時系列順で
  走査)、per-encounter
  dedup により disease YAML flow (sepsis / PE / GI bleed) が正当に
  同 analyte を発注しているケースを尊重して二重発行しない。
- **採取時刻** (Issue #3867): 入院は入院後 10-30 分に採取し 2 時間後に
  結果、終了時刻が分かる外来・ED 受診は同じ 1 回の乱数を受診時間の
  割合に写像し、結果は発注から受診終了までの間に置く。Encounter の
  終了後に order / 結果が出ない (YAML の `timing` ブロック)。
- **Out of scope**: 慢性薬付与
  ([`clinosim.modules.patient`](../patient/README.ja.md) activator)、
  disease YAML lab order
  ([`clinosim.modules.order`](../order/README.ja.md))、lab 値そのもの
  の導出
  ([`clinosim.modules.observation`](../observation/README.ja.md))、
  FHIR emission
  ([`clinosim.modules.output`](../output/README.ja.md))、
  induction vs maintenance の cadence (lab ごとの固定最小
  `interval_months` のみモデル化)。

## Public API

`__all__` (`__init__.py` から re-export) は慢性外来 lab リスト経路:

```python
from clinosim.modules.monitoring import (
    load_medication_lab_mapping,     # () -> {rule: {drugs, classes, labs, per_visit_probability}} (lru_cache)
    monitoring_labs_for_patient,     # (current_medications, visit_key) -> list[str] lab 名
)
```

POST_RECORDS enricher 経路は submodule から直接参照する (re-export なし):

```python
from clinosim.modules.monitoring.enricher import enrich_medication_monitoring
from clinosim.modules.monitoring.mapping import (
    load_monitoring_timing,          # () -> YAML の `timing` ブロック (採取時刻, Issue #3867)
    load_medication_monitoring,      # (path=None) -> {rule: {per_visit_probability, drugs, classes, monitoring: [...]}}
    match_drugs,                     # (current_medications, mapping) -> list[str] match した rule 名
    matched_medication_names,        # (current_medications, mapping) -> {rule: (name_en, name_ja)}
    monitoring_lab_code,             # (lab) -> locale/us/code_mapping_lab.yaml の LOINC
)
```

両経路とも同じ `medication_monitoring.yaml` を読む (Issue #2786)。
`monitoring_labs_for_patient` (`engine.py`) は
`clinosim/simulator/phases/_healthcare_calendar.py` から `chronic_visit`
event ごとに `visit_key = "<patient_id>:<visit 時刻>"` で呼ばれ、返り値の
lab を visit の `visit_labs` に merge する。

## 決定論

- サブ seed オフセット `0x4D4D` (`"MM"`) —
  [`clinosim/seeding.py`](../../seeding.py) の
  `ENRICHER_SEED_OFFSETS["medication_monitoring"]` に登録済み。
- enricher 経路の患者単位サブ RNG:
  `derive_sub_seed(master_seed, offset, patient_id)` — master RNG
  未消費 (care_level / family_history pattern に一致)。
- per-lab noise draw は同じ患者単位の enricher RNG から引く。
- 合成 order id は content 由来 (`ORD-<encounter_id>-MED-MON-<NN>`)
  なので同 seed の repeated run で安定。
- 慢性外来経路: 各 rule の `per_visit_probability` gate は
  `determinism.select_sha_bernoulli(f"monitoring:{visit_key}:{rule}", p)` —
  draw-free なので visit の `ev_rng` も enricher sub-seed も消費せず、
  rule を追加しても他の draw はずれない。

## 依存

- `clinosim.determinism` — `select_sha_bernoulli` (慢性外来 gate) と
  enricher の RNG 構築。
- `clinosim.codes.drugs` — `medication_matches` (catalog identity
  による薬剤 match、Issue #2371)、`drug_display`。
- `clinosim.datafiles` — `load_validated_yaml`。
- `clinosim.locale.loaders.demographics` — `load_code_mapping`
  (lab LOINC 参照)。
- `clinosim.locale.i18n` — `t`; `clinosim.locale.localized` —
  `language_slot`, `localized_field`。
- `clinosim.modules._shared` — `get_attr_or_key`。
- `clinosim.modules.immunization.visits` — `VAX_ENCOUNTER_PREFIX` (合成した予防接種受診の
  レコードを見分ける)。
- `clinosim.modules.observation.engine` — `canonical_lab_name`,
  `generate_lab_result`, `get_lab_unit`, `is_qualitative_test`,
  `determine_flag` (単一の lab-emission surface)。
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`。
- `clinosim.types.encounter` — `EncounterType`, `Order`,
  `OrderResult`, `OrderStatus`。
- `pydantic`, `numpy`。

呼び出し側: `clinosim/simulator/enrichers.py` (enricher 登録) と
`clinosim/simulator/phases/_healthcare_calendar.py`
(`monitoring_labs_for_patient`)。
- `clinosim.modules.observation` — 追加で `BASELINE_LAB_NORMALS` と `engine.record_anticoagulation_indication`（関数内の遅延 import）。
- `clinosim.modules.physiology.discharge_carry` — `carry_discharge_state`（関数内の遅延 import）。
- `clinosim.modules.physiology` — `initialize_state`, `medication_flags_from_context`, `scenario_flags_from_protocol`（関数内の遅延 import）。
- `clinosim.modules.observation.true_labs` — `patient_true_labs`, `relate_egfr_to_creatinine`（関数内の遅延 import。Issue #4143、以前は `clinosim/simulator/lab_pipeline.py` から）。
- `clinosim.modules.patient` — `medications_of_record`, `with_medications`(`medication_timeline`:記録の encounter 開始時の常用薬、Issue #4577)。

## 定数と設定

- [`reference_data/medication_monitoring.yaml`](reference_data/medication_monitoring.yaml)
  — 両経路共通の drug → labs 表 (top-level `mappings:` key 配下)。各 entry:
  ```yaml
  mappings:
    <Rule label>:
      per_visit_probability: <0..1、慢性外来 gate (Issue #2786)>
      drugs:          [<catalog drug_id>, ...]       # drugs / classes の一方または両方 (Issue #2371)
      classes:        [<catalog drug class>, ...]
      monitoring:
        - lab:             <内部 analyte 名 — locale/us/code_mapping_lab.yaml の key>
          interval_months: <整数 >= 1、採取間の最小月数 (Issue #2143)>
          rationale:
            en: "<1 文の臨床根拠>"
            ja: "<日本語の臨床根拠>"
  ```
  薬剤は catalog identity (`codes.drugs.medication_matches`) で rule に
  match する: `drug_id`、または名前が catalog alias 経由で解決される薬剤が
  `drugs` に含まれるか `classes` のいずれかに属すれば match —
  `"Warfarin 3mg PO"`, `"ワルファリン"`, `"Coumadin"` はすべて Warfarin
  rule に match する。order code は yaml に書かず、
  `locale/us/code_mapping_lab.yaml` の lab LOINC を使う (Issue #2301)。
- Loader は [`mapping.py`](mapping.py) の `load_medication_monitoring` —
  cache なし (POST_RECORDS pass あたり 1 回)、load 時に `extra="forbid"`
  Pydantic model `_MonitoringFile` (`_MonitoringRule`, `_MonitoringLab`,
  `_Rationale`) で検証するため、YAML typo・未知の drug / class・code の
  ない lab は fail-loud し「drug never matched」の silent 症状にならない。
  `engine.load_medication_lab_mapping` (cache あり) は同じ表を慢性外来
  経路用に `{drugs, classes, labs, per_visit_probability}` へ射影する。

## ディレクトリ構造

```
clinosim/modules/monitoring/
  __init__.py                        load_medication_lab_mapping + monitoring_labs_for_patient を re-export
  engine.py                          load_medication_lab_mapping + monitoring_labs_for_patient (慢性外来経路)
  enricher.py                        enrich_medication_monitoring (POST_RECORDS)
  mapping.py                         _MonitoringFile model、load_medication_monitoring、match_drugs、matched_medication_names、monitoring_lab_code
  reference_data/
    medication_monitoring.yaml       drug → monitoring-labs 表 (両経路共通)
```

**`audit.py` は存在しない**。

## Enricher 配線

[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
(`register_builtin_enrichers`) で登録:

- `name="medication_monitoring"`, `stage=POST_RECORDS`, `order=65`,
  `enabled=lambda c: True`。
- `care_level` (order=60) の後、`health_checkup` (order=70) の前に
  実行 — 全 cross-record enricher が record shape を populate した後、
  JP-only opt-in の `health_checkup` が CHECKUP encounter を追加する
  前に走る。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) (`register_builtin_enrichers`) | POST_RECORDS order=65 登録。 |
| 慢性外来スケジューラ | [`clinosim/simulator/phases/_healthcare_calendar.py`](../../simulator/phases/_healthcare_calendar.py) | `chronic_visit` event ごとに `monitoring_labs_for_patient` を呼ぶ。 |
| Observation engine | [`clinosim/modules/observation/engine.py`](../observation/engine.py) | `generate_lab_result` + `determine_flag` + `get_lab_unit` が emit lab 値を生成。 |
| Physiology / lab pipeline | [`clinosim/modules/physiology/engine.py`](../physiology/engine.py)、[`clinosim/modules/observation/true_labs.py`](../observation/true_labs.py) | 真値は患者自身の慢性疾患状態 (`initialize_state`、外来受診と同じ) に対する `patient_true_labs` で決まり、CKD 患者のクレアチニンは腎機能の基準値に沿う (Issue #2997)。 |
| 下流 FHIR + CSV | (生成される `Order` / `OrderResult` 経由) | 注入 order が標準 lab-emission path を流れる。 |

## テスト

```bash
pytest tests/unit -k medication_monitoring -q
```

個別ファイル:

- [`tests/unit/modules/monitoring/test_medication_monitoring.py`](../../../tests/unit/modules/monitoring/test_medication_monitoring.py)
  — mapping load、drug matching (case + JA)、per-encounter dedup、
  決定論。
- [`tests/unit/modules/monitoring/test_monitoring_intervals.py`](../../../tests/unit/modules/monitoring/test_monitoring_intervals.py)
  — `interval_months` スケジューリング (Issue #2143)。
- [`tests/unit/modules/monitoring/test_monitoring_doac.py`](../../../tests/unit/modules/monitoring/test_monitoring_doac.py)
  — DOAC → eGFR (+ 年 1 回の Hb、Issue #2993) mapping。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
