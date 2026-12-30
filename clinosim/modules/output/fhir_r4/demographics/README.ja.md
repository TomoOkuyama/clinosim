# `fhir_r4/demographics/` — Patient / RelatedPerson / Practitioner / FamilyMemberHistory / 社会歴 builder

## 概要

demographics + 社会歴ファミリの FHIR R4 resource 全てを emit:
`Patient`、`Coverage` + payor `Organization` と occupation
`Observation` (いずれも `patient.py` で構築。registry wrapper
`_bb_patient` / `_bb_coverage` / `_bb_occupation` は
[`../lib/inline_bb.py`](../lib/inline_bb.py))、緊急連絡先の
`RelatedPerson` (`related_person.py`)、`Practitioner` +
`PractitionerRole`、`FamilyMemberHistory`、smoking / alcohol
社会歴 `Observation`。standalone allergy path は
[`../conditions/`](../conditions/README.ja.md) の `AllergyIntolerance`
builder が唯一の emit path。

## Scope

- **In scope**: `_build_patient` (Patient + birthDate / sex /
  address / telecom / marital + language) + Coverage / payor
  Organization 構築 (`_build_coverage_resources`。Coverage は出生日より
  前に始まらない。locale の `age_gates.minor_dependent_categories` に該当
  する未成年と JP の被扶養者の未成年は relationship `child` とし、
  subscriber は記録上の保護者 (表示のみの参照)、いなければ `policyHolder`
  に役割名を入れる。Medicaid / CHIP・国保の未成年は `self` のまま、
  Issue #3000。JP の後期高齢者医療は 75 歳の誕生日から始まり、その年度の
  Coverage を誕生日で分ける。JP の自己負担割合 `costToBeneficiary` は年齢と
  1 人ごとの所得区分で identity.yaml `copay` から決める
  (`clinosim/countries/jp/copay.py`、Issue #3016。他国は保険区分別
  `clinosim.modules.identity.copay.category_copay_pct`。国プロファイルの `copay_rule` が選ぶ、Issue #3194))
  + occupation
  Observation (`_build_occupation_observation`);
  `_bb_related_person` + `_build_emergency_contact_related_person`
  (緊急連絡先を患者を参照する RelatedPerson として出力。構造は全ての国で
  共通: relationship は `v2-0131#C` と、CIF の続柄 slug を
  `codes/data/hl7-v3-rolecode.yaml` の `slug_to_code` で変換した
  `v3-RoleCode` の続柄、氏名と電話番号。id は structural key
  `{patient_id}-emergency-contact` から導出した `rp-<12hex>`。
  `JP_Patient_eCheckupGeneral` は Patient.contact を勤務先の連絡先に
  限るため Patient.contact は出力しない、Issue #3182);
  `_build_practitioner` + `_build_practitioner_role`;
  `_bb_family_history` + `_resolve_family_history_code` +
  `_build_relationship_codeable`; `_bb_smoking_status` +
  `_bb_alcohol_use` + `_obs` + `_sdoh_effective_datetime` +
  `_sdoh_performer_ref`。
- **Out of scope**: patient / practitioner / family-history / SDOH
  の **生成**
  ([`clinosim.modules.population`](../../../population/README.ja.md)、
  [`clinosim.modules.identity`](../../../identity/README.ja.md)、
  [`clinosim.modules.staff`](../../../staff/README.ja.md)、
  [`clinosim.modules.family_history`](../../../family_history/README.ja.md)、
  [`clinosim.modules.sdoh`](../../../sdoh/README.ja.md));JP 保険番号
  (`identity` module 内)。

### 新生児 (Newborn) Patient (v0.5 → v0.6.0)

周産期分娩 LifeEvent は CIF 上に対の新生児 `PatientProfile` を生成する
(詳細:
[`../../../patient/README.ja.md`](../../../patient/README.ja.md) —
他の患者と同じ `POP-NNNNNN` id を持ち、母親は
`mother_patient_id` に入る (Issue #4764)、`birthDate` = 分娩日、世帯は母親から継承)。
新規 Patient builder は不要 — 既存 `_build_patient` が CIF から他の
患者と同様に新生児を拾う。母親↔新生児のリンクは新生児側の Encounter
(`Encounter.partOf` → 母親の分娩 encounter) で表現され、これは兄弟の
[`../encounters/`](../encounters/README.ja.md) builder が扱う (本
subpackage は関与しない)。

## Public API

各 builder は親 facade (`_BUNDLE_BUILDERS` in
[`../builder.py`](../builder.py)) に登録済み。直接 import は稀:

```python
from clinosim.modules.output.fhir_r4.demographics.patient import (
    _build_patient,                     # (patient_dict, country) -> Patient dict
    _build_coverage_resources,          # (patient_dict, country, encounters=None, snapshot_date=None) -> [Coverage, payor Organization, ...]
    _build_occupation_observation,      # -> occupation Observation
)
from clinosim.modules.output.fhir_r4.demographics.related_person import (
    _bb_related_person,                 # bundle-builder (ctx) -> [RelatedPerson] (緊急連絡先) または []
    _build_emergency_contact_related_person,  # (patient_dict, country) -> RelatedPerson dict | None
)
from clinosim.modules.output.fhir_r4.demographics.practitioner import (
    _build_practitioner,                # (staff_id, roster_map, country) -> Practitioner dict
    _build_practitioner_role,           # (staff_id, roster_map, country) -> PractitionerRole dict (telecom = 職員の勤務先電話・メール、制約 pd-1; Issue #4826)
)
from clinosim.modules.output.fhir_r4.demographics.family_history import (
    _bb_family_history,                 # bundle-builder (ctx) -> [FamilyMemberHistory, ...]
    _resolve_family_history_code,       # (code, country) -> 解決済み ICD/JP コード
    _build_relationship_codeable,       # (rel, display_map, lang) -> CodeableConcept
)
from clinosim.modules.output.fhir_r4.demographics.smoking_alcohol import (
    _bb_smoking_status,                 # bundle-builder
    _bb_alcohol_use,                    # bundle-builder
    _sdoh_effective_datetime,           # (ctx) -> SDOH anchor の ISO datetime 文字列
    _sdoh_performer_ref,                # (ctx) -> Practitioner reference 文字列
)
```

## 決定論

該当なし — 各 builder は入力 CIF の pure 関数。`_identity_cfg` は
`@lru_cache` で国別 lookup 反復コストゼロ。親 facade が emit 済み
NDJSON を id で sort する。

## 依存

- `clinosim.countries` — `lang_for`。
- `clinosim.country_profile` — JP Core / JP-CLINS / US Core の要素
  (meta.profile、漢字・カナ氏名、免許番号 identifier、NPI、US Core
  extension) を出すかは `country_profile(country).uses(...)` で決める
  (Issue #3145)。profile URL は `lib/profile_meta.py` が
  `clinosim/codes/data/fhir-profiles-*.yaml` から読む。
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — `system_coding`,
  `_social_category`, `build_address`, `build_telecom`, `to_fhir_date`,
  `BundleContext`、および fragment helper。
- `clinosim.modules.output.fhir_r4.lib.localization` — JP 表示
  localisation。
- `clinosim.modules.output.fhir_r4.lib.reference_data` — Practitioner
  資格 / role の reference-data lookup。
- `clinosim.codes` — LOINC / SNOMED / ICD / JP-Core / HL7 v3-RoleCode
  の `get_system_uri`, `lookup`。
- `clinosim.locale.loader` — JP payor + coverage 定数の
  `load_identity_config`、`load_practitioner_qualifications`。
- `clinosim.modules.family_history.engine.load_reference`、
  `clinosim.modules.sdoh.load_social_history` — 表示 / code の
  reference data。

## 定数と設定

- **Patient identifier** — JP payor / coverage 定数は
  [`clinosim/locale/jp/identity.yaml`](../../../../locale/jp/identity.yaml)
  から `load_identity_config` 経由で load。`_identity_cfg` cache が
  lookup を free に保つ。
- **Marital / language / coverage 表示** — `patient.py` に inline
  (`clinosim.codes` 標準 lookup pattern に収まらない 2 enum resource
  の国別 display map)。
- **Profile URI** — JP 出力では `practitioner.py` が
  `JP_Practitioner` / `JP_PractitionerRole` を inline で付与。他の
  JP Core / JP-CLINS / US Core profile URI は
  [`../post_process/profile.py`](../post_process/profile.py) が積む。
  US Patient は US Core race / ethnicity / birthsex extension と
  USCDI v6 の人口統計要素(下記)を持つ。
- **USCDI v6 の患者人口統計要素(US のみ)** — `us_core_demographics.py` が
  US Patient に次を追加する: `us-core-individual-sex` extension(記録された
  性別、全員)、`us-core-genderIdentity` extension(成人のうち記録がある割合、
  「尋ねたが回答拒否」を含む)、`us-core-tribal-affiliation` extension
  (American Indian / Alaska Native の患者のみ、`isEnrolled` 付き)、
  `us-core-interpreter-needed` extension(全員。通訳が必要な患者は
  その母語が `communication.language` にもなる)、ミドルネーム
  (`name.given` の 2 番目)、email の `telecom`(例示用の予約ドメイン)。
  `sexual_orientation.py` は `us-core-observation-sexual-orientation`
  Observation(LOINC 76690-7、回答が記録されている成人)を出力する。
  判定はすべて患者 ID のハッシュ(`determinism.select_sha_bernoulli` /
  `sha_weighted_choice`)から行い、共有乱数ストリームを読まないため CIF は
  変わらない。割合・出典・コードは
  [`clinosim/locale/us/sogi_demographics.yaml`](../../../../locale/us/sogi_demographics.yaml)。
  `deceasedDateTime` はこれまでどおり CIF の死亡時刻(死亡退院の退院時刻)。
- **緊急連絡先の続柄コード** — `v2-0131#C` と HL7 v3-RoleCode の続柄。
  表示は `codes/data/hl7-v2-0131.yaml` / `hl7-v3-rolecode.yaml`
  (coding.display は英語、出力言語のラベルは `text`)。JP Core
  `JP_RelatedPerson` / US Core `us-core-relatedperson` profile は
  `codes/data/fhir-profiles-{jp,us}-core.yaml` から宣言する。
  RelatedPerson は CIF の連絡先の性別・姓名の分割から `gender` と
  `name.family` / `name.given` を、具体的な続柄コード
  (FTH/MTH, BRO/SIS, SON/DAU, HUSB/WIFE) とともに出力する (Issue #3599)。
- **Family-history relationship coding** — HL7 v3-RoleCode
  ([`family_history` module README](../../../family_history/README.ja.md)
  に記載の Issue #369 v23 regression ルール — per-code JA 表示は
  load-bearing)。
- **社会歴 SDOH anchor**: `_sdoh_effective_datetime` が smoking /
  alcohol / care-level の `effectiveDateTime` を最古 encounter 入院
  時刻から導出し標準化する (`fhir_r4/encounters/care_level.py`と同じ方式)。

## ディレクトリ構造

```
clinosim/modules/output/fhir_r4/demographics/
  __init__.py                    namespace stub (builder は ../builder.py / ../lib/inline_bb.py が import)
  patient.py                     _build_patient + Coverage + payor Org + occupation + patient_ref + legacy allergy (~1,200 LOC)
  related_person.py              _bb_related_person + _build_emergency_contact_related_person (緊急連絡先)
  practitioner.py                _build_practitioner + _build_practitioner_role
  family_history.py              _bb_family_history + _resolve_family_history_code + _build_relationship_codeable
  smoking_alcohol.py             _bb_smoking_status + _bb_alcohol_use + _sdoh_effective_datetime + _sdoh_performer_ref
```

## テスト

```bash
pytest tests/unit -k "patient or practitioner or family_history_relationship or smoking or alcohol" -q
```

個別 test file: `test_fhir_family_history_*.py`,
`test_fhir_family_history_relationship.py` (Issue #369 guard)、
`test_fhir_sdoh.py` (integration)、そして `tests/unit/output/` 下の
patient / coverage test。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
