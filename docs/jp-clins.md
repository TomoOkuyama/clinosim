# JP-CLINS Profile Support

clinosim emits FHIR R4 resources with **JP-CLINS (電子カルテ情報共有サービス) profile URLs** for `country=JP` cohorts. This document covers the 6 information items enabled in PR1; 3-document Composition support (退院時サマリー / 診療情報提供書 / opt-in 健康診断結果報告書) lands in PR2 and PR3.

Verified against jpfhir.jp JP-CLINS **v1.13.0** (2026-08-31, current
CI pin, in `clinosim/codes/sources.yaml`). See
<https://jpfhir.jp/fhir/clins/igv1/artifacts.html>. The StructureDefinition
canonical URLs are unchanged from the v1.12.0 (2026-02-16) baseline;
v1.13.0 adds **9 new ValueSets** (hepatitis serology + labo split)
purely as additive terminology entries. All emit paths described in
this document continue to hold.

## Installing the JP-CLINS packages (required for JP generation)

`--country JP` and the JP dataset presets (`jp-100`, `jp-1000`) read the
JP-CLINS lab coding (the eCS StructureDefinition and the JLAC10 17-digit
CoreLabo / InfectionLabo CodeSystems) from the official FHIR packages at
run time. The packages are published by jpfhir.jp under CC0-1.0. They are
**not** bundled in the repository or in the PyPI package, so install them
yourself once:

```bash
clinosim terminology fetch --country jp
```

The command downloads the two packages below, checks the SHA256 of each download and
the version in its `package.json`, and installs them into the clinosim cache
(`$CLINOSIM_TERMINOLOGY_DIR`, else the user cache directory; see
`clinosim terminology status --country jp`). Nothing else is needed: a JP run
finds them there. No Java and no `fhir` CLI is involved.

| Package | Version | Download | SHA256 |
|---|---|---|---|
| `clinical-information-sharing` (JP-CLINS) | 1.13.0 | <https://jpfhir.jp/fhir/clins/igv1.13.0/package.tgz> | `37ac6859086a16d276fabfb43616d127d40e326d78ceaf03a977705cc9c9a1cc` |
| `jpfhir-terminology` | 2.2606.0 | <https://jpfhir.jp/fhir/core/terminology/igv-2.2606.0/package.tgz> | `831b1f6ce5c3d7712ea5d167cb371c87dbf3ea08e70f29267d80acd508becaff` |

The versioned URL (`igv1.13.0`) is pinned, not the channel URL (`igv1`): the two served
different tarballs of 1.13.0 on 2026-12-12, and the channel can move. The channel tarball
is accepted as a fallback (its own SHA256 is in the manifest). The URL, version and SHA256
pins live only in `clinosim/codes/sources.yaml`; they are what CI and the released JP
datasets use, so the same versions give the same bytes as the released JP presets.

Without network access, a directory of the package files can be used instead
(`CLINOSIM_JP_CLINS_PKG_DIR`), or the packages can sit in the `fhir` CLI cache
(`~/.fhir/packages/<id>#<version>/package/`); the lookup order is in
`docs/design-guides/terminology-sources-spec.md` section 4.

Without the packages a JP run exits with an error;
`--allow-legacy` / `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1` exist only as an
escape hatch for test harnesses (they emit legacy 5-digit JLAC10 codes that
are not JP-CLINS compliant) and are not meant for generating data.

## Scope

Acute-care hospital EHR/EMR data generation, `country=JP`.

### 6 information items / 5 profiles (PR1)

The "6 information items" domain concept maps onto **5 JP-CLINS eCS StructureDefinition profiles** — 傷病名 and 感染症 share the same `JP_Condition_eCS` profile (no separate infection profile), and DiagnosticReport is **not** in JP-CLINS scope (lab results are emitted only as Observation.LabResult).

For every country=JP cohort, the following resource types carry the JP-CLINS eCS profile URL in `meta.profile[]` alongside the existing JP Core profile:

| Information | Resource | JP-CLINS profile URL |
|---|---|---|
| 傷病名 + 感染症 | Condition | `.../JP_Condition_eCS` |
| アレルギー | AllergyIntolerance | `.../JP_AllergyIntolerance_eCS` |
| 検査 | Observation (category=laboratory) | `.../JP_Observation_LabResult_eCS` |
| 処方 | MedicationRequest | `.../JP_MedicationRequest_eCS` |
| 処置 | Procedure | `.../JP_Procedure_eCS` |

