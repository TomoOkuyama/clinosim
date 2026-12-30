# `fhir_r4/demographics/` — Patient / RelatedPerson / Practitioner / FamilyMemberHistory / Social-history builders

## Purpose

Emits every FHIR R4 resource in the demographics + social-history
family: `Patient`, the `Coverage` + payor `Organization` resources
and the occupation `Observation` (all built in `patient.py`; their
registry wrappers `_bb_patient` / `_bb_coverage` / `_bb_occupation`
live in [`../lib/inline_bb.py`](../lib/inline_bb.py)), the
emergency-contact `RelatedPerson` (`related_person.py`),
`Practitioner` + `PractitionerRole`, `FamilyMemberHistory`, and the
smoking / alcohol social-history `Observation`s. The
[`../conditions/`](../conditions/README.md) `AllergyIntolerance`
builder is the only allergy emit path.

## Scope

- **In scope**: `_build_patient` (Patient with birthDate / sex /
  address / telecom / marital + language) + Coverage / payor
  Organization construction (`_build_coverage_resources`; a Coverage
  never starts before the birth date, and a minor under one of the locale's
  `age_gates.minor_dependent_categories` or a JP 被扶養者 is covered with
  relationship `child`: the subscriber is the guardian on record as a
  display-only reference, else `policyHolder` names the role; a minor on
  Medicaid / CHIP or 国保 stays `self`, Issue #3000; JP 後期高齢者医療 starts
  on the 75th birthday, splitting that fiscal year's Coverage, and the JP
  copay `costToBeneficiary` follows age and a per-person income tier from
  identity.yaml `copay` (`clinosim/countries/jp/copay.py`, Issue #3016;
  other countries by category, `clinosim.modules.identity.copay.category_copay_pct`; the country profile's
  `copay_rule` selects, Issue #3194) +
  occupation Observation (`_build_occupation_observation`);
  `_bb_related_person` + `_build_emergency_contact_related_person` (the
  emergency contact as a RelatedPerson referencing the patient, the same
  structure for every country: relationship `v2-0131#C` plus the family
  relationship in `v3-RoleCode` mapped from the CIF slug by the
  `slug_to_code` block of `codes/data/hl7-v3-rolecode.yaml`, name and
  phone; id `rp-<12hex>` from the structural key
  `{patient_id}-emergency-contact`. Patient.contact is not emitted, since
  `JP_Patient_eCheckupGeneral` reserves it for the workplace contact,
  Issue #3182);
  `_build_practitioner` + `_build_practitioner_role`;
  `_bb_family_history` + `_resolve_family_history_code` +
  `_build_relationship_codeable`; `_bb_smoking_status` +
  `_bb_alcohol_use` + `_obs` + `_sdoh_effective_datetime` +
  `_sdoh_performer_ref`.
- **Out of scope**: patient / practitioner / family-history / SDOH
  *generation* (in
  [`clinosim.modules.population`](../../../population/README.md),
  [`clinosim.modules.identity`](../../../identity/README.md),
  [`clinosim.modules.staff`](../../../staff/README.md),
  [`clinosim.modules.family_history`](../../../family_history/README.md),
  [`clinosim.modules.sdoh`](../../../sdoh/README.md)); JP insurance
  numbering (that lives in `identity` module).

### Newborn Patient (v0.5 → v0.6.0)

Perinatal-delivery LifeEvents produce a paired newborn
`PatientProfile` in the CIF (see
[`../../../patient/README.md`](../../../patient/README.md) —
a `POP-NNNNNN` id like every other
patient, the mother in `mother_patient_id` (Issue #4764), `birthDate` =
delivery date, household inherited). No new Patient builder is needed — the existing
`_build_patient` picks the newborn up from the CIF like any other
patient. The mother-newborn linkage is expressed on the newborn's
Encounter (`Encounter.partOf` → mother's delivery encounter),
handled by the sibling
[`../encounters/`](../encounters/README.md) builder rather than
here.

## Public API

Every builder is registered with the parent facade
(`_BUNDLE_BUILDERS` in [`../builder.py`](../builder.py)).
Direct-import surface:

```python
from clinosim.modules.output.fhir_r4.demographics.patient import (
    _build_patient,                     # (patient_dict, country) -> Patient dict
    _build_coverage_resources,          # (patient_dict, country, encounters=None, snapshot_date=None) -> [Coverage, payor Organization, ...]
    _build_occupation_observation,      # -> occupation Observation
)
from clinosim.modules.output.fhir_r4.demographics.related_person import (
    _bb_related_person,                 # bundle-builder (ctx) -> [RelatedPerson] (emergency contact) or []
    _build_emergency_contact_related_person,  # (patient_dict, country) -> RelatedPerson dict | None
)
from clinosim.modules.output.fhir_r4.demographics.practitioner import (
    _build_practitioner,                # (staff_id, roster_map, country) -> Practitioner dict
    _build_practitioner_role,           # (staff_id, roster_map, country) -> PractitionerRole dict (telecom = the staff work phone / e-mail, constraint pd-1; Issue #4826)
)
from clinosim.modules.output.fhir_r4.demographics.family_history import (
    _bb_family_history,                 # bundle-builder (ctx: BundleContext) -> [FamilyMemberHistory, ...]
    _resolve_family_history_code,       # (code, country) -> resolved ICD/JP code
    _build_relationship_codeable,       # (rel, display_map, lang) -> CodeableConcept
)
from clinosim.modules.output.fhir_r4.demographics.smoking_alcohol import (
    _bb_smoking_status,                 # bundle-builder
    _bb_alcohol_use,                    # bundle-builder
    _sdoh_effective_datetime,           # (ctx) -> ISO datetime str (SDOH anchor)
    _sdoh_performer_ref,                # (ctx) -> Practitioner reference str
)
```

## Determinism

Not applicable — every builder is pure over the input CIF. `_identity_cfg`
is `@lru_cache` so repeated per-country lookups are free; the parent
facade sorts NDJSON by id post-write.

## Dependencies

- `clinosim.countries` — `lang_for`.
- `clinosim.country_profile` — `country_profile(country).uses(...)` decides
  whether the JP Core / JP-CLINS / US Core elements (meta.profile, kanji /
  kana names, license identifier, NPI, US Core extensions) are emitted
  (Issue #3145); `lib/profile_meta.py` reads the profile URLs from
  `clinosim/codes/data/fhir-profiles-*.yaml`.
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — `system_coding`,
  `_social_category`, `build_address`, `build_telecom`, `to_fhir_date`,
  `BundleContext`, plus fragment helpers.
- `clinosim.modules.output.fhir_r4.lib.localization` — JP display
  localisation.
- `clinosim.modules.output.fhir_r4.lib.reference_data` — Practitioner
  qualification / role reference-data lookups.
- `clinosim.codes` — `get_system_uri`, `lookup` for LOINC / SNOMED /
  ICD / JP-Core / HL7 v3-RoleCode.
- `clinosim.locale.loader` — `load_identity_config` for JP payor +
  coverage constants, `load_practitioner_qualifications`.
- `clinosim.modules.family_history.engine.load_reference`,
  `clinosim.modules.sdoh.load_social_history` — display / code
  reference data.

## Constants and configuration

- **Patient identifiers** — JP payor / coverage constants come from
  [`clinosim/locale/jp/identity.yaml`](../../../../locale/jp/identity.yaml)
  via `load_identity_config`; the `_identity_cfg` cache keeps that
  lookup free.
- **Marital / language / coverage displays** — inline in `patient.py`
  (per-country display maps for the two enumerable resources that
  do not fit the standard `clinosim.codes` lookup pattern).
- **Profile URIs** — `practitioner.py` sets `JP_Practitioner` /
  `JP_PractitionerRole` inline on JP output; other JP Core /
  JP-CLINS / US Core profile URIs are stacked by
  [`../post_process/profile.py`](../post_process/profile.py). US
  Patients carry the US Core race / ethnicity / birthsex extensions
  and the USCDI v6 demographic elements (below).
- **USCDI v6 patient demographic elements (US only)** —
  `us_core_demographics.py` adds to the US Patient: the
  `us-core-individual-sex` extension (the recorded sex, always), the
  `us-core-genderIdentity` extension (adults, for the share with it on
  file, including "asked but declined"), the `us-core-tribal-affiliation`
  extension (American Indian and Alaska Native patients only, with
  `isEnrolled`), the `us-core-interpreter-needed` extension (always; a
  patient who needs one also gets that home language as
  `communication.language`), a middle name (the second `name.given`) and
  an email `telecom` (reserved example domains). `sexual_orientation.py`
  emits the `us-core-observation-sexual-orientation` Observation (LOINC
  76690-7, adults with an answer on file). Every decision comes from a
  hash of the patient id (`determinism.select_sha_bernoulli` /
  `sha_weighted_choice`), so no shared random stream is read and the
  CIF does not change. Shares, sources and codes are in
  [`clinosim/locale/us/sogi_demographics.yaml`](../../../../locale/us/sogi_demographics.yaml).
  `deceasedDateTime` is the death timestamp of the CIF (the expired
  encounter's discharge), as before.
- **Emergency-contact relationship coding** — `v2-0131#C` and the
  HL7 v3-RoleCode family relationship, displays from
  `codes/data/hl7-v2-0131.yaml` / `hl7-v3-rolecode.yaml` (English
  coding display, output-language label in `text`). The JP Core
  `JP_RelatedPerson` / US Core `us-core-relatedperson` profile is
  declared from `codes/data/fhir-profiles-{jp,us}-core.yaml`. The
  RelatedPerson also carries `gender` and `name.family` / `name.given`
  from the CIF contact sex and name parts, and the specific role code
  (FTH/MTH, BRO/SIS, SON/DAU, HUSB/WIFE; Issue #3599).
- **Family-history relationship coding** — HL7 v3-RoleCode (see the
  Issue #369 v23 regression rule documented in the
  [`family_history` module README](../../../family_history/README.md)
  — per-code JA displays are load-bearing).
- **Social-history SDOH anchor**: `_sdoh_effective_datetime`
  standardises the `effectiveDateTime` for smoking / alcohol / care-level
  by deriving it from the earliest encounter admission (matches
  `fhir_r4/encounters/care_level.py`, same pattern).

## Directory contents

```
clinosim/modules/output/fhir_r4/demographics/
  __init__.py                    namespace stub (builders imported by ../builder.py / ../lib/inline_bb.py)
  patient.py                     _build_patient + Coverage + payor Org + occupation + patient_ref + legacy allergy (~1,200 LOC)
  related_person.py              _bb_related_person + _build_emergency_contact_related_person (emergency contact)
  practitioner.py                _build_practitioner + _build_practitioner_role
  family_history.py              _bb_family_history + _resolve_family_history_code + _build_relationship_codeable
  smoking_alcohol.py             _bb_smoking_status + _bb_alcohol_use + _sdoh_effective_datetime + _sdoh_performer_ref
```

## Testing

```bash
pytest tests/unit -k "patient or practitioner or family_history_relationship or smoking or alcohol" -q
```

Individual test files: `test_fhir_family_history_*.py`,
`test_fhir_family_history_relationship.py` (Issue #369 guard),
`test_fhir_sdoh.py` (integration), and patient / coverage tests
under `tests/unit/output/`.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
