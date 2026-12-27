# `fhir_r4/` — FHIR R4 出力 subsystem

## 概要

生成 CIF から FHIR R4 Bulk-Data NDJSON を emit する (AD-31 —
resource type ごとに 1 NDJSON + `manifest.json`、per-encounter
Bundle wrapping は行わない)。AD-56 の
`register_bundle_builder` / `_BUNDLE_BUILDERS` plug-in 面、domain 別
resource builder (8 臨床 domain subpackage)、共有 FHIR fragment
helper (`lib/`)、timestamp / JP-CLINS profile / specimen / bundle
strip を最終化する post-processing pipeline (`post_process/`) を所有。

`convert_cif_to_fhir` が top-level entry で、全 downstream adapter
がこれを呼ぶ (built-in `FhirR4Adapter` in
[`../adapters_builtin.py`](../adapters_builtin.py) は wrap する)。

## Scope

- **In scope**: `_BUNDLE_BUILDERS` registry + `register_bundle_builder`
  + `available_builders`; `convert_cif_to_fhir` orchestrator
  (`CIFReader` で CIF を read、患者を walk、全 builder を呼び出し、
  post-processing を適用、resource type ごとに NDJSON + manifest を
  書く);`_build_bundle` fan-out;`_fhir_id_is_spec_valid` guard;
  `_sort_ndjson_by_id_inplace` write 後 sort;8 臨床 domain
  subpackage (`assessments/`, `conditions/`, `demographics/`, `documents/`,
  `encounters/`, `labs/`, `medications/`, `procedures/`);共有
  library (`lib/`);post-processing pipeline
  (`post_process/`)。
- **Out of scope**: CIF 生成本体;adapter registry
  ([`../adapter.py`](../adapter.py));CIF writer / reader
  ([`../cif_writer.py`](../cif_writer.py) +
  [`../cif_reader.py`](../cif_reader.py));JSON serialization
  (Python `json` に委譲)。

## Public API

```python
from clinosim.modules.output.fhir_r4 import (
    convert_cif_to_fhir,             # (cif_dir, output_dir, country, narrative_version="current") -> None
    register_bundle_builder,         # (fn) — AD-56 plug-in 登録
    available_builders,              # () -> list[str] 登録 builder 名
)
from clinosim.modules.output.fhir_r4.lib.context import (
    BundleContext,                   # 各 _bb_* builder に渡される dataclass
)
from clinosim.modules.output.fhir_r4.lib.common import (
    entry,                           # (resource) -> Bundle entry dict
    survey_category,                 # (lang) -> [{coding: [...]}] survey category CodeableConcept
)
from clinosim.modules.output.fhir_r4.lib.ecs_extensions import (
    build_ecs_institution_extension, # JP JP_Organization_eCS institution
    build_ecs_department_extension,
    attach_ecs_institutional_extensions,
)
```

