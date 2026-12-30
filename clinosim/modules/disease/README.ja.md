# `clinosim.modules.disease` — 疾患プロトコル registry + 重症度 + acuity 定数

## 概要

疾患プロトコル registry を所有する — [`reference_data/`](reference_data/)
配下の 1 疾患 = 1 YAML を Pydantic `DiseaseProtocol` model 経由で
validate してロードし、加えて simulator が入院 / 回診 / 画像 /
発注 / 退院で参照する canonical な重症度 / acuity / 薬剤
vocabulary の定数と helper を提供する。新疾患追加は YAML 編集のみ
(engine code 変更不要)。

module 名は "disease" だが、実際には **入院 / encounter プロトコル
全般** を扱う: 内因性疾患 (肺炎、HF、MI、脳卒中、DKA…)、外傷
(手部挫滅、MVA 手骨折…)、労災 (工業熱傷、感電、高所墜落…)。
外来 / ED の短期プロトコルは兄弟 registry
[`clinosim.modules.encounter`](../encounter/README.ja.md) 側に分離。

### 縦断がんサービスライン

がん 10 部位 — **C15** (食道)、**C16** (胃)、**C18** (結腸)、
**C22** (肝)、**C25** (膵)、**C34** (肺)、**C50** (乳)、**C61**
(前立腺)、**C67** (膀胱)、**C71** (脳) — は population 側の
`chronic_prevalence` marker から縦断治療 chain へと dispatch される
(chronic Condition としてだけの表現ではない)。chain は複数
モジュールに跨る:
[`clinosim.modules.population`](../population/README.ja.md) が
[`clinosim/locale/shared/chemo_regimens.yaml`](../../locale/shared/chemo_regimens.yaml)
の regimen (例: FOLFOX q14d, CarboPem q21d, Trastuzumab q3w, LHRH q28d,
GemNabP, BCG 膀胱内注入, Temozolomide Stupp。C22 は chemo regimen 未登録で
慢性経口 TKI で治療される)
を用いて年 calendar に `chemo_visit` LifeEvent を配置、
[`clinosim.modules.order`](../order/README.ja.md) が regimen
`cycle_orders` 各 Day-1 薬剤について per-cycle MedicationRequest +
MedicationAdministration を emit、
[`clinosim.modules.procedure`](../procedure/README.ja.md) が
放射線治療 Procedure resource を emit、lab 導出は腫瘍マーカー labs
(CEA, CA19-9, AFP, PIVKA-II, CA15-3, PSA) を emit。本モジュールは
急性入院 YAML の所有を継続し、上記 10 code は chronic marker であって
入院 YAML ではない。

**男性乳がん (~1 % of C50)**: C50 の female-only sex lock は解除
(C51–C58 は lock 継続)。
[`clinosim.modules.population`](../population/README.ja.md) sampler が
`chronic_prevalence[C50]` に `by_sex: {F: {bands}, M: {bands}}`
prevalence schema を消費し、male 亚 population を同じ集団 stream の
2 回目のパスで augmentation する。US ICD-10-CM は C50 を
女性側 (`C50.919`) / 男性側 (`C50.929`) の unspecified-site leaf に
分ける — 診断 adapter は `map_diagnosis_code(code, country, sex=…)`
経由で route。JP は identity mapping `C50 → C50` を維持。

完全 schema (encounter shape、config layout、sub-seed、follow-up
slice list):
[`docs/reference/oncology-obstetric-service-lines.ja.md`](../../../docs/reference/oncology-obstetric-service-lines.ja.md)。

## Scope

