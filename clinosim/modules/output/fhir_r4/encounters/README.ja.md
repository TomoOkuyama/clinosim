# `fhir_r4/encounters/` — Encounter + CareTeam + CareLevel + facility + Endpoint builder

## 概要

encounter + 運用 context ファミリの FHIR R4 resource 全てを emit:
`Encounter`、`CareTeam` (主治医 + 主担当看護師 — AGENTS.md AD-64 の
2-name scope)、`Endpoint` (imaging study ごとの DICOM WADO base
URL)、`Location` + `Organization` (facility Bundle として FHIR
export 時に 1 回生成)、および JP `CareLevel` (要介護度) の custom social-history
`Observation`。

## Scope

- **In scope**: `_build_encounter` (root Encounter builder。ICU 転棟した入院の
  `classHistory` は ICU 区間を record の `icu_discharge_day` で終え、その後に
  病棟区間を加える、Issue #3555);
  `_bb_care_teams` + `_build_care_team` + `CARE_TEAM_ID_PREFIX =
  "careteam-"` + `care_team_fhir.category_display` (YAML) — 2-name scope
  契約 (`CareTeam.name` は出力言語のカテゴリ + 入院開始日
  `care_team_fhir.name_dated` で、encounter キーは含めない。キーは
  `identifier` にある、Issue #4760) (participant[0] = attending、participant[1] = nurse は
  `primary_nurse_id` 非空時のみ、participant[] は決して `[]` にしない);
  `_bb_endpoints` + `_build_endpoint` +
  `DICOM_WADO_RS_CONNECTION_TYPE = "dicom-wado-rs"` +
  `_DEFAULT_WADO_BASE_URL`;`_build_facility_bundle`
  (Location + Organization Bundle、コホート export 時に 1 度生成);
  `_bb_care_level` + `_CARE_LEVEL_LOINC` (LOINC 80391-6、
  `loinc-maps.yaml` から読む — JP `jp-care-level`
  valueCodeableConcept を持つ social-history Observation)。
- **Out of scope**: encounter の **シミュレーション**
  ([`clinosim.simulator`](../../../../simulator/));facility 運用状態
  model ([`clinosim.modules.facility`](../../../facility/README.ja.md));
  staff roster + `assign_staff` dispatch
  ([`clinosim.modules.staff`](../../../staff/README.ja.md));`Endpoint`
  が参照する `ImagingStudy` を生成する imaging chain
  ([`clinosim.modules.imaging`](../../../imaging/README.ja.md));
  要介護度付与
  ([`clinosim.modules.care_level`](../../../care_level/README.ja.md))。

### プロファイルが定める encounter 構造 (Issue #3155)

`_apply_encounter_type_profile` (`_build_encounter` の末尾) は、国のプロファイルが encounter 種別に定める構造を `locale/<cc>/encounter_type_profiles.yaml` から適用する: `class` の coding、`serviceProvider` の Organization、宣言するプロファイルと受診終了時刻の `meta.lastUpdated`。JP は `checkup` を持ち、健診 Encounter は JP-eCheckup の `JP_Encounter_eCheckupGeneral` になる (class `encounter-category#checkup` 健診、serviceProvider `hospital-main`)。ファイルに無い種別と US の encounter はすべて既定のまま (HL7 v3 ActCode の class、診療科の serviceProvider)。

### 周産期 + オンコロジー encounter shape (v0.5 → v0.6.0)

`_build_encounter` は縦断サービスラインが追加した encounter shape を
処理する (詳細は
[`../../../encounter/README.ja.md`](../../../encounter/README.ja.md)
「縦断サービスライン encounter shape」節):

- **新生児側リンク** — CIF encounter が `admit_source = "born"` を
  持つとき (`AdmitSource.BORN` 値、詳細
  [`clinosim/codes/hl7_encounter.py`](../../../../codes/hl7_encounter.py))、
  `Encounter.hospitalization.admitSource` は
  `dual_slot_concept("hl7-admit-source", ...)` 経由でマップされ、
  兄弟 `admit_source_encounter_id` は新生児側の
  `Encounter.partOf` → 母親の分娩 encounter となる。partOf と合成
  ED bridge Encounter は `_build_encounter` ではなく
  [`../lib/inline_bb.py`](../lib/inline_bb.py) の `_bb_encounters`
  が付与する (`_build_encounter` が partOf を設定するのは再入院時のみ)。同 field は
  歴史的 ED→入院リンク (CY7-05) にも再利用される。
- **分娩 encounter (母親側)** — 通常の入院 Encounter で、`type` は
  産科受診理由 (`perinatal.yaml::encounter.visit_reason`) を反映。
  admit / discharge dx `O80` (DD)、secondary dx `Z37.0` (CM、Issue #3913) の routing は標準経路。
  builder 側の特別処理は不要。
- **化学療法 / 放射線 encounter** — `chemo_visit` / 放射線 LifeEvent
  から発生する外来 Encounter。新 builder は不要 — 付随の
  MedicationRequest + MedicationAdministration + Procedure は
  兄弟 `medications/` と `procedures/` builder が emit する。

## Public API

各 builder は親 facade (`_BUNDLE_BUILDERS` in
[`../builder.py`](../builder.py)) に登録済み。cross-family
consumer 向けの直接 import:

```python
from clinosim.modules.output.fhir_r4.encounters.encounter import _build_encounter
from clinosim.modules.output.fhir_r4.encounters.care_team import (
    _bb_care_teams,
    _build_care_team,
    CARE_TEAM_ID_PREFIX,                 # "careteam-"
)
from clinosim.modules.output.fhir_r4.encounters.endpoint import (
    _bb_endpoints,
    _build_endpoint,
    DICOM_WADO_RS_CONNECTION_TYPE,       # "dicom-wado-rs"
)
from clinosim.modules.output.fhir_r4.encounters.facility import _build_facility_bundle
from clinosim.modules.output.fhir_r4.encounters.care_level import _bb_care_level
```

## 決定論

該当なし — CIF に対する pure builder。RNG 未使用。親 facade が
NDJSON を id で sort する。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key`。`clinosim.countries` — `lang_for`。
- `clinosim.country_profile` — JP Core の profile URL (`lib/profile_meta.py`
  から、`Location` を含む) と JP-CLINS eCS の病院 Organization (identifier、
  `locale/<cc>/facility_identity.yaml` の telecom、address) は
  `profile.uses("jp_core" | "jp_clins")` で出し分ける (Issue #3203)。
  US 出力 (`profile.uses("us_core")`, Issue #4832) では病院 Organization に
  病院の NPI (有効な 10 桁。`80840` + 9 桁に対する Luhn チェックディジット)、
  電話番号、住所を `locale/us/facility_identity.yaml` から載せる。全 Location は
  `us-core-location` を宣言し、identifier (建物 Location は NPI とローカルキー、
  他はローカルキー) を持ち、ベッド以外は病院の電話番号と番地付き住所を持つ。
  値はすべて合成。
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — `BundleContext`,
  `system_coding`, `_social_category`, `loinc_coding`,
  `attach_ecs_institutional_extensions`。
- `clinosim.modules.output.fhir_r4.conditions.primary_ref` —
  `Encounter.reasonReference` + `Encounter.diagnosis[].condition`
  の `primary_condition_ref`。`encounter_diagnosis_condition_ids` は Condition
  builder が encounter ごとに emit した `encounter-diagnosis` Condition の id
  を列挙し、`Encounter.diagnosis[]` はその全てを参照する (副診断・入院中合併症・
  外因 Condition は `CM`、principal の後ろの rank; Issue #3597)。入院中の院内感染 Condition は Encounter の後に作られるため、
  その id は `conditions.hai.hai_condition_ids_by_encounter` から取り、最後に
  `CM` として追加する (Issue #3761)。
- `clinosim.modules.output.fhir_r4.demographics.smoking_alcohol` —
  `_sdoh_effective_datetime` (care_level が SDOH anchor 再利用)。
- `clinosim.codes` — LOINC + SNOMED 表示 lookup。
- `..demographics.patient.patient_ref`、`..lib.ids` (opaque id)。
- `clinosim.codes.hl7_encounter.ActPriority`、
  `clinosim.codes.snomed.snomed_for("encounter_type", ...)`、
  `clinosim.modules.diagnosis.nonspecific_codes`、
  `clinosim.modules.imaging.engine.ENDPOINT_ID_PREFIX`、
  `clinosim.modules.staff.engine.roster_departments`。
- CIF encounter は dict として読み、`clinosim.types` の class は
  import しない。

## 定数と設定

- **`CARE_TEAM_ID_PREFIX = "careteam-"`** —
  [`../../../document/audit.py`](../../../document/audit.py) の
  49-check `lift_firing_proof` から import される。
- **CareTeam 2-name scope** (AGENTS.md AD-64): participant[0] は
  常に emit (`attending_physician_id` が空なら `"UNKNOWN"`
  placeholder);participant[1] (nurse) は `primary_nurse_id` 非空時
  のみ emit。attending 単独ケースでも FHIR R4 cardinality を満たすため
  `participant[]` は非空を保つ。
- **`_CARE_LEVEL_LOINC`** (LOINC `80391-6`) — JP 要介護度 social-history
  Observation の LOINC observation code (JP は `text = "要介護度"`、
  US は `"Long-term care need level"`)。
- **`DICOM_WADO_RS_CONNECTION_TYPE = "dicom-wado-rs"`** —
  `Endpoint.connectionType.code`。`hospital_config.imaging.wado_base_url`
  が未設定のときに emit する placeholder base URL は
  `_DEFAULT_WADO_BASE_URL`
  (`https://wado.clinosim.example/dicomweb`)。
- **Facility Bundle**: `_build_facility_bundle` が
  cohort-export 時に `hospital_config` から Location + Organization
  Bundle を 1 つ組み立てる。`convert_cif_to_fhir` が各 entry に同じ
  post-process pass を適用し resource type 別 NDJSON に書く (別途の
  `_facility.json` は無い)。

## ディレクトリ構造

```
clinosim/modules/output/fhir_r4/encounters/
  __init__.py                    namespace stub (builder は ../builder.py / ../lib/inline_bb.py が import)
  encounter.py                   _build_encounter root builder
  care_team.py                   _bb_care_teams + _build_care_team + CARE_TEAM_ID_PREFIX
  care_plan.py                   _bb_care_plans (US Core CarePlan: 慢性疾患の受診・退院ごとの評価と計画。設計は ../conditions/README.ja.md)
  care_level.py                  _bb_care_level (custom Observation、JP 要介護度)
  endpoint.py                    _bb_endpoints + _build_endpoint + DICOM_WADO_RS_CONNECTION_TYPE
  facility.py                    _build_facility_bundle (Location + Organization master Bundle)
```

## テスト

```bash
pytest tests/unit -k "encounter or care_team or care_level or endpoint or facility" -q
pytest tests/unit -k fhir_care_level -q
pytest tests/integration -k "encounter or hai" -q
```

`document` AD-60 audit plug-in
([`../../../document/audit.py`](../../../document/audit.py)) が
`CARE_TEAM_ID_PREFIX` + CareTeam emit 不変量 (2-name scope +
participant[] 非空) を cross-verify する。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