Further eCS profiles are asserted beyond the 6 information items (Issue #745 and the Patient / Organization emitters):

| Resource | JP-CLINS profile URL |
|---|---|
| Patient | `.../JP_Patient_eCS` |
| Organization (the root `hospital-main` and the external referral hospitals; not the department Organizations) | `.../JP_Organization_eCS` |
| DocumentReference | `.../JP_DocumentReference_eCS` |
| Immunization | `.../JP_Immunization_eCS` |
| Device | `.../JP_Device_eCS` |
| DeviceUseStatement | `.../JP_DeviceUseStatement_eCS` |
| Encounter (only conforming encounters, see the filter below; Issue #3148) | `.../JP_Encounter_eCS` |
| Practitioner (with `meta.lastUpdated`; Issue #3148) | `.../JP_Practitioner_eCS` |

The resource-type → URL table lives in `clinosim/codes/data/fhir-profiles-jp-clins.yaml` and is applied by `_apply_jp_clins_profile` in `clinosim/modules/output/fhir_r4/post_process/profile.py` (Patient and those Organizations carry their eCS URL inline).

URL root: `http://jpfhir.jp/fhir/eCS/StructureDefinition/`

**Filter:**

- Observation: only when `category.coding[].code == "laboratory"` — vital signs stay on the JP Core profile only.
- MedicationRequest: only when the resource can satisfy the eCS constraints (`dosageInstruction` min=1); discharge / outpatient-renewal prescriptions without dose or route stay on the JP Core profile only.
- Encounter: only a finished encounter whose `length` (if any) is in days and whose `class` / `reasonCode` / `location` carry the elements the profile requires (`_encounter_satisfies_ecs`). Whenever `hospitalization` is present the eCS profile requires `dischargeDisposition` with exactly one coding from the JP discharge-disposition value set, the DPC discharge outcome (its code system is `discharge_disposition_system` in `element_rules`), and a coded `admitSource` when one is stated. A finished JP inpatient stay carries the DPC outcome (Issue #3150) and declares eCS (Issue #3174); an in-progress stay, and an ED or other encounter whose disposition is the HL7 discharge destination, stay on JP Core. The profile fixes `length` to days (code `d`, unit `日`; `element_rules` in `fhir-profiles-jp-clins.yaml`, Issue #3158): an Encounter that declares it states a stay of a day or more in days and omits `length` for a shorter visit, whose `period` carries the duration.

**Not covered by JP-CLINS v1.13.0** (emitted with JP Core profile only, no JP-CLINS URL added):

- DiagnosticReport (any category)
- Observation vital-signs / social-history / survey / imaging
- Encounter, Practitioner, PractitionerRole, Coverage, FamilyMemberHistory, MedicationAdministration, etc. (JP Core is the applicable base)

## Getting the JP-CLINS packages

The JP-CLINS and jpfhir-terminology packages are not bundled. `clinosim simulate --country JP` needs them (it stops with exit status 2 otherwise); fetch them once:

```bash
clinosim terminology fetch --country jp     # download, verify SHA256 and version, place in the cache
clinosim terminology status --country jp    # what is installed and where
```

The packages go to `$CLINOSIM_TERMINOLOGY_DIR`, else the platform user cache (`~/Library/Caches/clinosim/terminology` on macOS). Resolution order: `$CLINOSIM_JP_CLINS_PKG_DIR` (a directory of the package files), the clinosim cache, `~/.fhir/packages`. The editions are pinned in `clinosim/codes/sources.yaml` ([spec](design-guides/terminology-sources-spec.md)). `--with-validation` also fetches JP Core and JP-eCheckup, which only the validators use.

## Example

```json
{
  "resourceType": "MedicationRequest",
  "meta": {
    "profile": [
      "http://jpfhir.jp/fhir/core/StructureDefinition/JP_MedicationRequest",
      "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_MedicationRequest_eCS"
    ]
  },
  "medicationCodeableConcept": {
    "coding": [{
      "system": "http://capstandard.jp/iyaku.info/CodeSystem/YJ-code",
      "code": "6113005F1023",
      "display": "セフトリアキソンナトリウム注1g"
    }]
  }
}
```

## JP-CLINS 退院時サマリー Composition (PR2a)

For every `country=JP` inpatient / icu / rehab_inpatient discharge encounter, clinosim emits a Composition resource that conforms to `JP_Composition_eDischargeSummary` (v1.13.0):

- `Composition.meta.profile` includes `http://jpfhir.jp/fhir/eDischargeSummary/StructureDefinition/JP_Composition_eDischargeSummary`
- `Composition.type.coding[0].system` = `http://jpfhir.jp/fhir/Common/CodeSystem/doc-typecodes`, code = `18842-5`, display = `退院時サマリー` (single coding; no separate LOINC coding).
- `Composition.section` is a single nested tree:
  - **300** 構造情報セクション
    - **312** 入院理由セクション
    - **322** 入院時詳細セクション
    - **342** 入院時診断セクション
    - **352** 主訴セクション
    - **360** 現病歴セクション
    - **333** 入院中経過セクション
    - **324** 退院時詳細セクション
    - **344** 退院時診断セクション
    - **444** 退院時投薬指示セクション
    - **424** 退院時方針指示セクション
- `section.code.system` = `http://jpfhir.jp/fhir/clins/CodeSystem/document-section`
- `section.text.div` is generated by the template narrative pass in Japanese. β-JP-1 will optionally replace with LLM-generated content (drop-in seam).

**US path unchanged.** The English 6-section discharge summary Composition (`admission_summary` / `hospital_course` / `discharge_diagnoses` / `discharge_medications` / `discharge_instructions` / `follow_up`, LOINC-only type coding, no JP-CLINS URL) is emitted unchanged for `country=US`.

**Multi-locale isolation.** US NDJSON output contains no JP CodeSystem URIs, no `http://jpfhir.jp/fhir/*` URL prefix, and no Japanese text. Integration test `tests/integration/test_jp_clins_composition_ds_end_to_end.py::test_us_p50_has_no_japanese_language_leakage` scans every US NDJSON file byte-by-byte for JP signals — this is the check that surfaced the pre-existing `build_reference_range` JP Core extension leak fixed in this PR.

## JP-CLINS 診療情報提供書 Composition (PR2b)

For a deterministic 20% subset of `country=JP` inpatient / icu / rehab_inpatient discharge encounters, clinosim emits a **診療情報提供書 (referral note)** Composition conforming to `JP_Composition_eReferral` (v1.13.0):

- Emission rate: 20% (empirical acute-care hospital benchmark), controlled by a stable hash of `(encounter_id, patient_id)` so the same seed produces the same referral-note-emitting subset (no new RNG allocation).
- `Composition.meta.profile` includes `http://jpfhir.jp/fhir/eReferral/StructureDefinition/JP_Composition_eReferral`
- `Composition.type.coding[0]` = `{system: doc-typecodes, code: 57133-1, display: 診療情報提供書}` (single coding; no separate LOINC coding).
- `Composition.section` is a two-level tree:
  - Top-level: **920** 紹介元 / **910** 紹介先 / **300** 構造情報
  - Under 300: **950** 紹介目的 / **340** 傷病名・主訴 / **360** 現病歴, then the optional **370** 既往歴, **550** 家族歴, **330** 臨床経過 (hospital course), **620** 検査結果 (significant abnormal labs, imaging impressions and cultures) and **430** 投薬指示 (discharge prescription) when the document carries them; a top-level **220** 備考・連絡情報 (allergies, code status) follows 300 (the REF-branch codes of the JP-CLINS document-section CodeSystem; slices `clinicalCourseSection` / `examsStudySection` / `medicationSection` of the profile)

Simulation approximations:
- **紹介元** = this hospital (clinosim simulates a single facility).
- **紹介先** = an external hospital picked deterministically (sha256 of `(patient_id, encounter_id)`) from `clinosim/locale/jp/external_organizations.yaml`; each referenced hospital is emitted as its own `Organization` resource (`clinosim/modules/output/fhir_r4/documents/referral_orgs.py`).
- **紹介目的** = 継続加療, or リハビリテーション継続 when the stay included rehabilitation (the destination is always another institution, so no internal-referral purpose is written). No referral note is emitted for an in-hospital death.
- **臨床経過 / 検査結果 / 投薬指示** reuse the discharge summary's hospital-course sentences (without the results sentence), its significant-results sentence and its discharge prescription; the 現病歴 leaves out the admission ROS.
- **傷病名・主訴** = combines the encounter's diagnosis list (code + Japanese display) with the disease-YAML chief complaint.
- **現病歴** = HPI derived from `disease_protocol.narrative.hpi_template` (same source as the discharge summary's present_illness section).

**US path**: referral notes are not emitted for `country=US` (`countries_supported: [jp]`). US clinical practice uses ordinary referral letters, not the JP-CLINS eReferral profile.

## JP-eCheckup health checkup report (健診結果報告書) Composition (PR3, opt-in)

When `country=JP` and `SimulatorConfig.modules["health_checkup"]=True`,
clinosim emits a **健診結果報告書 (health checkup report)** Composition for
each checkup (健診) encounter, conforming to `JP_Composition_eCheckupGeneral`
(JP-eCheckup General v1.7.0). It is **off by default** to keep the
acute-care hospital focus.

Note: the checkup IG is published separately from JP-CLINS (JP-eCheckup
General v1.7.0, 2026-02-16). Its canonical URLs live under `/fhir/eCheckup/`
and it uses its own CodeSystems (section codes are 5-digit numbers, unlike
the 3-digit JP-CLINS codes).

- `Composition.meta.profile` = `http://jpfhir.jp/fhir/eCheckup/StructureDefinition/JP_Composition_eCheckupGeneral`
- `Composition.type.coding[0]` = `{system: doc-typecodes, code: 53576-5, display: 検診・健診報告書}`, with a secondary LOINC coding alongside it.
- `Composition.section` is flat, with two sections (no nesting):
  - **01031** 事業者健診検査結果セクション
  - **01032** 事業者健診問診結果セクション
- `section.code.system` = `http://jpfhir.jp/fhir/eCheckup/CodeSystem/section-code`
- References (Issue #3155): `Composition.author` is the reporting physician and the hospital Organization `hospital-main`, which is also the `custodian` (its address carries the `postal_code` of `locale/jp/facility_identity.yaml`); `event.detail` references the checkup Encounter. The checkup Encounter follows `JP_Encounter_eCheckupGeneral` as `locale/jp/encounter_type_profiles.yaml` states it: `class` = `encounter-category#checkup` 健診, `meta.lastUpdated` = the end of the visit, `serviceProvider` = `hospital-main` (the profile's Organization forbids `partOf`, so not the 健診センター department). Because `JP_Encounter_eCS` fixes `class.system` to v3 ActCode, the checkup Encounter does not declare eCS, and its results (which declare `JP_Observation_eCheckupGeneral`) do not declare `JP_Observation_LabResult_eCS`, whose `encounter` must be an eCS Encounter. The subject Patient's conformance is handled by Issue #3182.

**Scope**:
- All three checkup types are supported:
  - **事業者健診** (occupational health checkup, ages 40-64): sections 01031 + 01032
  - **特定健診** (specific health checkup, ages 65-74): sections 01011 + 01012
  - **広域連合健診** (regional_union, ages 75+): sections 01021 + 01022

  The type is chosen by `_pick_checkup_type(age)`, a deterministic
  age-based mapping. The MVP dispatches on age band alone (in practice,
  insured people aged 40-64 can also be eligible for 特定健診, but the
  simulation simplifies this). A future refinement could take insurance
  type and employment status into account. `ClinicalDocument` gained a
  `checkup_type: str` field, which the Composition builder dispatches on.
- Section content is individualized:
  - **01031 lab results (検査結果)**: takes the measured values of five items
    (BMI / systolic BP / diastolic BP / HbA1c / LDL) from
    record.lab_results and assigns A/B/C/D grades using the statutory
    checkup criteria. The overall grade is the worst grade across items.
  - **01032 questionnaire results (問診結果)**: individualized from
    PatientProfile (chronic_conditions → past history, current_medications
    → medications, smoking_status/alcohol_use → lifestyle). Patients with a
    chronic condition get the grade 「継続経過観察を要す」.
    The section also references one `JP_Observation_eCheckupGeneral` per questionnaire item the record can answer (Issue #3163, `locale/jp/checkup_questionnaire.yaml`): 服薬1-3 (blood pressure / glucose / lipid medication, from current medications), 既往歴1-3 (cerebrovascular / heart / kidney disease, from chronic conditions begun by the checkup date) and 喫煙 (smoking status), coded with the MHLW item code (urn:oid:1.2.392.200119.6.1005) and the answer code of 付属２ XML用特定健診項目情報 Ver.4 (はい・いいえ 1.2.392.200119.6.2003, 喫煙習慣 1.2.392.200119.6.24060); the regional-union report (late-stage elderly questionnaire) carries あなたはたばこを吸いますか(後期) (1.2.392.200119.6.19120). No random draws; an item the record cannot answer is omitted.
- **Checkup encounter generation module**:
  the POST_RECORDS enricher in `clinosim/modules/health_checkup/` fires
  when `SimulatorConfig.modules["health_checkup"]=True` and country=JP.
  It picks a deterministic 30% subset (SHA-256 hash-based) of adult
  patients aged 40+ and adds, per patient, one CHECKUP encounter
  (completed in a single day), ObservationRecords for the five statutory
  checkup items, and a HEALTH_CHECKUP_REPORT stub. The narrative content
  is populated by TemplateNarrativePass in Stage 2, and the FHIR emit is
  handled by `_build_jp_echeckup_general_composition`.
- **Individualized values for the five statutory checkup items**:
  these used to be fixed values (BMI 22.5 / SBP 118 / DBP 76 / HbA1c 5.4 /
  LDL 118); `_derive_checkup_values(patient, rng)` now reflects
  PatientProfile and chronic_conditions:
  - **BMI** = `patient.bmi` + measurement-day variation (sd 0.3 kg/m²)
  - **SBP/DBP** = day-to-day variation around `patient.baseline_vitals`
    (sd 5.0/3.5 mmHg). Hypertension (I10) is already reflected in
    baseline_vitals
  - **HbA1c** = for patients with diabetes (E10/E11), the year-matched
    longitudinal HbA1c latent (`hba1c_latent_at`) + noise, falling back to
    `hba1c_from_glycemic_control` only when the patient has no longitudinal
    history; for non-DM patients, `HBA1C_NONDM_BASE` + age coefficient
    0.003 + noise
  - **LDL** = the patient's true LDL from `patient_lipid_panel` (the same
    lipid state, statin effect included, that inpatient and outpatient labs
    use) + measurement noise
  - The RNG is fixed per patient via
    `derive_sub_seed(master, offset, patient_id)` from
    `ENRICHER_SEED_OFFSETS["health_checkup"] = 0x4843`. The same seed and
    patient give byte-identical output (per AD-16)
  - `OrderResult.interpretation` ("N"/"H") and `reference_range` are also
    set per LOINC code by `_interp_for`; the "H" flag agrees with the
    renderer's A/B/C/D grading

**US path**: the checkup opt-in flag never fires for the US
(`countries_supported: [jp]` restricts it to JP at the spec level).

### DocumentReference wrapper

A DocumentReference is emitted alongside the HEALTH_CHECKUP_REPORT
Composition:

- **Target**: `ClinicalDocument.task_type == "health_checkup_report"` and
  `format_type == "composition"` (not emitted for discharge_summary / referral_note)
- **id naming**: `drf-<document_id>` (a prefix that cannot collide with the Composition id)
- **Reference**: `relatesTo=[{code:"transforms", target: Composition/<id>}]`
- **content**: narrative.text (or the joined section values if empty), attached as base64
- **category**: JP-eCheckup doc-typecodes `eCheckupGeneral` (健診結果報告書)
- **encounter context**: linked to `Encounter/CHK-<pid>-<seq>`
- **custodian**: `Organization/hospital-main`
- **byte-diff invariant**: emitted only for JP with the opt-in enabled; the
  default reproduce.sh runs are unaffected (already verified)

Real-world EHR exchange: the Composition is the structured form (content held
in sections), and the DocumentReference is a portable wrapper. Exchanges
between employers, insurers and checkup providers often use
DocumentReference, so emitting both is the standard shape for JP-eCheckup
interchange.

## JP FHIR Validator Bridge (PR3)

`scripts/validate_jp.sh` and `.github/workflows/jp-validate.yml` **validate JP output against JP Core / JP-CLINS / JP-eCheckup with the official HL7 FHIR Validator**, and were later hardened with **SHA256 pinning and an auto-fail gate**: CI fails automatically on a pin mismatch (at fetch) or a validation failure.

### Packages and pins

The validator jar and the IG packages (JP Core, jpfhir-terminology, JP-CLINS, JP-eCheckup) are fetched by `clinosim terminology fetch --country jp --with-validation`. Their versions, URLs and SHA256 pins are in `clinosim/codes/sources.yaml` and nowhere else (Issue #4815); a download whose SHA256 or `package.json` version differs fails the fetch.

- `clinosim terminology validator --country jp --home DIR` copies the packages into the validator's package cache (`<user.home>/.fhir/packages`; `CLINOSIM_JP_VAL_HOME` moves it) under the id#version the IGs declare as dependencies (no registry publishes `jpfhir-terminology.r4#2.0.0` or `jp-core.r4#1.1.2-clins`; the manifest's `alias_id` / `alias_version`), and prints which are passed with `-ig`.
- To move a pin, change the manifest (`docs/design-guides/terminology-sources-spec.md` section 5); no pin file exists any more.

### Document Compositions

The discharge summary, referral letter and health-checkup report Compositions are validated inside a `type: document` Bundle that holds the Composition and every resource it references, directly or through those resources (`scripts/fhir_document_bundle.py`, Issue #3147). Their entry slices are matched by resolving the referenced resource's profile, which a Composition validated on its own cannot do. The Composition must declare its profile in `meta.profile`; other samples are validated on their own against their profile.

### Running locally

```bash
# Sample extraction only (skipped when no validator jar is set)
./scripts/validate_jp.sh

# Actual validator run (requires Java 11+)
clinosim terminology fetch --country jp --with-validation
VALIDATOR_JAR=$(clinosim terminology validator --country jp --jar) \
CLINOSIM_JP_VAL_STRICT=1 \
./scripts/validate_jp.sh
```

Environment variables:
- `VALIDATOR_JAR` (required): path to the official HL7 validator jar.
- `CLINOSIM_JP_VAL_STRICT`: `1` makes zero extracted samples → exit 1.
- `CLINOSIM_JP_VAL_POPULATION`: default 10
- `CLINOSIM_JP_VAL_SEED`: default 42
- `CLINOSIM_JP_VAL_END`: default 2026-06-30
- `CLINOSIM_JP_VAL_HEALTH`: default "1" (health_checkup opt-in)

### Validation targets (MVP)

After generating a small JP cohort, one representative resource is extracted and validated for each of these profiles:

- `JP_Condition_eCS`
- `JP_AllergyIntolerance_eCS`
- `JP_Observation_LabResult_eCS` (laboratory category)
- `JP_MedicationRequest_eCS`
- `JP_Procedure_eCS`
- `JP_Composition_eDischargeSummary`
- `JP_Composition_eReferral`
- `JP_Composition_eCheckupGeneral` (with the health_checkup opt-in)

### CI runs (auto-fail gate)

`.github/workflows/jp-validate.yml`:

- **workflow_dispatch**: `run_validator=true` (default) + `strict=true` (default) → **the job fails automatically** on any of a fetch failure (SHA256 mismatch) / a validator FAIL / zero extracted samples
- **PR label**: runs automatically on PRs labeled `jp-validate` (STRICT by default)

To avoid wasting CI time, it is deliberately kept out of the regular PR CI pipeline and runs only when needed, manually or via the label.

### Future improvements

- Validate every resource (currently only one sample per profile)
- Settle direct .tgz URLs for JP-CLINS / JP-eCheckup before they are registered on packages.fhir.org, and fill them into the `_PACKAGE_URL` fields
- Granular reporting of JP profile violations (currently only the last 5 lines of output)

## Reproducibility

The layer is deterministic — `scripts/reproduce.sh` continues to pass with country=JP output byte-identical across independent runs.

## Out of scope for PR1

See spec §1.3 in `docs/history/specs-archive/2026-07-12-p2-13-jp-clins-design.md`:

- 3 documents Composition (退院時サマリー / 診療情報提供書 / 健康診断結果報告書) — PR2 + PR3
- 健診 encounter generation — PR3 opt-in
- Inter-institution exchange (機関間連携) workflow simulation — non-goal

## Deferred improvement candidates

2026-07-13 preflight review surfaced three items worth revisiting in future PRs. Status as of 2026-08-10:

- ✅ CLI verb `generate` → `simulate` rename with a deprecation alias — landed; `generate` remains as an alias in `clinosim/simulator/cli.py`.
- ✅ `_JP_CORE_PROFILES` shape unification from `dict[str, str]` to `dict[str, list[str]]` — landed; the table has since moved to `clinosim/codes/data/fhir-profiles-jp-core.yaml` and is applied by `_apply_jp_core_profile` in `clinosim/modules/output/fhir_r4/post_process/profile.py`.
- ⏳ CIF `orders` list split into `medication_orders` / `lab_orders` (matches FHIR resource-type separation) — the stored list is still `orders`; `CIFPatientRecord` only offers read-only `medication_orders` / `lab_orders` property views.

Each is a small, independent refactor — best delivered as its own PR rather than folded into P2-13.
