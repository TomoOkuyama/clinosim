# `clinosim.modules.diagnosis` — Bayesian 鑑別診断 engine

## 概要

encounter timeline 上で Bayesian 差別診断を維持する: disease YAML の
prior から per-encounter 差別を初期化、新規 lab / vital / imaging
結果ごとに候補確率を likelihood-ratio Bayesian 更新、
current working / confirmed / discharge の診断コードを解決する。
Issue #551 で 6 sites に散在していた非特異 / fallback ICD-10 コードの
named canonical 定数、FHIR emit 層が gate に使う ICD-10 code 分類
predicate (Z-chapter visit-reason code、主診断不可 code)、および
lab 由来 AKI (N17.9) working diagnosis を追記する RNG-free な
  organism_code.py               `isolate_refined_code`: 菌種を示す肺炎・敗血症コードは診断確信度ではなく入院中の培養の分離菌に従う (Issues #3645, #3833)
POST_ENCOUNTER enricher 1 本 (`lab_derived_dx.py`、Issue #1326) も所有する。

## Scope

- **In scope**: `initialize_differential` (disease protocol の
  `diagnostic.differential` から seed、無ければ disease id キーの
  built-in table に fallback); `update_differential`
  (`(finding, is_positive)` findings 単位の likelihood-ratio update。
  同じ検査の連続結果は独立した証拠ではないため、各 finding の尤度比は
  differential ごとに最初の結果で 1 回だけ適用する — Issue #3820);
  `get_current_diagnosis_code` (working diagnosis — 未設定なら最上位
  候補 — を confidence キーの `diagnosis_progression` table で解決。
  敗血症は confidence 行を持たず、重症度コードは入院中の病態から
  `simulator/sepsis_severity.py` が決め (Issue #3269)、A41.x 感染症の後の
  副傷病コードとして記録し、退院時診断にはしない (Issue #3448)。
  患者の性別に解剖学的に不適合な候補は skip (Issue #947)、何も解決
  できなければ `UNRESOLVED_DIAGNOSIS_ICD` sentinel);
  `discharge_diagnosis_code` (入院の退院時診断, Issue #3258 — ground-truth
  疾患の候補を使い、鑑別の別候補は使わない。該当候補を持たない疾患
  (組み込みの既定鑑別を使う外傷 protocol 等) は自身の progression か
  primary コードで退院する)。progression の各行は、その入院の primary
  コード・その拡張・protocol の `icd_codes.discharge_refinements` に宣言した
  精緻化のいずれかに限る (`discharge_code_is_admissible`, Issue #3448); named 非特異 /
  fallback コード (`UNRESOLVED_DIAGNOSIS_ICD = "R69"`,
  `ICD_COUGH = "R05"`。R50.9 / R53.1 / R68.8 / Z09 は follow-up sweep
  で抽出予定で未実装); ICD-10 predicate `is_visit_reason_zcode`
  (Issue #916)、`is_never_principal_dx` (Issue #2157)、
  `encounter_primary_dx_code` (Issue #1215); `lab_derived_dx` enricher
  (N17.x も CKD 4-5 / ESRD baseline も無い入院 encounter で
  Creatinine peak >= 4.0 mg/dL → N17.9 の `working_diagnoses` entry)。
- **Out of scope**: disease protocol 定義
  ([`clinosim.modules.disease`](../disease/README.ja.md))、ICD /
  SNOMED registry ([`clinosim/codes/`](../../codes/))、FHIR
  `Condition` / `ClinicalImpression` emission
  ([`clinosim.modules.output`](../output/README.ja.md))、diagnosis の
  trajectory feedback (それは
  [`clinosim.modules.clinical_course`](../clinical_course/README.ja.md)
  で走る)。

## Public API

`__init__.py` は空。呼び出し側は submodule から直接 import:

```python
from clinosim.modules.diagnosis.engine import (
    initialize_differential,         # (disease_id, age, protocol_diagnostic=None) -> DifferentialDiagnosis
    update_differential,             # (diff, findings, confirmation_threshold=0.90, protocol_lr_table=None) -> DifferentialDiagnosis
    get_current_diagnosis_code,      # (diff, protocol_progression=None, patient_sex=None) -> (icd_code, display)
    discharge_diagnosis_code,        # (diff, *, disease_id, primary_code, protocol_progression=None, patient_sex=None) -> (icd_code, display)
    discharge_code_is_admissible,    # (code, primary, declared_refinements=None) -> bool — progression の行が入院の退院診断コードとして許される
)
from clinosim.modules.diagnosis.organism_code import (
    isolate_refined_code,            # (disease_id, code, microbiology) -> str — 入院の培養の分離菌に従う菌種別の肺炎・敗血症コード
)
from clinosim.modules.diagnosis.visit_diagnosis_refinement import (
    visit_code_refines_problem,      # (code) -> bool — 一般的な問題リスト項目の脇に置く特定の受診コードか
)
from clinosim.modules.diagnosis.nonspecific_codes import (
    UNRESOLVED_DIAGNOSIS_ICD,        # "R69"
    ICD_COUGH,                       # "R05" — 実症状、決して wrong-dx sentinel ではない
    is_visit_reason_zcode,           # (code) -> bool — Z-chapter visit-reason (Issue #916)
    is_never_principal_dx,           # (code) -> bool — Z37 / R65 (Issue #2157)
    encounter_primary_dx_code,       # (record_dict, encounter_id) -> str (Issue #1215)
)
from clinosim.modules.diagnosis.sex_gating import (
    is_sex_locked_for,               # (code, patient_sex) -> bool — ICD-10 の解剖学的性別ロック (Issue #947)
    select_sex_compatible_dx_code,     # (candidates, patient_sex, *, icd_attr="icd_code") -> candidate | None
    SexRestrictionRules,             # icd10_sex_restrictions.yaml の Pydantic model (Issue #2956)
)
from clinosim.modules.diagnosis.lab_derived_dx import (
    enrich_lab_derived_dx,           # POST_ENCOUNTER enricher (Issue #1326)
)
from clinosim.modules.diagnosis._diagnosis_thresholds import (
    MIN_WORKING_DIAGNOSIS_PROBABILITY,      # 0.5 — "more likely than not" cutoff
    # …DEFAULT_CONFIRMATION_THRESHOLD (0.90)、ELDERLY_HF_PRIOR_AGE_THRESHOLD (75)、
    # ELDERLY_HF_PRIOR_MULTIPLIER (1.5)、NEUTRAL_LIKELIHOOD_RATIO (1.0)…
)
```

## 決定論

該当なし — 本モジュールは乱数を引かない。差別初期化と Bayesian
update は observation 列 + prior 確率の純粋関数。
`get_current_diagnosis_code` は確率順にソート済みの候補列の決定論的
walk。`enrich_lab_derived_dx` は lab 値のみを走査する (RNG 無し、
seed offset 無し)。

## 依存

- `clinosim.codes` — `lookup` (ICD-10-CM display 解決)。
- `clinosim.datafiles` — `load_data_yaml`、`load_validated_yaml`
  (`engine.py`、`sex_gating.py`)。
- `clinosim.fired_counters` — `count` (`sex_gating.py`。refactoring 証明用の
  counter で出力には現れない)。
- `clinosim.modules.diagnosis.sex_gating` — `is_sex_locked_for`、
  `select_sex_compatible_dx_code` (engine は `patient_sex` 指定時のみ遅延
  import)。Condition を割り当てる全 dispatch site が `is_sex_locked_for`
  を呼ぶ。simulator の `helpers.py` (`chronic_code_from_discharge`) と
  `implied_chronic.py` (`implied_chronic_codes_to_add`) はここから import する。
- `clinosim.types.enricher` — `EnricherContext`
  (`lab_derived_dx.py`)。
- `clinosim.modules.diagnosis._diagnosis_thresholds` — 全 working /
  confirmed cutoff、age-prior 調整、neutral-LR fallback
  (Issue #637)。
- `clinosim.modules.diagnosis.nonspecific_codes` — Issue #551 の
  named fallback / 非特異 ICD-10 定数。
- `clinosim.types.diagnosis` — `DifferentialDiagnosis`,
  `DiagnosisCandidate`。
- `yaml`。
- `clinosim.modules.observation` — `antibiotic_loinc_lookup`（関数内の遅延 import）。

## 定数と設定

- reference YAML は `engine.py` の model `_DifferentialsConfig`
  (`_load_reference_data`) で検証される。不正な
  `builtin_differentials.yaml` は load 時に例外となる。
- **Threshold** ([`_diagnosis_thresholds.py`](_diagnosis_thresholds.py)、
  Issue #637 sweep):
  - Family 1 — working / confirmed cutoff
    (`MIN_WORKING_DIAGNOSIS_PROBABILITY = 0.5` — "more likely than not"、
    `DEFAULT_CONFIRMATION_THRESHOLD = 0.90` — 最上位候補がこれ以上で
    `diff.confirmed = True`)。
  - Family 2 — 年齢別 prior 調整 (年齢 >=
    `ELDERLY_HF_PRIOR_AGE_THRESHOLD = 75` で `heart_failure` の prior を
    正規化前に `ELDERLY_HF_PRIOR_MULTIPLIER = 1.5` 倍)。
  - Family 3 — 欠落 likelihood-ratio entry の neutral fallback
    (`dict.get(default=1.0)` に埋没しないよう grep 可能に extract)。
- **非特異コード** ([`nonspecific_codes.py`](nonspecific_codes.py)、
  Issue #551): ICD-10 タイトルを verbatim 引用した named 定数 —
  rename は silent drift ではなく `ImportError` を発生させる。
  file docstring が `R05` (咳) と `R69` (原因不明の症状) の
  混同で正当な咳症状が silent に「誤診」扱いされていた過去問題を
  詳述している。
- **Reference data**:
  [`reference_data/builtin_differentials.yaml`](reference_data/builtin_differentials.yaml)
  — disease id をキーとした built-in table: `differentials`、
  `diagnosis_progression`、`lr_table` (disease YAML が
  `diagnostic.differential` / progression / LR を持たないときの
  fallback。未知の disease id は `bacterial_pneumonia` の差別に fallback)。
- **性別ゲート** ([`sex_gating.py`](sex_gating.py)、Issue #947):
  `is_sex_locked_for` と `select_sex_compatible_dx_code` は lock 表
  [`reference_data/icd10_sex_restrictions.yaml`](reference_data/icd10_sex_restrictions.yaml)
  (`male_only` / `female_only` の ICD-10 code。`extra="forbid"` の
  `SexRestrictionRules` で検証) を読む。候補 walk は RNG を消費しない。
- **Lab 由来 AKI** ([`lab_derived_dx.py`](lab_derived_dx.py)):
  `CREATININE_KDIGO_STAGE3_ABSOLUTE_MG_DL = 4.0`、
  `LAB_DERIVED_AKI_DIAGNOSIS_CODE = "N17.9"`、source tag
  `lab_derived_aki_kdigo_stage3`。

## 受診の詳細な診断と problem list の一般形 (Issue #4891)

受診の診断と、同じ 3 文字カテゴリの problem list の項目は 1 つの規則で突き合わせる
(`output/fhir_r4/conditions/primary_ref.py` の `is_general_code`・`_matching_chronic_index`・
`specific_problem_code`)。コードは、3 文字カテゴリそのもの (`N18`) か、unspecified の
`.9` (`F32.9`) のとき一般形。

| 受診のコード | problem list | 結果 |
|---|---|---|
| 一般形 (`I50.9`, `N18`) | 同じコード、または同じ系統のコード | その problem list の Condition についての受診。入院・外来の参照はそれを指し、項目の方が詳細 (`N18.6`, `F32.2`) なら受診理由もそのコードを名乗る (Issue #4879) |
| 詳細 (`J44.1`, `F32.2`, `E11.10`, `N18.3`) | 一般形の項目 (`J44`, `F32`, `E11`, `N18`) | 受診は受診自身のコードの Condition を持つ。`Encounter.diagnosis` (退院時診断)・`reasonReference`・処置・オーダ・記録の参照はそれを指し、入院時診断用の Condition は増えない |

problem list の項目はそのまま残る。詳細な受診コードがどの種類の Condition かは
`reference_data/visit_diagnosis_refinement.yaml` で決める。*エピソード* (既定。COPD 急性増悪
`J44.1`、重症のうつ病エピソード `F32.2`、ケトアシドーシス `E11.10`。入院の終了で resolved) か、
続いている病気の*絞り込み* (CKD の stage `N18.x`、糖尿病の慢性合併症 `E11.2`〜`E11.5`、心不全の型
`I50`、慢性虚血性心疾患 `I25`、心房細動の型 `I48`。入院後も active のまま)。`refines_problem`
には病気の持続する状態を表す接頭辞だけを足す。Condition のコードは 1 つなので problem list の
項目は付け替えない (末期腎不全の problem と同じ理由、Issue #4648)。テスト:
`tests/unit/output/test_specific_visit_diagnosis_4891.py`。

## `Encounter.diagnosis` はコードと役割ごとに 1 件 (Issue #4911)

`_set_diagnoses` (`output/fhir_r4/encounters/encounter.py`) は、国のコード体系に変換した後の
コードを見て、コードと役割ごとに 1 件だけ載せる。退院時診断のコードが problem list に別の元コードで
も入っている場合 (ICD-10-CM の M54.50 と M54.59 は JP でどちらも M54.5) は退院時診断としてだけ
載せる。退院時診断または併存症の、より詳細なコード (`F32.2`・`J44.1`・`E11.10`・`J45.901`) の隣に
ある一般形の併存症 (`primary_ref.py` の `generalises`。`F32.9`・`J44.9`・`E11.9`・unspecified の
`J45.909`) は載せない (problem list には残る)。入院時診断が一般形 (`A41.9`)、退院時診断が詳細
(`A41.81`) の組は、役割が違い、入院中に診断が詳しくなったものなので両方載せる。載せないのは
problem list の併存症だけなので、encounter-diagnosis の Condition はすべて Encounter から参照された
まま (Issue #3597)。テスト: `tests/unit/output/test_encounter_diagnosis_roles.py`。

## ディレクトリ構造

```
clinosim/modules/diagnosis/
  __init__.py                    空
  engine.py                      initialize_differential + update_differential + get_current_diagnosis_code
  nonspecific_codes.py           Issue #551 named ICD-10 fallback 定数
  _diagnosis_thresholds.py       working / confirmed cutoff + age prior + neutral LR fallback (Issue #637)
  lab_derived_dx.py              POST_ENCOUNTER enricher: Creatinine peak -> N17.9 working dx (Issue #1326)
  visit_diagnosis_refinement.py  visit_code_refines_problem: 上記 YAML を読む (Issue #4891)
  sex_gating.py                  ICD-10 性別ゲート: is_sex_locked_for、select_sex_compatible_dx_code、SexRestrictionRules (Issue #947)
  reference_data/
    builtin_differentials.yaml   built-in 差別ライブラリ
    icd10_sex_restrictions.yaml  片方の性別にロックされた ICD-10 code (sex_gating.py)
    organism_pneumonia_codes.yaml  肺炎の分離菌 (SNOMED 菌種) -> J13 / J14 / J15.x (Issue #3645)
    visit_diagnosis_refinement.yaml  problem list の一般形の項目の横の詳細な受診コードが、エピソードか病気の絞り込みか (visit_diagnosis_refinement.py、Issue #4891)
    organism_sepsis_codes.yaml     敗血症の血液培養分離菌 -> A40.x / A41.x (分離菌なしは A41.9。黄色ブドウ球菌はセファゾリン感受性で A41.01 / A41.02) (Issue #3833)
  SPEC.md                        拡張設計参考 (runtime data ではない)
```

**`enricher.py` / `audit.py` は存在しない** (enricher 1 本は
`lab_derived_dx.py` にある)。

## Enricher 配線

差別診断 engine は encounter simulator が imperative に呼ぶ。
`register_builtin_enrichers`
([`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)) は
本モジュールから enricher を 1 本登録する:

| Name | Stage | Order | Seed offset |
| --- | --- | --- | --- |
| `lab_derived_dx` | `POST_ENCOUNTER` | 94 (`nursing_assignment` と同順、name 順で先に走る) | なし (RNG-free) |

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | 入院時に `initialize_differential`、退院時に `get_current_diagnosis_code`。 |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | 新規 observation ごとに `update_differential`。 |
| FHIR Condition / Encounter / Procedure emit | [`clinosim/modules/output/fhir_r4/`](../output/fhir_r4/) (`conditions/conditions.py`、`encounters/encounter.py`、`procedures/procedures.py`、`procedures/oxygen_therapy.py`、`lib/inline_bb.py`) | `is_visit_reason_zcode` / `is_never_principal_dx` / `encounter_primary_dx_code` で gate。 |
| FHIR Condition emit | `conditions/conditions.py` の `working_diagnoses` walker | `lab_derived_dx` が追記した N17.9 entry を Condition 化。 |
| Wall-clock sentinel test | [`tests/unit/types/test_wallclock_sentinel_defaults.py`](../../../tests/unit/types/test_wallclock_sentinel_defaults.py) | `DifferentialDiagnosis` sentinel default を import。 |

## テスト

```bash
pytest tests/unit -k "diagnosis or r05_cough" -q
```

個別ファイル:

- [`tests/unit/modules/diagnosis/test_diagnosis.py`](../../../tests/unit/modules/diagnosis/test_diagnosis.py)
  — `initialize_differential` + `update_differential` 挙動。
- [`tests/unit/codes/test_diagnosis_code_coverage.py`](../../../tests/unit/codes/test_diagnosis_code_coverage.py)
  — 差別 ICD code coverage。
- [`tests/unit/codes/test_diagnosis_code_mapping.py`](../../../tests/unit/codes/test_diagnosis_code_mapping.py)
  — code → display mapping。
- [`tests/unit/modules/clinical_course/test_diagnosis_feedback.py`](../../../tests/unit/modules/clinical_course/test_diagnosis_feedback.py)
  — [`clinosim.modules.clinical_course`](../clinical_course/README.ja.md)
  への diagnosis feedback (cross-module integration)。
- [`tests/unit/types/test_types_diagnosis.py`](../../../tests/unit/types/test_types_diagnosis.py)
  — dataclass shape。
- [`tests/unit/simulator/test_r05_cough_not_wrong_diagnosis.py`](../../../tests/unit/simulator/test_r05_cough_not_wrong_diagnosis.py)
  — Issue #551 guard: `R05` (咳) が古い sentinel との単純比較で
  誤診扱いされないことを保証。
- [`tests/unit/modules/diagnosis/test_sex_gating.py`](../../../tests/unit/modules/diagnosis/test_sex_gating.py)
  と [`test_sex_gating_home.py`](../../../tests/unit/modules/diagnosis/test_sex_gating_home.py)
  — 性別ゲートと、`clinosim.simulator` 無しでの import。
- [`tests/unit/modules/diagnosis/test_sex_restriction_yaml_model.py`](../../../tests/unit/modules/diagnosis/test_sex_restriction_yaml_model.py)
  — `icd10_sex_restrictions.yaml` と model が未知 key を拒否する。
- [`tests/unit/modules/diagnosis/test_lab_derived_dx_1326.py`](../../../tests/unit/modules/diagnosis/test_lab_derived_dx_1326.py)
  — `lab_derived_dx` enricher。
- `tests/unit/output/test_fhir_condition_zcode_visit_reason_916.py`、
  `test_principal_dx_ranking_2157.py`、
  `test_fhir_encounter_reason_code_per_encounter_1215.py` —
  FHIR emit 層での `nonspecific_codes` predicate。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