`fhir_r4/__init__.py` の `__all__` は上の public 3 名と、test 用に
`builder.py` から再 export する private 名
(`_AFTER_DEATH_ALLOWED_RESOURCE_TYPES`,
`_AFTER_DEATH_START_GATED_RESOURCE_TYPES`, `_BUNDLE_BUILDERS`,
`_POST_SNAPSHOT_ALLOWED_RESOURCE_TYPES`, `_build_bundle`,
`_drop_entries_after_death`, `_drop_entries_after_snapshot`,
`_fhir_id_is_spec_valid` — NDJSON writer の id guard)。死亡後の除外は
ガードであり、死亡後に終わる Encounter が残る場合も `period.end` は完全な
dateTime (死亡時刻、なければ死亡日の末尾) とし、`classHistory` / `location`
の期間も同様に切る (Issue #3633)。`lib/` の各
helper module はそれぞれ自前の `__all__` を持つ
([`lib/README.ja.md`](lib/README.ja.md) 参照)。

全 `_bb_*` bundle-builder 関数は同 signature:
`_bb_<resource>(ctx: BundleContext) -> list[dict]`。default registry
は 59 builder: 8 domain subpackage に 40 (US 出力のみの Goal / CarePlan builder (Issue #4830) と健康状態評価 builder 2 つ (Issue #4831) を含む)、`lib/inline_bb.py` に 11
(Patient, Coverage, Encounter, Condition, Occupation, vitals,
MedicationRequest / 退院時 MedicationRequest, MedicationAdministration,
Procedure, Practitioner)、
[`clinosim/modules/newborn/fhir_emit.py`](../../newborn/fhir_emit.py)
に新生児 builder 8。domain README file が family 別 builder を列挙する。

## 決定論

- FHIR emit は既生成 CIF に対する純粋 serialization。RNG 未使用、
  `ENRICHER_SEED_OFFSETS` にも未登録。
- **byte-identity 契約** (AD-31 + AD-16):
  `(cif_dir, country, narrative_version)` タプル固定で run 間の
  NDJSON が byte-identical。
- `_sort_ndjson_by_id_inplace` が書込後 NDJSON を resource id で
  sort し、traversal 順に関係なく line 順を決定論化する。
- `_fhir_id_is_spec_valid` が FHIR spec の 64 文字 id +
  `[A-Za-z0-9\-\.]` character class を `convert_cif_to_fhir` の
  NDJSON writer で検査する。fail-soft (不正 id は resource type 別に
  count して warning log、write 自体は継続)。

## 依存

- `clinosim.countries` — `lang_for` (個別 builder では
  `clinosim.modules._shared` の helper も)。
- `clinosim.country_profile` — 各 finishing pass と profile 構造は、国が対象の
  FHIR profile を適用する (`profile.uses("jp_core" | "jp_clins" | "jp_echeckup" | "us_core")`)
  ときだけ動く (Issue #3203)。
- `clinosim.modules.output.cif_reader` — 構造化 + narrative-version
  merge 済み CIF load 用 `CIFReader`。
- `clinosim.codes` — code-system URI + 表示 lookup。
- `clinosim.locale.loader` — locale scope の code-mapping YAML。
- `clinosim.modules.newborn.fhir_emit` — registry 内の 7 つの
  `_bb_newborn_*` builder。
- `clinosim.log` — export 進捗 event。
- 各 domain subpackage は `lib.context.BundleContext` + 共有 fragment
  helper を import。`lib/common.py` 自体は domain を import しないが、
  `lib/inline_bb.py` は domain subpackage の builder helper を import するため、
  `lib/` 全体は leaf ではない。
- `heapq`, `json`, `os`, `re`, `tempfile`, `uuid` — 標準ライブラリ
  (serialization + 外部 merge による NDJSON sort)。

## 定数と設定

- **Bundle-builder registry** — `builder.py` の
  `_BUNDLE_BUILDERS: list[Callable]` (`__init__.py` が再 export)。
  list 順 = emission 順。`_build_bundle` が使う全 `_bb_*` builder が
  module top で import され list に並ぶ。import 時 assert が `_bb_`
  prefix を強制。`register_bundle_builder` は file 編集なしで新
  builder を末尾追加し (AD-56)、`_bb_` prefix でない名前は
  `ValueError`、同名関数は重複登録しない。
- **FHIR resource-id 形状**: id scheme は各 builder が所有 (例:
  `allergy-{patient_id}-{nn}`、`loc-ward-{ward}`、`sr-…`、`doc-…`。
  `lib/ids.py` が opaque id を導出)。ID prefix 定数は所有 module 側
  ([`clinosim.modules.document`](../../document/README.ja.md) の
  `DOC_REFERENCE_ID_PREFIX` 等、`labs/service_request.py` の
  `SR_ID_PREFIX` / `PLACER_ORDER_NUMBER_SYSTEM` 等)。
- **`BundleContext`** (`lib/context.py`): 各 `_bb_*` builder に
  渡される read-only context。field: `record`, `country`,
  `roster_map`, `hospital_config`, `patient_data`, `patient_id`,
  `is_readmission`, `prior_encounter_id`, `primary_dx_code`,
  `admit_dx_code`, `admit_dx_system`, `primary_enc_id`,
  `patient_sex`, `encounter_resource_index`, `snapshot_date`,
  `emitted_mr_ids`。
- **JP-CLINS extension** (`lib/ecs_extensions.py`):
  `build_ecs_institution_extension`,
  `build_ecs_department_extension`,
  `attach_ecs_institutional_extensions` — JP-CLINS Composition
  profile が要求する eCS (electronic Clinical Statement)
  institution / department extension。
- **Post-processing pipeline** ([`post_process/`](post_process/README.ja.md))
  — bundle-level pipeline (Issue #556): timestamp
  正規化、JP-CLINS profile URI、specimen 合成、strip pass。

## 生成 narrative

`post_process/narrative.py` は、`text` を持たない resource に 1 行の生成 narrative を
書き出し時に付ける (`builder.py::write`。唯一のシリアライズ箇所なので builder 個別の
修正は不要)。`text.status` は `generated`、`text.div` は XHTML 名前空間の `<div>` 内の
エスケープ済み `<p>` 1 つで、resource type・名称または主コードの display・`subject`
参照・日付 1 つ・status を並べる (例: `Observation; Heart rate; subject Patient/p1; 2026-03-01T10:00:00Z; status final`)。
既存の `text` (CarePlan, Goal, 文書) は上書きしない。出力は決定的。FHIR の best-practice
規則 dom-6 への対応である。

判断 (5 軸): データ品質・モジュール責務の面で builder 個別でなく writer での単一汎用生成を選ぶ。
臨床・時間整合は、resource が既に持つ項目を言い直すだけで何も創作しないため保たれる。
統計はコホート不変。対象国は `reference_data/generated-narrative.yaml` で **US のみ**。
文は英語で FHIR 要素名から作るため、日本語の EHR 文言が必要な JP は変更しない。
JP の 108 resource サンプル (JP-CLINS 1.13.0 と JP-eCheckup 1.7.0 を読み込み、`-locale en-US`)
で測ると、英語 narrative を付けると dom-6 警告 108 件が 0 になり、エラー 23 件は同一のままである。
日本語の生成器ができるまで JP は対象外とする。
US コホート
(`-p 300 -s 300 --start 2026-01-01 --end 2026-06-30`) で NDJSON は 12.6 % 増 (48.7 MB から 54.9 MB)。

## ディレクトリ構造

```
clinosim/modules/output/fhir_r4/
  __init__.py                        薄い再 export facade (public + back-compat private 名)
  builder.py                         convert_cif_to_fhir + _BUNDLE_BUILDERS registry + _build_bundle + snapshot / death reconciliation + NDJSON sort
  lib/                               共有 FHIR fragment helper (common / context / dosage / ecs_extensions / fhir_time / localization / reference_data / inline_bb / generator_metadata / ids / ed_reattribution)
  demographics/                      Patient / RelatedPerson / Practitioner / FamilyMemberHistory / smoking + alcohol Observation
  encounters/                        Encounter / CareTeam / CareLevel / Location + Organization (facility) / Endpoint
  medications/                       MedicationRequest + MedicationAdministration
  labs/                              Observation (lab + vitals) / DiagnosticReport / ServiceRequest / microbiology / ImagingStudy / blood_type / anthropometrics / stage_scale_observations / _reference_ranges / coding_package + coding_strategy
  procedures/                        Procedure / Immunization / Device + DeviceUseStatement / nursing (survey Observation) / oxygen_therapy
  conditions/                        Condition / AllergyIntolerance / ClinicalImpression / HAI Condition / CodeStatus (custom Observation) / advance directives (US) / primary_ref
  documents/                         Composition / DocumentReference / DocumentReference (checkup / eCheckup) / imaging_report / referral_orgs / jp_clins/ (文書別 JP-CLINS section builder)
  medications/dispense.py            US Core MedicationDispense pass (pharmacy fills of the take-home prescriptions + patient-reported adherence; US only; see medications/README)
  assessments/                       US Core 健康状態評価: SDOH / PHQ-9 / 運動 / 障害のスクリーニング (QuestionnaireResponse + Observation) と妊娠状態・妊娠意図 (US のみ。README 参照)
  provenance/                        US Core Provenance pass (author / role / time / organization of the clinical records; US only; see its README)
  post_process/                      bundle-level pipeline (datetime 正規化 / profile / specimen / strip / populate)
  reference_data/                    FHIR 層 yaml: us-medication-dispense (medications/dispense.py) + clinosim-drug-dosing-conventions + mhlw-ecs-non-oral-route-markers + jp-medication-dosage-ecs (post_process/populate.py)、evaluation-orders (labs/service_request.py) + provenance-authorship (provenance/) + implant-devices (procedures/) + advance-directives and care-goals (conditions/, care-goals also encounters/) + health-assessments (assessments/) + encounter_visit_type (encounters/) + generated-narrative (生成した `text` 要約を付ける国) + emitted-text-notation (lib/text_notation.py)、procedure-category (procedures/)、sig-dose-amounts と dispense-quantity-units (lib/sig_dose.py、lib/supply.py); 各ファイルの冒頭ヘッダに内容を記載
```

## FHIR resource → domain mapping (canonical 表)

| FHIR resource | Domain module |
| --- | --- |
| Patient | `demographics/patient.py` (registry entry `_bb_patient` は `lib/inline_bb.py`) |
| Coverage | `lib/inline_bb.py` (`_bb_coverage`) |
| Observation (occupation) | `lib/inline_bb.py` (`_bb_occupation`) |
| Practitioner + PractitionerRole | `demographics/practitioner.py` |
| RelatedPerson (緊急連絡先) | `demographics/related_person.py` |
| FamilyMemberHistory | `demographics/family_history.py` |
| Observation (smoking / alcohol / social) | `demographics/smoking_alcohol.py` |
| Encounter | `encounters/encounter.py` |
| CareTeam | `encounters/care_team.py` |
| CareLevel (custom `jp-care-level` Observation) | `encounters/care_level.py` |
| Location + Organization | `encounters/facility.py` |
| Endpoint | `encounters/endpoint.py` |
| MedicationRequest + MedicationAdministration | `medications/medications.py` (registry entry は `lib/inline_bb.py`) |
| MedicationStatement (保留中の在宅薬) | `medications/held_statement.py` |
| Observation (lab + vitals) | `labs/observations.py` (`_bb_vitals` registry entry は `lib/inline_bb.py`) |
| Observation (身長 / 体重 / BMI / 頭囲) | `labs/anthropometrics.py` |
| Observation (慢性疾患 stage scale) | `labs/stage_scale_observations.py` |
| 新生児 Apgar / bilirubin / CCHD Observation、代謝スクリーニング ServiceRequest / Specimen / Observation / DiagnosticReport | [`clinosim/modules/newborn/fhir_emit.py`](../../newborn/fhir_emit.py) |
| DiagnosticReport | `labs/diagnostic_report.py` |
| ServiceRequest | `labs/service_request.py` |
| Observation (microbiology) | `labs/microbiology.py` |
| ImagingStudy | `labs/imaging_study.py` |
| Observation (ABO + RhD) | `labs/blood_type.py` |
| — (JP-CLINS lab code loader) | `labs/coding_package.py` |
| — (JP-CLINS lab code dispatch) | `labs/coding_strategy.py` |
| Procedure | `procedures/procedures.py` (registry entry `_bb_procedures` は `lib/inline_bb.py`) |
| Procedure (酸素療法 session) | `procedures/oxygen_therapy.py` |
| Immunization | `procedures/immunization.py` |
| MedicationDispense (US only) | `medications/dispense.py` (`build_medication_dispense_resources`, called by `_build_bundle` after the death and snapshot gates, before Provenance; not a `_bb_*` builder) |
| QuestionnaireResponse + screening Observation (US only) | `assessments/screening.py` (`_bb_screening_assessments`) |
| Observation (pregnancy status / intent, US only) | `assessments/pregnancy.py` (`_bb_pregnancy_assessments`) |
| Provenance (US only) | `provenance/builder.py` (`build_provenance_resources`, called by `_build_bundle` after the death and snapshot gates; not a `_bb_*` builder) |
| Device + DeviceUseStatement | `procedures/device.py` |
| Observation (nursing flowsheet) | `procedures/nursing.py` |
| Condition (primary + secondary + chronic) | `conditions/conditions.py` |
| AllergyIntolerance | `conditions/allergy_intolerance.py` |
| ClinicalImpression | `conditions/clinical_impression.py` |
| Condition (HAI) | `conditions/hai.py` |
| CodeStatus (custom Observation) | `conditions/code_status.py` |
| Advance directive DocumentReference, ADI / treatment-preference / care-experience Observations, portable-medical-order ServiceRequest (US) | `conditions/advance_directive_resources.py` |
| Composition | `documents/composition.py` |
| DocumentReference | `documents/documents.py` |
| DocumentReference (checkup / eCheckup) | `documents/document_reference_checkup.py` |
| Composition (画像検査報告書) | `documents/imaging_report.py` |

### 受診は problem list より粗いコードを出さない (Issue #4879)

受診が病名を一般形のコード (`N18` のような 3 文字カテゴリ、または `F32.9` のような unspecified の `.9`) で表し、problem list に同じ系統のより詳細なコード (透析患者の `N18.6` / JP `N18.5`、`F32.2`) がある場合、その受診はその problem のものであり、より粗い新しい診断ではない。規則は `primary_ref.specific_problem_code` の 1 つで、`Encounter.reasonCode` は problem list のコードを持ち、`needs_admission_diagnosis_condition` (Condition 側と Encounter 側の両方が読む) は追加の入院時診断 Condition を出さない。受診コード自体が詳細なもの (`J44` の横の `J44.1`) は一般形の項目にまとめず (Issue #4891)、固有の Condition を持ち、退院時診断などその入院の参照はそれを指す。エピソード (退院で resolved) か続いている病気の絞り込み (active のまま) かは `visit_diagnosis_refinement.yaml` で決める。同じ入院の入院時診断を最終診断が絞り込む場合 (入院時 `A41.9`、退院時 `A41.59` の敗血症) は、入院時と退院時の役割なので残る。

ED 経由の入院の入院時診断 Condition は ED 到着時刻から始まる (`onsetDateTime`、入院時刻ではない)ので、ED で出したオーダーが、その理由に挙げた Condition より前の日付にならない。`recordedDate` は入院時刻のまま (Issue #4909)。


## Enricher 配線

該当なし — serialization 層で enricher ではない。
`register_builtin_enrichers` に登録なく、`ENRICHER_SEED_OFFSETS`
にも seed 未登録。

## 使用コードカタログ

`convert_cif_to_fhir` は書き出す全リソースを `UsedCodesCatalog` ([`lib/used_codes.py`](lib/used_codes.py)) に渡し、エクスポート完了後に出力ディレクトリの隣 (内側ではない) へ `catalog/codes-used.ndjson` を書いて、そのパスを `cif/metadata.json` の `used_codes_catalog` に記録する。蓄積器は出力されたリソースを読むだけで、`(kind, system, code[, route])` ごとに 1 エントリと患者 ID (整数に intern) の集合だけを持ち、出力内容は変えない (`fhir_r4/` の NDJSON は有無でバイト一致)。1 コード 1 行: `kind`、`resource`、`element`、`system`、`code`、`display`、`count`、`patients`、および kind ごとにリソースが述べている属性 (医薬品の投与経路と用量単位、Observation の値型・単位・基準範囲・検体・component、画像の modality と部位、依頼の category、観察値が答えている Observation のコード)。包括 kind が 2 つある: `coded-element` (専用の kind を持たない element の全 Coding を FHIR パスで載せる。extension を含む。固定 FHIR 値セットに束縛された状態系の element `FIXED_VALUE_SET_ELEMENTS` を除く) と `unit` (Quantity の UCUM コードを element ごとに載せる)。リリースが新しいコード付き element を加えても、カタログを変更せずに載る。kind と出所の表は [`docs/reference/output-formats.ja.md`](../../../../docs/reference/output-formats.ja.md) (「使用コードカタログ」)。テストは `tests/unit/output/test_used_codes_catalog_3762.py` と `tests/integration/test_used_codes_catalog_3762.py` (カタログとデータ全走査を双方向で照合、US/JP)、`tests/unit/output/test_used_codes_catch_all_5128.py` と `tests/integration/test_used_codes_complete_5128.py` (US と JP のデータセットの全 coding と UCUM 単位がカタログにある)。

`release_catalog.py` は release 側の対応物を作る: `clinosim catalog-codes --country US|JP` (`simulator/cli_catalog_codes.py`) が、バージョンが出力しうる全コードを同じ行形式 (`count` と `patients` なし) で一覧する。参照データは builder が解決に使う関数 (`_resolve_medication_concept`、`build_route_concept`、`_build_lab_observation`、`resolve_culture_code`、`dual_slot_concept`、コード体系レジストリ。依頼・報告・受診・関係・観察値・部位・経路の kind は `release_catalog_coded.py` にあり、依頼・報告・受診・アセスメントの builder と表を呼ぶ) を通して解決し、各コードを最小のリソースにして `_finalize_resource` に通し、同じ `UsedCodesCatalog` に渡す。結果は上界 (薬剤名は全ての指示経路と組で載り、各指示は `MedicationAdministration` と (US では) `MedicationDispense` としても、各診断コードは `Encounter`・`Procedure`・`MedicationAdministration` の `reasonCode` としても渡される)。包括 kind の `coded-element` はリリースでは列挙できない (extension や単独の coding が現れうるすべての element があるため) ので、リリースはそのリソースが持つ分だけを載せ、部分集合テストはこの kind を除く。`unit` を含む他の kind は部分集合の不変条件を保つ。`unit` の行は `release_catalog_units.py` が固定の参照データ (検査項目の単位、バイタルサインの定義、プロトコルの用量テキスト、点滴の既定、診療目標) から、builder が Quantity を書くすべての element について載せる。release workflow は US と JP のファイルを添付し、前リリースとの差 (`diff_catalogs`) をリリースノートに追記する。テスト: `tests/integration/test_release_catalog_subset_3763.py` (データセットの使用コードが部分集合になる、US と JP)。

## US Core プロファイル宣言

US の resource は、満たす US Core 9.0.0 のプロファイルを `meta.profile` に宣言し、満たさないものは宣言しない。登録先は [`fhir-profiles-us-core.yaml`](../../../codes/data/fhir-profiles-us-core.yaml): `profiles` (resource 型ごとに 1 つ)、`dispatch` (Observation・DiagnosticReport・DocumentReference の category / code 規則)、`variants` (バイタルサインなど builder 自身が宣言するもの)、`exclusions` (US Core に profile があるが宣言しない型とその理由)。`_apply_us_core_profile` が仕上げ段で前の 2 つを適用し、builder が宣言済みの profile は保つ。宣言は、HL7 validator 7.0.9 (`-ig hl7.fhir.us.core#9.0.0`、各グループ 30 件) でその profile を付けてエラー 0 を確認した場合のみ。ガード: `tests/unit/output/test_us_core_profile_declarations_4827.py` (US Core の全 resource 型が宣言済みか、理由付きで除外)、`tests/integration/test_us_core_profile_declarations_4827.py` (US コホート)。

| Resource | Profile | 宣言 |
|---|---|---|
| Observation、category laboratory (検査結果・微生物) | `us-core-observation-lab` | あり |
| Observation、喫煙状況 (LOINC 72166-2) | `us-core-smokingstatus` | あり |
| Observation、職業 (11341-5) | `us-core-observation-occupation` | あり |
| Observation、飲酒歴・無呼吸低呼吸指数・24 時間水分量・蘇生処置の状態 | `us-core-simple-observation` | あり |
| Observation、survey (GCS・NEWS2・Braden・PHQ-9 など) | `us-core-observation-screening-assessment` | あり |
| DiagnosticReport、category LAB (微生物報告は LAB と MB を併記) | `us-core-diagnosticreport-lab` | あり |
| DiagnosticReport、放射線報告・質問票スコア報告 | `us-core-diagnosticreport-note` | あり |
| DocumentReference、臨床ノート | `us-core-documentreference` | あり |
| CareTeam・FamilyMemberHistory・PractitionerRole・ServiceRequest・Specimen | `us-core-<型名の小文字>` | あり |
| Device、埋込でないもの (輸液ポンプ・カテーテル・人工呼吸器) | `us-core-device` | なし: この profile は UDI を持つ埋込機器のもので、埋込機器のみ宣言する |
| Medication | `us-core-medication` | なし: Medication resource は出力しない (薬は `MedicationRequest.medicationCodeableConcept`) |
| Composition・ClinicalImpression・DeviceUseStatement・Endpoint・ImagingStudy・MedicationAdministration | なし | US Core に profile がない |

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| Built-in FHIR adapter | [`../adapters_builtin.py`](../adapters_builtin.py) (`FhirR4Adapter.convert`) | AD-58 registry のため `convert_cif_to_fhir` を wrap。 |
| Downstream tools | (外部) | Bulk Data Access spec に沿った NDJSON + manifest.json — HAPI FHIR, InferNo 等。 |

## テスト

```bash
pytest tests/unit -k "fhir or output" -q
pytest tests/integration -k "fhir or export or servicerequest_chain or document_chain or hai_susceptibility" -q
```

各 domain subpackage は独自の README + test を持つ。audit run
(`clinosim audit run`) は AD-60 module audit plug-in (hai /
antibiotic / order / imaging / document / triage) を exercise し、
その一部が FHIR emission 契約を cross-verify する。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