- **In scope**: `DiseaseProtocol` schema + child model
  (`HpiTemplate`, `PhysicalExamSystemFindings`,
  `PhysicalExamDayFindings`, `DischargeInstructions`, `NarrativeSpec`,
  `ImagingOrderSpec`, `DailyTrajectoryEntry`)、per-disease と
  全 registry の 2 loader (共に `@lru_cache`)、条件ベース modifier +
  最低クランプ付きの重症度分布サンプリング、canonical な重症度
  category ↔ score mapping、canonical acuity-tier 疾患集合
  (`EMERGENCY_PRIORITY_DISEASES`, `CRITICAL_MONITORING_DISEASES`)、薬剤ブロック route + 期間
  validation (Issue #455 / #437 系)、chief-complaint /
  target-LOS / 部門の localization helper。
- **In scope (import 時 validation)**: 全 YAML を Pydantic
  (`extra="forbid"`) で round-trip し、追加の `_validate_drug_*`
  pass が dose ↔ route 矛盾 (fallback-relative)、無効な escalation
  `type`、長間隔 dose の duration 欠落、localised dose key の typo、
  共有 route 語彙外の `route:` 値を reject する。loader はさらに
  severity block (`severity._validate_severity_block`)、
  `archetype_modifiers` / `course_archetypes` / 合併症 risk-factor 語彙
  (`clinosim.modules.clinical_course.engine` の validator)、
  `initial_state_impact` / `complications` の未知 state-var key
  (`clinosim.modules.physiology.engine` の validator) でも fail-loud。最後に、
  入れ子になった protocol block を `protocol_blocks.py` のモデルで検証する
  (`validate_blocks`)。どの深さでも未知のキーや誤った型は
  ファイル名とキーパスを示して失敗し、protocol は block を書かれた dict のまま保持する。
- **Out of scope**: シミュレーション時に protocol を読む
  physiology-state 更新ロジック
  ([`clinosim.modules.physiology`](../physiology/README.ja.md))、
  clinical-course trajectory 選択
  ([`clinosim.modules.clinical_course`](../clinical_course/README.ja.md))、
  外来 / ED 短期プロトコル data
  ([`clinosim.modules.encounter`](../encounter/README.ja.md))、narrative
  templating
  ([`clinosim.modules.document.narrative`](../document/narrative/README.ja.md))、
  疾患駆動の encounter emission ロジック
  ([`clinosim.simulator`](../../simulator/))。

## Public API

`__init__.py` は reference ファイルの accessor 2 つを export する。それ以外は submodule から直接 import:

```python
# reference ファイルの accessor (ファイル名のみ: 何も load しない。import 時 validator で安全)
from clinosim.modules.disease import (
    known_disease_ids,            # () -> tuple[str, ...]: reference YAML を持つ全 disease id (ファイル名順)
    disease_yaml_path,            # (disease_id) -> その id の reference YAML の Path
)

# Schema + loaders
from clinosim.modules.disease.protocol import (
    DiseaseProtocol,
    HpiTemplate,
    PhysicalExamSystemFindings,
    PhysicalExamDayFindings,
    DischargeInstructions,
    NarrativeSpec,
    ImagingOrderSpec,
    DailyTrajectoryEntry,
    load_disease_protocol,        # (disease_id) -> DiseaseProtocol  (lru_cache=64)
    load_all_disease_protocols,   # () -> dict[str, DiseaseProtocol]  (lru_cache=1)
    # 薬剤 vocabulary helper
    DRUG_BLOCK_ROUTE_FALLBACKS,
    ROUTE_DOSE_TOKENS,
    dose_route_tokens,
    dose_contradicts_fallback,
    dose_names_long_interval,
    # 代替薬 lookup (drug_safety.suggest_alternative)
    alternatives_by_indication,   # (protocol, indication_tag, country) -> list[dict]
)

# 重症度モデル
from clinosim.modules.disease.severity import (
    SEVERITY_CATEGORIES,          # ("mild", "moderate", "severe")
    SEVERITY_SCORE_RANGES,        # canonical 半開範囲
    category_from_score,          # (score) -> "mild" |"moderate" |"severe"
    sample_severity_category,     # (distribution, modifiers, person, rng, minimum) -> str
    sample_severity,              # (protocol, person, rng) -> (category, score)
    evaluate_condition,           # (condition, person) -> bool (modifier / risk-factor 語彙)
    EVALUABLE_CONDITIONS,
    RESERVED_INTRINSIC_CONDITIONS,
    KNOWN_MODIFIER_CONDITIONS,
)

# Acuity 別 canonical 疾患集合
from clinosim.modules.disease.acuity import (
    EMERGENCY_PRIORITY_DISEASES,      # Encounter.priority = "EM"
    CRITICAL_MONITORING_DISEASES,     # q1-2h vitals
)

# Localization (国 → YAML キー、chief complaint、部門)
from clinosim.modules.disease.localization import (
    target_los_config,
    disease_chief_complaint,
    disease_chief_complaint_ja,
    disease_department,
)

# 在宅薬の退院時保留 (Issue #4243)
from clinosim.modules.disease.discharge_holds import (
    discharge_hold_drug_keys,     # (protocol) -> 退院時に保留する薬のキー (applies_at_discharge)
    held_home_medications,        # (protocol, home_medications, prescribed) -> 保留で処方から外れた在宅薬
    held_drug_keys,               # (hold) -> 保留が覆う薬のキー (プロトコル項目のクラス、Issue #4288)
    hold_resume_rule,             # (protocol, drug_name) -> HoldResumeSpec | None (Issue #4288)
    is_resumption_due,               # (hold, visit_day, chronic_conditions, *, creatinine) -> bool: この受診で再開するか (Issue #4288、腎機能の回復は Issue #4350)
    resume_rule,                  # (hold) -> HoldResumeSpec | None: 保留中の薬の再開規則 (プロトコル項目または AKI 経過、Issue #4350)
)
```

`load_disease_protocol` は cache 済み同一 instance を返す (read-only
扱い)。`load_all_disease_protocols` は one-shot 便利関数。いずれも
schema / validation 失敗時に `ValueError` / Pydantic
`ValidationError` を raise。

## 決定論

- 重症度サンプリング (`sample_severity_category`,
  `sample_severity`) は `rng` に対して決定論的。seed 導出は caller
  ([`clinosim.modules.population`](../population/README.ja.md) の入院
  gate が `sample_severity`、`clinosim/simulator/emergency.py` の ED
  経路が `sample_severity_category`) が握る。本モジュールは enricher ではなく必要な consumer が直接
  import する形態のため、サブ seed オフセットは未登録。
- その他 (loader / validator / 薬剤 vocabulary helper / acuity
  集合 / localization) はすべて pure。

## 依存

- `pydantic` — schema + `extra="forbid"` validation。
- `yaml` — YAML パーサ。
- `numpy` — 重症度サンプリング用 `np.random.Generator`。
- `clinosim.modules._shared` — `normalize_probabilities`
  (`fallback="raise"`)。
- loader 時 validator と localization が関数内 lazy import する:
  `clinosim.modules.clinical_course.engine`
  (`validate_course_archetypes`、`validate_archetype_modifiers`、
  `FALLBACK_PROBABILITIES`)、`clinosim.modules.physiology.engine`
  (`validate_initial_state_impact`、
  `validate_complications_state_impact`)、
  `clinosim.codes.route` (`iter_route_values`、
  `validate_yaml_route_value`)、`clinosim.locale.text`
  (`resolve_text`)。
- `clinosim.simulator` には依存しない (厳格な one-way 境界 —
  simulator が disease を読むだけで逆流しない)。
- `clinosim.modules.clinical_course` — 追加で `validate_complication_risk_factors` と `validate_complication_entries`（関数内の遅延 import）。
- `clinosim.modules.order` — `START_DOSE_RULES`, `resolve_protocol_dose_ranges`（関数内の遅延 import）。
- `clinosim.codes.drugs` — `drug_key`(`discharge_holds.py`)。
- `clinosim.codes.valuesets` — `concept_group`、`iter_chronic_codes`(`discharge_holds.py`)、`patient_condition_names`(`protocol.py`、遅延 import。Issue #4288)。
- `clinosim.modules.renal` — `aki_hold_resume_when`、`is_renal_recovered`(`discharge_holds.py`、関数内の遅延 import。Issue #4350)。
- `clinosim.modules.clinical_course.modifier_conditions` — `SEVERITY_MODIFIER_PREDICATES`、`PERSON_CONDITIONS`、`evaluate_person_condition` と `clinosim.modules.clinical_course.predicates` (`PLANNED`) (`severity.py`、モジュールレベルの import: severity modifier の語彙は clinical_course モジュールの名前付き述語レジストリ、Issue #4489)。`clinosim.modules.disease.reference_ids` (`disease_yaml_path`、拒否した modifier のファイル名を示すため)。
- `clinosim.modules.order.permissive_hypertension` — `PermissiveHypertension` (`protocol_blocks.py`、モジュールレベルの import: supportive 項目の `permissive_hypertension` ブロックのモデル、Issue #4494)。`clinosim.modules.clinical_course.modifier_conditions` — `SEVERITY_MODIFIER_PREDICATES` (`protocol_blocks.py`、severity modifier の条件の検査、Issue #4492)。
- `clinosim.modules.order` — ほかに `load_antibiotic_step_down_rules`、`step_down_entry`、`supportive_detail_raw`、`load_maintenance_iv_fluid_rules`、`classify_inpatient_supportive`、`load_volume_gate_rules` (`protocol.py`、`protocol_blocks.py`、lazy な関数内 import: 検査対象の protocol ブロックの規則ローダ)。`clinosim.modules.clinical_course.modifier_conditions` — ほかに `ARCHETYPE_HISTORY_NAMES`、`expected_severity_multiplier` (`severity.py`)。`clinosim.modules.renal.aki_response` — ほかに `lactate_hold_resume_when`。`clinosim.modules._shared` — ほかに `get_attr_or_key` (`discharge_holds.py`)。

## 定数と設定

- **疾患 YAML registry**: [`reference_data/`](reference_data/) —
  現在 36 file (1 疾患 = 1 file、filename = disease_id + `.yaml`)。
  各 file は国別疫学、重症度分布 + modifier、提示症状、physiology
  impact、日次 trajectory archetype、合併症、発注プロトコル
  (labs / vitals / imaging / medications)、鑑別 + 尤度比 +
  コード進展、国 × 役割別薬剤プロトコル (`first_line`,
  `alternative_penicillin_allergy`, `mrsa_coverage`, `escalation`,
  `post_op`, `discharge_oral`, `hyperkalemia_management`,
  `alternative_beta_blocker_contraindicated` …)、target LOS +
  退院 benchmark を持つ。
- **重症度 canonical モデル** (`severity.py`):
  - `SEVERITY_CATEGORIES = ("mild", "moderate", "severe")`。
  - `SEVERITY_SCORE_RANGES = {"mild": (0.0, 0.3), "moderate":
    (0.3, 0.7), "severe": (0.7, 1.0)}` — 半開 (`severe` 上限のみ
    包含)。`category_from_score` は完全整合しており、範囲内の
    uniform draw は同 category を再導出する。
  - `EVALUABLE_CONDITIONS` — `person` に対して評価可能な modifier
    条件 (ICD prefix 集合 + 年齢閾値集合); `RESERVED_INTRINSIC_CONDITIONS`
    — caller 側に評価を委ねる予約 token (例
    `anterior_wall_MI`); `KNOWN_MODIFIER_CONDITIONS =
    EVALUABLE_CONDITIONS | RESERVED_INTRINSIC_CONDITIONS`。YAML
    modifier key がこの union 外なら、ファイルと
    `severity.modifiers[i].condition` を示して load 時に raise。
    Issue #4489 以降、3 つの集合はレジストリ
    `clinical_course.modifier_conditions.SEVERITY_MODIFIER_PREDICATES`
    から導出し (予約名はその `planned` エントリ)、`evaluate_condition`
    はその lookup。
- **Acuity 別 canonical 集合** (`acuity.py`, Issue #563):
  重複を含む 2 つの読み取り専用集合。Issue #4499 以降はプロトコルの
  `traits` (`emergency_priority`、`critical_monitoring_days`、`traits.py`)
  から導出 — 疾患の trait は load-bearing な臨床事実。trait の設定 / 削除は
  data-quality PR (refactor ではない)。
  以前の `subdural_hematoma` inconsistency
  (`EMERGENCY_PRIORITY_DISEASES` に居るが
  `CRITICAL_MONITORING_DISEASES` に居ない) が Issue #563 で捕捉された
  drift。
- **薬剤 vocabulary helper** (`protocol.py`, Issue #455 系):
  - `DRUG_BLOCK_ROUTE_FALLBACKS = {"discharge_oral": "PO",
    "escalation": "IV"}` — entry で `route` が欠落したときに reader
    が default route を代入する 2 block。代入 reader が無い block
    (`first_line`, `post_op`, `alternative_penicillin_allergy`,
    `mrsa_coverage` …) は build 破壊を避けるため意図的に validate
    しない。
  - `ROUTE_DOSE_TOKENS` — fallback check が free-text `dose` 内で
    tokenize する route 略記全て (`PO`, `IV`, `SC`, `IM`, `SL`,
    `PR`, `NG`, `TD`, `INH`, `NEB`)。word-boundary regex
    `_ROUTE_DOSE_RE` は load-bearing — 部分文字列 match は `PR` が
    `PRN` 内、`NG` が `remaining` 内で false-positive を起こす。
  - `dose_contradicts_fallback(dose, fallback)` — dose が route を
    名指ししていて、かつ fallback がその集合に含まれないとき True を
    返す。
  - 長間隔 helper `dose_names_long_interval` — `q<N><unit>` 系
    パターンで閾値以上を検出、`_validate_drug_block_duration_days`
    が消費する。

## ディレクトリ構造

```
clinosim/modules/disease/
  __init__.py                     known_disease_ids / disease_yaml_path (ファイル名のみ)
  reference_ids.py                known_disease_ids、disease_yaml_path: 参照ファイルのアクセサ
  laterality.py                   stroke_weakness_side / stroke_lesion_side (encounter id のハッシュから入院ごとに 1 つの側)
  protocol.py                     DiseaseProtocol + child model + loader + 薬剤 validator
  severity.py                     重症度 category / range / sampler / modifier 評価
  protocol_blocks.py              入れ子の protocol block の型付きモデル、読み込み時に検証 (validate_blocks、Issue #4491-#4495)
  acuity.py                       EMERGENCY_PRIORITY / CRITICAL_MONITORING 集合 (trait から導出)
  traits.py                       DiseaseTraits (コアのコードが読む `traits:` ブロック)、traits_of (Issue #4499)
  localization.py                 国 → YAML key + chief complaint + 部門 + target_los
  authored_steps.py               authored_step_los_floor: archetype の最後の authored step に届く最短入院日数 (状態ベースの早期退院が開く最早日でもある) (Issue #4551, #4633)
  discharge_holds.py              退院時保留の薬のキー + 保留で退院処方から外れた在宅薬 (Issue #4243) + 保留した薬の再開規則 (Issue #4288)
  reference_data/
    <disease_id>.yaml             36 file (疾患 1 file)
  SPEC.md                         拡張設計参考 (runtime data ではない)
```

**`enricher.py` / `audit.py` は存在しない**。enricher ではない。

## Enricher 配線

該当なし — 本モジュールは data + helper 層であり enricher ではない。
`register_builtin_enrichers` に登録なく、`ENRICHER_SEED_OFFSETS`
にも seed 未登録。各 consumer が必要なものを直接 import する。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Simulator boot | [`clinosim/simulator/engine.py`](../../simulator/engine.py) | run あたり 1 回 `load_all_disease_protocols()` を load (`simulator/helpers.py` の再 export 経由で import)。 |
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | 入院発注 / 日次 trajectory / 薬剤プロトコル / target LOS のため `DiseaseProtocol` を read。acuity 別集合を参照して `Encounter.priority` と vitals サンプリング頻度を gate。 |
| Emergency / daily loop / vitals | [`clinosim/simulator/{emergency,daily_loop,vitals_pipeline}.py`](../../simulator/) | ED の重症度 draw (`sample_severity_category`)、daily loop の `DiseaseProtocol` read、vitals 頻度と持続 SpO2 用の trait `critical_monitoring_days` / `respiratory_monitoring` (`traits_of`)。 |
| Discharge gate + rx | [`clinosim/simulator/{discharge_gate,discharge_rx}.py`](../../simulator/) | `DiseaseProtocol.outcome_benchmarks` (`thirty_day_readmission`) + `discharge_oral` 薬剤 block を使用。記述された自由記述の退院基準は `planned:` の下にあり読まれない (Issue #4484)。 |
| Simulator helper | [`clinosim/simulator/helpers.py`](../../simulator/helpers.py) | `disease.localization` helper + `load_all_disease_protocols` の後方互換再 export (Issue #544)。 |
| Population | [`clinosim/modules/population/engine.py`](../population/engine.py) | 入院 gate 用 `sample_severity`。 |
| Drug safety | [`clinosim/modules/drug_safety/engine.py`](../drug_safety/engine.py) | `suggest_alternative` 用 `alternatives_by_indication`。 |
| Clinical course / procedure | [`clinosim/modules/clinical_course/engine.py`](../clinical_course/engine.py), [`clinosim/modules/procedure/engine.py`](../procedure/engine.py) | modifier 条件語彙: Issue #4489 以降は `clinical_course/modifier_conditions.py` にあり、`severity.py` がそれを import する。 |
| Narrative | [`clinosim/modules/document/narrative/{passes,template_generator}.py`](../document/narrative/) | `DiseaseProtocol.narrative` template + `HpiTemplate` + `DischargeInstructions` を read。 |

## テスト

```bash
pytest tests/unit -k disease -q
```

個別ファイル:

- [`tests/unit/modules/disease/test_disease_yaml_drug_code_consistency.py`](../../../tests/unit/modules/disease/test_disease_yaml_drug_code_consistency.py)
  — 全薬剤 entry の code が `clinosim/codes/` で解決。
- [`tests/unit/modules/disease/test_disease_yaml_key_coverage.py`](../../../tests/unit/modules/disease/test_disease_yaml_key_coverage.py)
  — 36 YAML 全体の canonical key coverage。
- [`tests/unit/modules/disease/test_disease_protocol_extra_forbid.py`](../../../tests/unit/modules/disease/test_disease_protocol_extra_forbid.py)
  — Pydantic `extra="forbid"` の未知 key guard。
- [`tests/unit/simulator/test_cli_test_disease_format.py`](../../../tests/unit/simulator/test_cli_test_disease_format.py)
  — CLI disease-format helper。
- [`tests/unit/modules/test_disease_acuity_sets.py`](../../../tests/unit/modules/test_disease_acuity_sets.py)
  — 2 つの acuity 集合の consistency (Issue #563 guard)。
- [`tests/unit/modules/disease/`](../../../tests/unit/modules/disease/)
  — module-scoped unit test (重症度 sampler、薬剤 validator、
  localization helper)。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。

## 暗黙の慢性疾患 (Issue #3263)

疾患 YAML の `implied_chronic_codes` は、入院の問題リストと person レコードの両方に加えられ、以後の受診にも引き継がれる。一部の患者だけが持つコードは `simulator/reference_data/implied_chronic_prevalence.yaml` に割合を持つ (脳梗塞前の既知の心房細動 22%、心房細動患者の心不全 33%)。割合は ID のハッシュから患者ごとに 1 回だけ引く。`SPEC.md` を参照。

急性期脳卒中 (`cerebral_infarction`、`hemorrhagic_stroke`) の側は、滞在ごとに 1 つで、encounter id のハッシュから乱数を引かずに導く (`laterality.py`、Issue #3557)。`stroke_weakness_side` は入院時診察が書く麻痺側、`stroke_lesion_side` は反対側の大脳半球 (右麻痺と左方への共同偏視は左中大脳動脈領域の病変) で、頭部画像レポートの `{side}` になる。

急性期脳卒中患者の最終健常確認時刻 (`Encounter.last_known_well_datetime`、Issue #3558) は、来院時刻 (救急経由入院では入院時刻から救急滞在時間を引いたもの) から発症〜来院間隔を引いた時刻である。間隔は国別の対数正規分布 (`simulator/reference_data/stroke_onset_to_arrival.yaml`。米国は AHA Get With The Guidelines-Stroke の中央値 155 分、日本は Japan Standard Stroke Registry Study で虚血性脳卒中の 38% が 3 時間以内に入院したことに合わせた中央値 285 分) から、encounter id のハッシュで乱数を引かずに決める (`simulator/stroke_onset.py`)。入院時 H&P と救急記録がこれを記載し (「最終健常確認時刻: 2026-06-20 14:30。」)、主病名 Condition の `onsetDateTime` はこの時刻になる (`recordedDate` は入院時刻のまま)。血栓溶解療法はモデル化していないため、治療判断はこの間隔に依存しない。

記録の完成後、`simulator/chronic_reconcile.py` が、同一患者の先行する受診で未記載だった慢性疾患の発症日を、その受診の翌日 (後から初めて記録) に移す。どの受診も発症日と矛盾しない。

## 体重あたりヘパリン投与レジメンの出典 (Issue #4349)

`pulmonary_embolism.yaml`、`deep_vein_thrombosis.yaml`、`atrial_fibrillation_rvr.yaml` にある未分画ヘパリン「80 U/kg IV bolus, then 18 U/kg/h」(肺塞栓の合併症アクションは肺塞栓プロトコルのレジメンを使う)、および `locale/shared/iv_infusion_defaults.yaml` の 18 U/kg/h は、Raschke RA ら, Ann Intern Med 1993;119:874-881 (PMID 8214998) の体重別ノモグラム (「starting dose, 80 units/kg body weight bolus, 18 units/kg per hour infusion」、aPTT を 6 時間ごとに測定、治療域は対照の 1.5〜2.3 倍) に従う。米国の Heparin Sodium Injection 添付文書の成人用量表 (2.4 項 Table 1) は「150 lb (68 kg) の患者」を基準とした固定用量 (5,000 単位静注、続いて 24 時間あたり 20,000〜40,000 単位の持続投与) で、aPTT は正常の 1.5〜2 倍 (2.3 項) であり、体重あたりの用量は小児用である。日本の添付文書 (ヘパリンナトリウム注N1万単位/10mL「YD」、6. 用法及び用量) は 1,000 mL に 10,000〜30,000 単位を希釈し、全血 APTT を投与前の 2〜3 倍とするもので、成人の体重あたり用量はない。プロトコルは試験に従い、用量の値は添付文書から取っていない。
