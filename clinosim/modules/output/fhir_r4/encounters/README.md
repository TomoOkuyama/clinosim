# `fhir_r4/encounters/` — Encounter + CareTeam + CareLevel + facility + Endpoint builders

## Purpose

Emits every FHIR R4 resource in the encounter + operational-context
family: `Encounter`, `CareTeam` (attending physician + primary nurse
— 2-name scope per AGENTS.md AD-64), `Endpoint` (DICOM WADO base
URL per imaging study), `Location` + `Organization` for the
facility (built once as a facility Bundle at FHIR export time), and the
custom JP `CareLevel` (要介護度) social-history `Observation`.

## Scope

- **In scope**: `_build_encounter` (root Encounter builder; an ICU-transferred
  inpatient stay's `classHistory` ends the ICU segment at the record's
  `icu_discharge_day` and adds a ward segment after it, Issue #3555);
  `_bb_care_teams`
  + `_build_care_team` + `CARE_TEAM_ID_PREFIX = "careteam-"` +
  `care_team_fhir.category_display` (YAML) — 2-name scope contract
  (`CareTeam.name` is the localized category plus the encounter start date,
  `care_team_fhir.name_dated`, never the encounter key, which is in
  `identifier`, Issue #4760)
  (participant[0] = attending, participant[1] = nurse only when
  `primary_nurse_id` is non-empty; participant[] never `[]`);
  `_bb_endpoints` + `_build_endpoint` + `DICOM_WADO_RS_CONNECTION_TYPE
  = "dicom-wado-rs"` + `_DEFAULT_WADO_BASE_URL`;
  `_build_facility_bundle` (Location + Organization Bundle written
  once per cohort at export time); `_bb_care_level` +
  `_CARE_LEVEL_LOINC = "80391-6"` (extracted from `_fhir_sdoh.py` by
  PR2 G2 — social-history Observation with JP `jp-care-level`
  valueCodeableConcept).
- **Out of scope**: encounter *simulation*
  ([`clinosim.simulator`](../../../../simulator/)); the facility
  operational-state model
  ([`clinosim.modules.facility`](../../../facility/README.md)); the
  staff roster + `assign_staff` dispatch
  ([`clinosim.modules.staff`](../../../staff/README.md)); the
  imaging chain that produces the `ImagingStudy` referenced by
  `Endpoint` ([`clinosim.modules.imaging`](../../../imaging/README.md));
  the 要介護度 assignment
  ([`clinosim.modules.care_level`](../../../care_level/README.md)).

### Profile-mandated encounter structure (Issue #3155)

`_apply_encounter_type_profile` (end of `_build_encounter`) applies the structure a country's profile mandates for an encounter type, from `locale/<cc>/encounter_type_profiles.yaml`: the `class` coding, the `serviceProvider` Organization and the declared profile with `meta.lastUpdated` at the end of the visit. JP lists `checkup`: a health-checkup Encounter is a JP-eCheckup `JP_Encounter_eCheckupGeneral` (class `encounter-category#checkup` 健診, serviceProvider `hospital-main`). A type the file does not list, and every US encounter, keeps the default (HL7 v3 ActCode class, department serviceProvider).

### Perinatal + oncology encounter shapes (v0.5 → v0.6.0)

`_build_encounter` now handles the extra encounter shapes from the
longitudinal service lines (see
[`../../../encounter/README.md`](../../../encounter/README.md) §
"Longitudinal service-line encounter shapes"):

- **Newborn-side link** — when the CIF encounter carries
  `admit_source = "born"` (`AdmitSource.BORN` value in
  [`clinosim/codes/hl7_encounter.py`](../../../../codes/hl7_encounter.py)),
  `Encounter.hospitalization.admitSource` maps that via
  `dual_slot_concept("hl7-admit-source", ...)` and the sibling
  `admit_source_encounter_id` becomes the newborn's `Encounter.partOf`
  → mother's delivery encounter. The partOf link and the synthetic
  ED bridge Encounter are added by `_bb_encounters` in
  [`../lib/inline_bb.py`](../lib/inline_bb.py), not by
  `_build_encounter` (which only sets partOf for readmissions). Same `admit_source_encounter_id`
  slot is reused for the historical ED→inpatient linkage (CY7-05).
- **Delivery encounter (mother side)** — a standard inpatient
  Encounter with `type` reflecting the OB visit reason (from
  `perinatal.yaml::encounter.visit_reason`) and no special
  builder-side handling beyond the standard admission / discharge dx `O80`
  (DD) with `Z37.0` as a secondary diagnosis (CM, Issue #3913) routing.
- **Chemo / radiation encounters** — outpatient Encounters
  emitted from `chemo_visit` / radiation LifeEvents. No new
  builder needed; the accompanying MedicationRequest +
  MedicationAdministration + Procedure resources come from the
  sibling `medications/` and `procedures/` builders.

## Public API

Every builder is registered with the parent facade
(`_BUNDLE_BUILDERS` in [`../builder.py`](../builder.py)). Direct
imports for cross-family consumers:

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

## Determinism

Not applicable — pure builders over CIF. No RNG; parent facade sorts
NDJSON by id.

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`; `clinosim.countries` — `lang_for`.
- `clinosim.country_profile` — the JP Core profile URLs (from
  `lib/profile_meta.py`, including `Location`) and the JP-CLINS eCS hospital
  Organization (identifier, telecom from `locale/<cc>/facility_identity.yaml`,
  address) follow `profile.uses("jp_core" | "jp_clins")` (Issue #3203).
  In US output (`profile.uses("us_core")`, Issue #4832) the hospital
  Organization carries the hospital's NPI (a valid 10-digit number, Luhn check
  digit over `80840` + 9 digits), phone and address from
  `locale/us/facility_identity.yaml`; every Location declares
  `us-core-location` and carries an identifier (the NPI plus a local key on
  the building Location, the local key on the others), and every Location
  except a bed carries the hospital's phone and street address. All values are
  synthetic.
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — `BundleContext`,
  `system_coding`, `_social_category`, `loinc_coding`,
  `attach_ecs_institutional_extensions`.
- `clinosim.modules.output.fhir_r4.conditions.primary_ref` —
  `primary_condition_ref` for `Encounter.reasonReference` +
  `Encounter.diagnosis[].condition`; `encounter_diagnosis_condition_ids`
  lists the `encounter-diagnosis` Conditions the Condition builder emitted for
  an encounter, and `Encounter.diagnosis[]` references every one of them
  (secondary / in-stay complication / external-cause Conditions as `CM`,
  ranked after the principal diagnosis; Issue #3597). The in-stay
  hospital-acquired infection Conditions are built after the Encounters, so
  their ids come from `conditions.hai.hai_condition_ids_by_encounter` and are
  appended last as `CM` (Issue #3761).
- `clinosim.modules.output.fhir_r4.demographics.smoking_alcohol` —
  `_sdoh_effective_datetime` (care_level reuses the SDOH anchor).
- `clinosim.codes` — LOINC + SNOMED display lookup.
- `..demographics.patient.patient_ref`; `..lib.ids` (opaque ids).
- `clinosim.codes.hl7_encounter.ActPriority`,
  `clinosim.codes.snomed.snomed_for("encounter_type", ...)`,
  `clinosim.modules.diagnosis.nonspecific_codes`,
  `clinosim.modules.imaging.engine.ENDPOINT_ID_PREFIX`,
  `clinosim.modules.staff.engine.roster_departments`.
- CIF encounters are read as dicts; no `clinosim.types` classes are
  imported.

## Constants and configuration

- **`CARE_TEAM_ID_PREFIX = "careteam-"`** — imported by
  [`../../../document/audit.py`](../../../document/audit.py) into
  the 49-check `lift_firing_proof`.
- **CareTeam 2-name scope** (AGENTS.md AD-64): participant[0] is
  ALWAYS emitted (uses `"UNKNOWN"` placeholder when
  `attending_physician_id` is empty); participant[1] (nurse) is
  emitted ONLY when `primary_nurse_id` is non-empty. This keeps
  `participant[]` non-empty per FHIR R4 cardinality even in the
  attending-only case.
- **`_CARE_LEVEL_LOINC = "80391-6"`** — LOINC observation code for
  the JP 要介護度 social-history Observation
  (`text = "要介護度"` on JP; `"Long-term care need level"` on US).
- **`DICOM_WADO_RS_CONNECTION_TYPE = "dicom-wado-rs"`** —
  `Endpoint.connectionType.code`. `_DEFAULT_WADO_BASE_URL`
  (`https://wado.clinosim.example/dicomweb`) is the placeholder
  base URL emitted when `hospital_config.imaging.wado_base_url` is
  not set.
- **Facility Bundle**: `_build_facility_bundle` composes one
  Location + Organization Bundle from `hospital_config` at
  cohort-export time; `convert_cif_to_fhir` applies the same
  post-process passes to each entry and writes them into the
  per-resource-type NDJSON files (there is no separate
  `_facility.json`).

## Directory contents

```
clinosim/modules/output/fhir_r4/encounters/
  __init__.py                    namespace stub (builders imported by ../builder.py / ../lib/inline_bb.py)
  encounter.py                   _build_encounter root builder
  care_team.py                   _bb_care_teams + _build_care_team + CARE_TEAM_ID_PREFIX
  care_plan.py                   _bb_care_plans (US Core CarePlan: assessment and plan per chronic visit / discharge; design in ../conditions/README.md)
  care_level.py                  _bb_care_level (custom Observation, JP 要介護度)
  endpoint.py                    _bb_endpoints + _build_endpoint + DICOM_WADO_RS_CONNECTION_TYPE
  facility.py                    _build_facility_bundle (Location + Organization master Bundle)
```

## Testing

```bash
pytest tests/unit -k "encounter or care_team or care_level or endpoint or facility" -q
pytest tests/unit -k fhir_care_level -q
pytest tests/integration -k "encounter or hai" -q
```

The `document` AD-60 audit plug-in
([`../../../document/audit.py`](../../../document/audit.py))
cross-verifies `CARE_TEAM_ID_PREFIX` + CareTeam emit invariants
(2-name scope + participant[] non-empty).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
