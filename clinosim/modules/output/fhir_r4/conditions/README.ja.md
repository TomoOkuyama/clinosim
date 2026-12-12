# `fhir_r4/conditions/` — Condition / AllergyIntolerance / ClinicalImpression / HAI / CodeStatus builder

## 概要

「condition + clinical impression」ファミリの FHIR R4 resource
全てを emit する: `Condition` (primary + secondary + chronic + HAI)、
`AllergyIntolerance`、`ClinicalImpression`、CodeStatus survey
`Observation` (custom SNOMED 蘇生方針)。加えて全下流 builder が使う
**canonical primary-Condition reference resolver**
(`primary_ref.primary_condition_ref`) を所有し、
Encounter.reasonReference / diagnosis[].condition、Procedure /
MedicationRequest の reasonReference 等が encounter primary reason
に対して常に同じ `Condition.id` を指すことを保証する。

## Scope

- **In scope**: `_build_conditions` (primary + secondary + chronic
  Condition builder。registry wrapper `_bb_conditions` は
  [`../lib/inline_bb.py`](../lib/inline_bb.py)。急性期脳卒中入院の主病名・入院時
  Condition は `onsetDateTime` を `Encounter.last_known_well` から取り、
  `recordedDate` は入院時刻のまま、`_apply_last_known_well`、Issue #3558)、`_bb_allergy_intolerances`、
  `_bb_clinical_impressions`、`_bb_hai_conditions`
  (`extensions["hai"]` 由来 HAI Condition)、`_bb_code_status`
  (custom survey `Observation`、JP encounter は
  `meta.profile = JP_Observation_Common`)、`primary_condition_ref`
  + `primary_condition_ref_from_codes` + `is_chronic_primary` +
  `_matching_chronic_index` + `_icd_base` (canonical
  primary-Condition resolver)、`_ecs_diagnosis_type_extension`,
  `_bodysite_for`, `_jfagy_coding_for_category` (JP 固有 fragment
  builder)。
- **Out of scope**: `Immunization` (これは
  [`../procedures/immunization.py`](../procedures/immunization.py)
  に住み、conditions/ ではない — immunization は臨床的には condition
  近縁だが FHIR 上は Procedure family)、condition / allergy /
  impression の **生成**
  ([`clinosim.modules.diagnosis`](../../../diagnosis/README.ja.md)、
  [`clinosim.modules.allergy`](../../../allergy/README.ja.md)、
  `ClinicalImpression` は
  [`clinosim.modules.document`](../../../document/README.ja.md)、
  HAI event は [`clinosim.modules.hai`](../../../hai/README.ja.md)、
  [`clinosim.modules.code_status`](../../../code_status/README.ja.md))、
  code registry 本体
  ([`clinosim/codes/`](../../../../codes/))。

## Public API

全 builder は親 facade (`_BUNDLE_BUILDERS` in
[`../builder.py`](../builder.py)) に登録済み。外部 caller が直接
import することは稀。builder 関数名:

```python
from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions  # (record, patient_id, country) -> list[dict]
from clinosim.modules.output.fhir_r4.lib.inline_bb import _bb_conditions            # registry wrapper
from clinosim.modules.output.fhir_r4.conditions.allergy_intolerance import _bb_allergy_intolerances
from clinosim.modules.output.fhir_r4.conditions.clinical_impression import _bb_clinical_impressions
from clinosim.modules.output.fhir_r4.conditions.hai import _bb_hai_conditions
from clinosim.modules.output.fhir_r4.conditions.code_status import _bb_code_status

# Canonical primary-Condition resolver (他 resource family が import)
from clinosim.modules.output.fhir_r4.conditions.primary_ref import (
    primary_condition_ref,             # (record, patient_id, encounter_id) -> Condition.id
    primary_condition_ref_from_codes,  # (record, patient_id, encounter_id, primary_code, admission_code)
    is_chronic_primary,                # (record) -> bool  (encounter primary が慢性)
    chronic_condition_id,              # (patient_id, code, rank) -> opaque Condition.id
    encounter_primary_condition_id,    # (patient_id, encounter_id) -> opaque Condition.id
)
```

## 決定論

該当なし — 各 builder は入力 CIF record の純粋関数。RNG 未使用、
run 時刻依存も無し。親 facade が emit 済み NDJSON を resource id で
sort するため line 順は決定論的。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`、`countries.lang_for`。
- `clinosim.country_profile` — JP Core の `meta.profile` と JP-CLINS eCS の
  DiagnosisType extension は `profile.uses("jp_core" | "jp_clins")` で出し分ける
  (Issue #3145)。URL は `lib/profile_meta.py` から。
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — fragment helper
  (`system_coding`, `build_diagnosis_codeable_concept`,
  `infer_severity`, `map_diagnosis_code`, `severity_coding`,
  `to_fhir_date`, `survey_category`, `BundleContext`)。
- `clinosim.modules.output.fhir_r4.lib.localization` — JP 表示
  localisation helper。
- `clinosim.codes` — ICD-10 / ICD-10-CM / SNOMED / JP-Core
  `jp-core-*` code の `get_system_uri`, `system_key_for`, `lookup`。
- `clinosim.modules.output.fhir_r4.lib.ids` — opaque id 導出
  (`derive_opaque_id`, `structural_key_system`)。
- `..demographics.patient.patient_ref`、
  `..encounters.encounter.encounter_ref` — reference helper。
- `clinosim.modules.document` — `ALLERGY_ID_PREFIX`、
  `CLINICAL_IMPRESSION_ID_PREFIX`。
  `clinosim.modules.code_status.engine.load_reference`、
  `clinosim.modules.diagnosis.nonspecific_codes.is_visit_reason_zcode`、
  `clinosim.codes.snomed.snomed_for("stage", ...)`。
- `clinosim.modules.disease.protocol.load_all_disease_protocols` と
  `clinosim.codes.icd10.is_icd10_shaped` — `working_diagnoses[].disease_id`
  が疾患 id (入院中の新規発症) のときはその protocol の primary ICD コードで
  コード化する。ICD コードに解決できない値は Condition を出さず、ICD system に
  疾患キーが載ることはない (Issue #3028)。
- builder は CIF record を `get_attr_or_key` 経由で dict / 属性
  object として読み、`clinosim.types` の class は import しない。
- 親 `__init__.py` には依存しない (adapter facade への循環無し)。

## 定数と設定

- **Canonical primary-Condition resolver** (`primary_ref.py`) —
  single-source-of-truth ルール:
  - encounter の `clinical_diagnosis.discharge_diagnosis_code`
    (または admission-code fallback) を患者の
    `chronic_conditions[].code` と比較。完全一致を優先し、無ければ
    3 文字 ICD base が同じ最初の chronic に一致させる。
  - **一致** → 患者スコープの chronic Condition id (structural key
    `chronic-{patient_id}-{ICD コード}`、同じコードの項目の間では `-n{順位}`) を返す。別途
    encounter-primary Condition を emit すると row 重複や ICD 粒度
    drift (I50 vs I50.9) が発生する。
  - **不一致** → encounter スコープ id (structural key
    `{encounter_id}-primary`) を返す。
  - `_build_conditions` の重複排除は 3 文字カテゴリではなく、出力される
    (国別マップ後の) 完全コード単位 (Issue #3333)。同一患者の E11.65 /
    E11.311 / E11.42 は 3 件の Condition。JP で複数の元コードが同一の
    出力コードに写る場合のみ 1 件にまとまる。例外は E11.9 (合併症を伴わない):
    合併症 code E11.x と並べて出力しない (Issue #3873、`condition_mutex`)。
    他の慢性 Condition は index 由来の id を保ち、E11.9 の受診の主病名は
    合併症の Condition に解決される。
  - id は opaque (Issue #854): `_resolve_condition_id` により
    `cond-` + sha256(structural key) の先頭 12 hex。
  - encounter primary reason を参照する全下流 builder は必ず
    `primary_condition_ref` を呼び、参照が emit 済み同一
    `Condition.id` を指すよう保証する。
- **ICD-10 dispatch**: US は ICD-10-CM billable、JP は WHO ICD-10
  4 文字 (JP-Core convention)。mapping は
  [`clinosim/locale/jp/code_mapping_diagnosis.yaml`](../../../../locale/jp/code_mapping_diagnosis.yaml)。
- **Allergen coding**: SNOMED CT (アレルゲン + 反応 manifestation)。
  JP-CLINS 出力では `AllergyIntolerance.code` は代わりに allergens.yaml
  `country_codes.JP` のアレルゲン別 JFAGY コードを持つ (Issue #3128:
  JP_AllergyIntolerance_VS は JFAGY CodeSystem のみ。薬効群のアレルギーは
  JFAGY 医薬品ダミーコード)。`code.text` はアレルゲンの日本語名。
  アレルギー歴なし (NKA) は SNOMED CT のままで、eCS profile は宣言せず
  JP Core のみ。RxNorm coding は emit しない。
- **HAI coding**: ICD-10-CM (US billable) + WHO ICD-10 (JP) +
  SNOMED CT International — AGENTS.md の `dual-slot` 規約に沿う
  dual-code。
- **JP eCS diagnosis-type extension**: `_ecs_diagnosis_type_extension`
  が JP Condition に JP-CLINS `JP_Condition_eCS` の
  diagnosis-type extension (`principal`, `admitting`,
  `differential`, `clinical`) を emit する。
- **CodeStatus profile**: JP encounter は custom survey Observation
  に `meta.profile =
  "http://jpfhir.jp/fhir/core/StructureDefinition/JP_Observation_Common"`
  を付与する。

## ディレクトリ構造

```
clinosim/modules/output/fhir_r4/conditions/
  __init__.py                    namespace stub (builder は ../builder.py と ../lib/inline_bb.py が import)
  conditions.py                  _build_conditions (primary + secondary + chronic) + JP eCS diagnosis-type / bodySite helper
  allergy_intolerance.py         _bb_allergy_intolerances + JP fagy category coding
  clinical_impression.py         _bb_clinical_impressions
  hai.py                         _bb_hai_conditions (extensions["hai"] 由来)
  code_status.py                 _bb_code_status (custom survey Observation)
  primary_ref.py                 primary_condition_ref + is_chronic_primary + _icd_base + opaque Condition id helper (canonical resolver)
  care_goals.py                  慢性疾患の治療目標ルール (../reference_data/care-goals.yaml の型付き reader) + 目標の判定
  goal.py                        _bb_goals (US Core Goal) + chronic_problems (record の problem-list Condition)
```

## Goal と CarePlan (US Core 9.0.0, Issue #4830)

`goal.py` が US 出力の `Goal`、`../encounters/care_plan.py` が `CarePlan` を出力する
(`us-core-goal`, `us-core-careplan`; USCDI v6 の Goals と Care Plan)。どちらも
[`../reference_data/care-goals.yaml`](../reference_data/care-goals.yaml) のルールを `care_goals.py`
経由で読み、CIF record の事実だけを使う。乱数は引かず (RNG なし、CIF 変更なし)、JP 出力では
どちらも出さない (country profile が `us_core` を使う場合のみ builder が出力する)。

5 軸での設計判断:

- **データ品質**: 目標はすべて測定可能な目標値で、coded な measure (LOINC、tx.fhir.org $lookup で
  確認) と、UCUM 単位・comparator `<` の `detailQuantity` を持つ。数値の上限は読んだガイドラインに
  基づく: HbA1c < 7 % (ADA Standards of Care 2026 推奨 6.3a)、血圧 < 130/80 mmHg (2025 AHA/ACC 高血圧
  ガイドライン)、LDL コレステロール < 100 mg/dL (臨床的 ASCVD があれば < 55 mg/dL。2026 ACC/AHA
  脂質異常症ガイドライン)。禁煙・断酒の目標 (社会歴 Observation の健全な状態を目指す) は modelling
  choice で `basis: modelling-choice` と明記する。CarePlan の narrative (`text`、US Core must-support)
  は生成してエスケープする。category は FHIR `care-plan-category` value set の SNOMED CT (US Core の
  `assess-plan` CodeSystem は 9.0.0 で retired)。
- **臨床的整合**: 目標は record が持つ慢性疾患 (`codes/data/valuesets.yaml` の value set) の成人にだけ
  存在し、ASCVD 患者は一次予防の LDL 目標の代わりに二次予防の目標を持つ。計画の評価はその受診の
  HbA1c・血圧・LDL を目標と比べ (上限を厳密に下回る場合のみ達成。単位が違う値・値なしは「今回は測定
  なし」と書く)、計画には現在の処方 (入院は退院処方)、各目標の monitoring、
  `locale/shared/chronic_followup.yaml` の再診間隔を載せる。
- **時間的整合**: Goal は患者×ルールにつき 1 件、それを確立する record (その問題を持つ患者の最初の
  record。export の first-seen 表で、`Condition.recordedDate` と同じ日付) が出力する。`startDate` は
  その record の開始、`expressedBy` はその担当医。CarePlan は 1 encounter を覆う: `period` は
  encounter の期間、`status` は encounter 終了後は `completed` (過去の受診の計画は次の受診で閉じる。
  snapshot 時点で未終了なら `active`)、`intent` は `plan`。入院の計画は snapshot 前に生存退院した
  入院だけで、`created` は退院時刻。
- **モジュール責務**: ルールと判定はデータ + 純粋な reader (`care_goals.py`)、2 つの builder は
  シリアライズだけ。Goal / CarePlan は FHIR のみで CIF には持たないため、CIF reader に影響しない。
- **統計的整合**: 乱数は使わない。件数はコホートに従う (US `-p 300 -s 300` 2026 年 1-6 月: Goal 184、
  CarePlan 564 (うち退院計画 3))。CarePlan は慢性疾患の受診ごとに 1 件で、k 回受診した患者は計画 k 件
  とルールごとの Goal 1 件を持つ。

既知の単純化: Goal は `active` のまま (`achievementStatus` なし。患者の全 record をまたぐ最新値が必要
になる)。SDOH 目標は出さない (CIF に SDOH の needs / goal がない)。脂質ガイドラインの 10 年リスク層は
計算せず、最も緩い層を使い、臨床的 ASCVD を超高リスクの代わりにする。

## テスト

```bash
pytest tests/unit -k "condition or allergy_intolerance or clinical_impression or hai_condition or code_status" -q
pytest tests/integration -k "document_chain or hai" -q
```

audit run (`clinosim audit run --module hai` / `--module document`)
が本ファミリを間接的に exercise する — HAI Condition emit は `hai`
AD-60 plug-in で、ClinicalImpression + primary-Condition-ref 不変量
は `document` AD-60 plug-in (49-check lift_firing_proof) で guard
されている。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
