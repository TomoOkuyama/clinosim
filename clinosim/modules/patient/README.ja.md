# `clinosim.modules.patient` — Layer-1 person → Layer-2 patient 活性化

## 概要

Layer-1 `PersonRecord`
([`clinosim.modules.population`](../population/README.ja.md) 由来) を
Layer-2 `PatientProfile` に promote する — 生理予備能 (腎 / 肝 / 心 /
免疫 / 薬物代謝) の付与、年齢 + 性別スケールの baseline vitals
(HR / SBP / DBP / RR / SpO₂ / 体温) の設定、per-condition stage サンプリング
(`"CKD G3a"` / `"NYHA III"` / `"GOLD 2"` 等) と physiology engine が読む
severity score 付きの慢性疾患活性化、disease profile 由来の常用薬
組立、保険選択、locale 順の表示名 (JP は姓先) と緊急連絡先の
サンプリング (緊急連絡先は person 単位の sub-RNG で 1 回だけ選び
`PersonRecord` に保持するため、同一人物の全 record で同じ連絡先になる)
と配偶関係 (`locale/<cc>/marital_status.yaml` の国勢調査の表から person 単位で
1 回だけ選び `PersonRecord` に保持する。緊急連絡先の続柄はこれに条件付けて
選ぶため、未婚・離別・死別の人は配偶者を連絡先にしない)。連絡先は性別、具体的な
v3-RoleCode (FTH/MTH, BRO/SIS, SON/DAU, HUSB/WIFE。続柄 slug と性別から決定) と
姓・名の分割を保持する (Issue #3599)。性別は既に引いていた名の選択に使った値で、
乱数の消費は増えない。成人の名前付きの連絡先は本人とは別の電話番号を持つ: 国の携帯番号パターンから、person id と生年月日で seed した stream で引く (`seeding.emergency_contact_phone_seed`、Issue #3695)。患者本人の番号は使わない。未成年の親の連絡先も本人とは別の携帯番号を持つ (別 stream `seeding.guardian_contact_phone_seed`、Issue #3832。シミュレーション内で出生した子は母の番号のまま)。未成年者 (表の `adult_min_age` 未満) の緊急連絡先は親とし (`emergency_contact.minor_relationships`。専用の person 単位 stream `guardian_contact_seed` で 1 回だけ選び、`guardian_contact_*` に保持する。シミュレーション内で出生した子は母のまま)、`employment_status` は 6 歳未満は空、6-17 歳は `student` (`demographics.yaml` の `employment_status.minor`。成人は `employed`、65 歳以上は `retired`) とする (Issue #3658)。simulator は `(person_id, as_of_year)` cache key ごとに
1 回これを呼び、返却 profile が全 encounter simulator の入力になる。

## Scope

- **妊娠中ビタミン・鉄剤** (`chronic_medications.yaml` の Z34 エントリ) は、妊娠中、または終了後 `perinatal.yaml` の `lifecycle.prenatal_supplement_postpartum_days` 以内 (暦年単位) の間だけ自宅内服として導出する。窓の外では引き継いだ内服リストからも外す。
- **In scope**: `activate_patient(person, rng, demo, as_of_year=None)` orchestrator、
  身長 + 体重 (60 歳超の年齢別 shrinkage 込)、
  `PatientPhysiologicalProfile` field (immune / metabolism / renal /
  cardiac / hepatic reserve、`AGE_PENALTY_*` スケーリング付。病期のついた
  慢性腎臓病を持つ人の renal reserve は、その後 `longitudinal.ckd_stage_reserve`
  が病期から設定する、Issue #5347)、
  年齢 + 性別スケールの baseline vitals (BP 4 種 / HR / RR / SpO₂ /
  体温)、delirium-risk beta parameter (高齢 + dementia premium 付)、
  `_generate_stage` の重み付き stage サンプリングと
  `STAGE_SEVERITY` score lookup による慢性疾患活性化 (Issue #637 の refactor)、disease profile 由来の常用薬導出、国 / 年齢別
  保険サンプリング、表示名の並び + 緊急連絡先氏名サンプリング。加えて `test_patient.py` の
  決定論的 `create_test_patient()` fixture。
- **Out of scope**: 患者 *生成*
  ([`clinosim.modules.population`](../population/README.ja.md))、疾患
  protocol 定義
  ([`clinosim.modules.disease`](../disease/README.ja.md))、physiology
  state 進行
  ([`clinosim.modules.physiology`](../physiology/README.ja.md))、
  encounter simulation ([`clinosim.simulator`](../../simulator/))、
  常用薬カタログ
  ([`clinosim.locale`](../../locale/) の `chronic_medications.yaml`)。

## Public API

`__init__.py` は空。呼び出し側は entry point を直接 import:

```python
from clinosim.modules.patient.activator import activate_patient
# (person: PersonRecord, rng: np.random.Generator, demo: dict,
#  as_of_year: int | None = None) -> PatientProfile

from clinosim.modules.patient.test_patient import create_test_patient
# () -> PatientProfile  (決定論的 72 歳 JP 女性、HT + T2DM)

from clinosim.modules.patient.medication_timeline import (
    medications_at_encounter, medications_of_record, medications_on, note_encounter_medications,
    with_medications,
)
# note_encounter_medications(record) -> None  (forward loop: record の患者がその最後の
#   encounter 終了以降に服用する薬を、共有の visit ledger に記録)
# medications_on(patient, when: datetime) -> list[HomeMedication]  (`when` 時点で服用中の
#   薬。最初の encounter より前は最初の profile の開始時の薬、記録が無ければ現在の薬)
#   — Issue #3199、乱数なし
# medications_at_encounter(patient, start: datetime) -> list[HomeMedication]  (ED・外来受診が
#   home_medications_at_admission に記録する受診開始時の常用薬。現在の薬、ただし `start` より
#   後に終わる入院が既にシミュレートされていれば medications_on(start)) — Issue #3262
# medications_of_record(record) -> list[HomeMedication]  (record の encounter 開始時の常用薬。
#   home_medications_at_admission、無ければ最初の encounter 開始時点の medications_on。
#   CIF writer が record の patient.current_medications として書く) — Issue #4577
# with_medications(patient, medications) -> patient  (`medications` が現在の薬なら同じ
#   オブジェクト、違えばそれを服用するコピー。patient 自体は変えない) — Issue #4577
```

`_severity_activation.py` の stage / severity table は `activator.py`
の名前空間に import されている (`__all__` なし) ため、caller は
どちらの module からも import できる:

```python
from clinosim.modules.patient.activator import (
    STAGE_SEVERITY,           # {condition_code: {stage_text: severity_score in [0.0, 1.0]}}
    # …慢性疾患 ICD ごとの stage weight tuple 群…
)
```

他 package が必要とする脳卒中後遺症の stage table (`I69_3_STAGES`, `I69_3_STAGE_WEIGHTS`, `I69_1_STAGE_WEIGHTS`) は `clinosim.modules.patient.stroke_sequela_stages` の public 名 (Issue #4129)。`_severity_activation` は private のまま。常用薬 sampler `activator.derive_home_medications` も public (longitudinal engine が呼ぶ)。

## 決定論

- **`ENRICHER_SEED_OFFSETS` にサブ seed 未登録**。本モジュールは
  simulator から必要時に明示 `rng` を伴い呼ばれるため、per-patient
  決定論は caller の契約。`simulator/_setup.py::_activate_cached_person`
  が `(person_id, as_of_year)` キーで profile を cache し、miss 時に
  `derive_phase_rng(master_seed, PHASE_INPATIENT_SIM,
  "activate|<person_id>")` で活性化するため、key あたり exactly-once
  かつ encounter 順序に依存しない。
- 慢性疾患 stage サンプリングは
  `rng.choice(p=…)` を使い、weight vector は import 時に合計 1.0 に
  validation 済み (`_severity_activation.py`)。previous inline literal
  を named tuple に置換する変更は byte-diff clean。
- 同一人物の再活性化は、その人が既に持つ値 (longitudinal history の stage、race、ethnicity、緊急連絡先、婚姻状況) を読むだけで乱数を引かない (例外は高血圧で、stage の draw は常に引き、history が stage を持つときは捨てる。Issue #4764)。baseline vitals は本人専用の stream (`baseline_vitals_seed`) から引き、横に捨て draw は置かない。
- 常用薬付与 (`derive_home_medications`) は caller の `rng` を
  消費しない: `seeding.chronic_medication_seed(patient_id)` (chemo
  regimen は `chemotherapy_regimen_seed(patient_id, code)`) で seed
  した per-patient sub-RNG を使うため、(patient, conditions, country,
  age) について決定論的。
- その drug-safety gate は、どちらの薬が先に導出されてもペア規則の残す側
  (`keeps`) を残す (Issue #4258): NSAID の後に導出された抗凝固薬は NSAID を
  リストから外す (`drug_safety.drugs_yielding_to`)。判定は ICD ブロックの
  乱数を引いた後に行い、乱数はリストを読まないため、乱数の追加も削除もない。
- **慢性継続薬の跨 encounter 引き継ぎ (v0.5.x fix)**: disease YAML
  の `continue_at_discharge` block から派生した常用薬 (抗凝固 / スタチン
  / 降圧 / 抗血小板等の生涯 secondary prevention 薬) が encounter を
  跨いで生存するよう修正済み。実装は
  [`clinosim/simulator/discharge_rx.py`](../../simulator/discharge_rx.py)
  (`_append_item(chronic_continuation=True)` は default 28 日)と
  [`clinosim/simulator/helpers.py`](../../simulator/helpers.py)
  (`_deactivate_to_layer1` の急性 filter が `0 < d <= 14` を gate
  するようになり、`atrial_fibrillation_rvr.yaml` 等が使う「長期 /
  未指定」marker である `duration_days=0` は chronic として fall-through)。
  regression: `test_continue_at_discharge_items_default_to_28_day_chronic_duration`、
  `test_duration_days_zero_is_chronic_and_carries_forward`、
  `test_duration_days_seven_is_acute_and_dropped`、
  `test_anticoag_from_admission1_carries_forward_to_admission2_home_meds`。
- **新生児 (newborn) Patient 生成**: 分娩が発火すると、対になる新生児
  `PatientProfile` を `activate_patient` ではなく
  [`clinosim/simulator/perinatal.py`](../../simulator/perinatal.py)
  (`_build_newborn_patient`) が構築する — id は population の次の空き
  `POP-NNNNNN` で、母親は `mother_patient_id` に入る (Issue #4764。母親を含む
  population 無しで作るレコードは `<mother_id>-BABY`)。世帯と姓は母親から継承、
  性別は per-mother sub-RNG でサンプリング、`birthDate` = 分娩日、
  新生児 baseline vitals は `perinatal.yaml` 由来。分娩は母親 + 新生児
  の 2 `CIFPatientRecord` を返し、新生児側の `Encounter.partOf` で
  紐付く。その後新生児は `population/newborn.py::register_newborn` で
  population に登録され、出生入院退院の翌日から在籍 (`enrollment_start`)
  し、以降の encounter では通常の cache 経由で活性化される。詳細:
  [`docs/reference/oncology-obstetric-service-lines.ja.md`](../../../docs/reference/oncology-obstetric-service-lines.ja.md)。

## 依存

- `clinosim.modules._shared` — `is_jp`, `normalize_probabilities`,
  `countries.lang_for`。
- `clinosim.modules.patient._patient_activator_thresholds` — 478
  LOC の baseline / reserve / delirium / 慢性疾患 threshold
  (Issue #637 sweep)。
- `clinosim.modules.patient._severity_activation` — per-condition
  stage weight vector + `STAGE_SEVERITY` score table。
- `clinosim.modules.longitudinal.engine` — `state_at` (遅延 import。
  糖尿病の `HbA1c x.x%` stage text と engine 所有の慢性 stage を
  `person.longitudinal_history` から読む)。
- `clinosim.modules.population.engine` — `PersonRecord`、
  `sample_active_chemo_regimen` (遅延)。
- `clinosim.modules.population.person_identity` — `sample_given_name`
  (緊急連絡先氏名サンプリング)、`generate_phone` (連絡先の携帯番号、遅延)。
- `clinosim.modules.population.pediatric_anthropometry` — 小児分岐の
  成長曲線身長 parameter。
- 喘息 (J45) の自宅内服は `chronic_medications.yaml` の `min_age` / `max_age`
  で年齢帯に分ける (Issue #3264): 2-5 歳はブデソニド吸入液、6-11 歳はフルチカゾン
  プロピオン酸エステル pMDI、12 歳以上はフルチカゾン/サルメテロール (GINA 2024
  Box 11-3 / Box 4-2。帯は乱数を引かない)。
- `clinosim.locale.loader` — `load_names(country)` (緊急連絡先の
  名)、`load_chronic_medications`、`load_chemo_regimens`。
- `clinosim.seeding` — `chronic_medication_seed`、
  `chemotherapy_regimen_seed`。
- `clinosim.modules.drug_safety`、`clinosim.codes.drugs` (遅延) —
  常用薬の安全性 check と薬剤解決。
- `clinosim.types.patient` — `PatientProfile`,
  `PatientPhysiologicalProfile`, `BaselineVitals`, `HomeMedication`,
  `ChronicCondition`, `PersonName`。
- `clinosim.datafiles` — `load_data_yaml` (`stage_severity.yaml`)。
  `clinosim.modules.longitudinal.loader` /
  `longitudinal.patterns.markov` (lazy) — Markov stage YAML からの
  stage 分布 (`_severity_activation.py`)。
- `numpy` — `np.random.Generator` (rng.beta / rng.choice / rng.normal)。
- `pydantic` — `_StageSeverityConfig`。
- `clinosim.modules.drug_safety` — 追加で `SEVERITY_RANK`, `SafetySkipEntry`, `SafetyVerdict`, `drugs_yielding_to`, `limit_triple_antithrombotic`（関数内の遅延 import）。
- `clinosim.modules.longitudinal` — 追加で `MarkovSpec`, `load_attribute_specs`（関数内の遅延 import）。
- `clinosim.modules.observation` — `pediatric_vital_range`（関数内の遅延 import）。
- `clinosim.modules.population` — 追加で `pediatric_height_params`。
- `clinosim.modules.disease` — `discharge_holds.held_drug_keys`(関数内の遅延 import。Issue #4288: 年次のプロファイルは保留中の項目が覆う薬を除く)。

## 定数と設定

- **Threshold 表**: [`_patient_activator_thresholds.py`](_patient_activator_thresholds.py)
  — `activator.py` から lift された全 scalar (Issue #637)。主な cluster:
  - `BASELINE_{HR,SBP,DBP,RR,SPO2,TEMPERATURE}_*` — 6 vital-sign
    種別の年齢 / 性別 スケール、平均、標準偏差、ceiling。
    `PEDIATRIC_BASELINE_SPO2_{MEAN,CEILING}` は小児 (18 歳未満) の
    baseline SpO2 を 99 % 中心にする (Issue #2987)。小児の
    `BaselineVitals.reference_age_months` は心拍数・呼吸数を設定した月齢
    (登録時、新生児は出生時) を記録し、各測定でその時点の月齢へ同じ
    Fleming 2011 centile のまま持ち越す (`physiology.engine`、Issue #2988)。
    成人は `None` で、保存した baseline のまま。
  - `AGE_PENALTY_{MIN_AGE,SCALE,HEPATIC_RATIO}` —
    `AGE_PENALTY_MIN_AGE` 超えの reserve depletion。
  - `RESERVE_FLOOR`, `IMMUNE_REACTIVITY_BETA_PARAMS` — 生理予備能
    sampling shape (共通 reserve Beta `_RESERVE_BETA_PARAMS = (30, 2)`
    は `activator.py` 側にある)。
  - 国別の poor / normal / rapid / ultra_rapid 薬物代謝型の分布は
    `clinosim/locale/<cc>/population_genetics.yaml` にある (Issue #3142)。
  - `DELIRIUM_{BETA_PARAMS,ELDERLY_AGE_THRESHOLD,ELDERLY_PREMIUM,DEMENTIA_PREMIUM,PARKINSON_PREMIUM}`
    — delirium-risk model。
  - `DVT_{BETA_PARAMS,ELDERLY_AGE_THRESHOLD,ELDERLY_PREMIUM}` — DVT
    susceptibility。
  - `CHRONIC_{ONSET_YEAR_MIN,ONSET_YEAR_MAX_EXCLUSIVE,ONSET_MONTH_MIN,…}`
    — 慢性疾患発症日サンプリング。発症日は疾患ごとの最低発症年齢の誕生日 (`locale/shared/chronic_onset_min_age.yaml`、暦年で計算) より前にならない。基準日時点でその年齢に達していない人は当該疾患を持たない (Issue #3834)。
  - `CHRONIC_{CONTROLLED_PROBABILITY,SEVERITY_MILD_PROBABILITY}`。
- **Stage + severity 表**: [`_severity_activation.py`](_severity_activation.py)
  (Issue #637) —
  - per-condition stage weight tuple (CKD / NYHA / GOLD 等)、
    import 時に合計 1.0 を validate。
  - `STAGE_SEVERITY: dict[str, dict[str, float]]` — import 時に
    [`reference_data/stage_severity.yaml`](reference_data/stage_severity.yaml)
    (Issue #2525) から load し、`_StageSeverityConfig` Pydantic model
    (`extra="forbid"`、各 scale 非空、score は `[0, 1]`、scale に沿って
    非減少) で検証。condition code
    ごとに stage テキストを `[0.0, 1.0]` の severity score に写像。
    [`clinosim.modules.physiology.engine.initialize_state`](../physiology/README.ja.md)
    が消費する。各条件の severe 閾値
    (`clinosim/modules/physiology/_coupling_coefficients.py` 定義)
    を超える score は "severe" physiology 分岐を発火する。
- **Test-patient fixture**: [`test_patient.py`](test_patient.py) —
  `create_test_patient()` は決定論的 72 歳 JP 女性 (HT + T2DM) を
  返す。full population module を起動せず安定 patient が欲しい
  legacy v0.1-alpha test 向け。

## ディレクトリ構造

```
clinosim/modules/patient/
  __init__.py                          空
  activator.py                         activate_patient orchestrator
  _patient_activator_thresholds.py     named threshold (478 LOC, Issue #637)
  _marital.py                          配偶関係と緊急連絡先の続柄 (locale marital_status.yaml、Issue #3189)
  _severity_activation.py              慢性疾患 stage + severity table (Issue #637)
  stroke_sequela_stages.py             public な I69.x mRS stage label + weight (Issue #4129)
  medication_timeline.py               ある日に服用中の常用薬 (Issue #3199)
  dialysis_marker.py                   CKD stage G5 の人の維持透析マーカー (person id と salt から導出) (Issue #4644)
  test_patient.py                      決定論的 create_test_patient() fixture
  reference_data/
    stage_severity.yaml                ICD base code → stage → severity score (STAGE_SEVERITY、Issue #2525)
  SPEC.md                              拡張設計参考 (runtime data ではない)
```

**`enricher.py` / `audit.py` は存在しない** —
activator は simulator が直接呼び、常用薬 data は
`clinosim/locale/`、検証は下記 test で担保。`reference_data/` は
`stage_severity.yaml` のみ。

## Enricher 配線

該当なし — 本モジュールは臨床 profile が初めて必要になった時点で
simulator から直接呼ばれ、`register_builtin_enrichers` には登録
されない。`ENRICHER_SEED_OFFSETS` にも seed 未登録。`activate_patient`
呼び出しは caller 側の `(person_id, as_of_year)` キー cache 内で走り、
key あたり exactly-once 活性化する。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Patient cache | [`clinosim/simulator/_setup.py`](../../simulator/_setup.py) (`_activate_cached_person`) | cache miss 時に activate。`_dispatch.py` と `phases/` runner (`_readmission`, `_post_discharge`, `_healthcare_calendar`, `_ed_slot`) から呼ばれる。 |
| Forced scenarios | [`clinosim/simulator/engine.py`](../../simulator/engine.py) (`run_forced`) | 合成 `FORCED-NNNN` person を activate。 |
| Enumeration path | [`clinosim/simulator/enumerate.py`](../../simulator/enumerate.py) (`run_enumeration`) | enumeration entry で `activate_patient` を遅延 import。 |
| CLI single-encounter driver | [`clinosim/simulator/cli_test_encounter.py`](../../simulator/cli_test_encounter.py) (`_run_test_encounter_debug`, `_run_test_encounter_generate`) | smoke run で 1 患者ずつ activate。 |
| Outpatient encounter | [`clinosim/simulator/outpatient.py`](../../simulator/outpatient.py) | activator が set した `PatientProfile` field を使用。 |
| Types layer | [`clinosim/types/patient.py`](../../types/patient.py) | activator が `PatientProfile` + child 型の全 field を populate。 |

## テスト

```bash
pytest tests/unit -k "patient or activator" -q
pytest tests/integration -k "patient_cache" -q
```

個別ファイル:

- [`tests/unit/types/test_patient_profile.py`](../../../tests/unit/types/test_patient_profile.py)
  — `PatientProfile` 型 shape。
- [`tests/unit/factories/test_patient_factory_fixture.py`](../../../tests/unit/factories/test_patient_factory_fixture.py)
  — `create_test_patient()` fixture の安定性。
- [`tests/unit/modules/patient/test_patient_cache_current_meds_sync.py`](../../../tests/unit/modules/patient/test_patient_cache_current_meds_sync.py)
  — patient-cache 常用薬 sync (「同一患者は複数 encounter 通じて同じ
  常用薬」契約)。
- [`tests/unit/modules/patient/test_activator_chronic_medications_exclusive.py`](../../../tests/unit/modules/patient/test_activator_chronic_medications_exclusive.py)
  — 常用薬が疾患別に排他的付与。
- [`tests/integration/test_patient_cache_current_meds_carryforward.py`](../../../tests/integration/test_patient_cache_current_meds_carryforward.py)
  — encounter 跨ぎの cache 引き継ぎ end-to-end。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
