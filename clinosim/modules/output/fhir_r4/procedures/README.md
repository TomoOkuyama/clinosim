# `fhir_r4/procedures/` — Procedure + Immunization + Device + nursing FHIR R4 builders

## Purpose

Emits every FHIR R4 resource in the "procedure & device" family:
`Procedure` (surgery + bedside + rehab), `Immunization`
(vaccine administration record), `Device` + `DeviceUseStatement`
(ICU devices — CVC / catheter / ventilator), the nursing survey
`Observation` (NEWS2 / GCS / Braden / Morse / Barthel scores +
intake / urine / fluid-output flowsheet rows), and the
oxygen-therapy `Procedure` (Issue #796 — derived from vitals
`on_supplemental_oxygen` flag with a `performedPeriod`).

`Immunization` lives here rather than under
[`../conditions/`](../conditions/README.md) because FHIR files
Immunization under the Procedure family; the naming preserves the
FHIR resource-family taxonomy.

## Scope

- **In scope**: `_build_procedure` (root Procedure builder — surgery
  / bedside / rehab dispatch, CPT for US + MHLW 診療報酬 K-code
  (`k-codes`) for JP; registry wrapper `_bb_procedures` lives in
  [`../lib/inline_bb.py`](../lib/inline_bb.py));
  the extra `bodySite` entries `_build_procedure` adds from the CIF
  `target_vessel` (SNOMED CT vessel) and `laterality` (SNOMED CT
  laterality qualifier) and the `note` for the `access_site` (Issue #3549).
  A procedure with no recorded site has no `bodySite`, and a side alone is not
  stated. `category` is the record's `category_code`, else the one
  `reference_data/procedure-category.yaml` gives its `procedure_type`;
  the secondary SNOMED coding `_build_procedure` attaches when
  `procedure_type` matches a phrase (`clinosim.codes.snomed.snomed_for_phrase`
  over `codes/data/procedure-phrase-to-snomed.yaml`, Issue #2363 —
  the former `procedure_name_snomed.py` / `.yaml` and
  `resolve_procedure_snomed` no longer exist);
  `_bb_immunizations` (adult vaccine history from
  `CIFPatientRecord.immunizations`);
  `_bb_device` + `_bb_device_use` (from `extensions["device"]`);
  `_bb_nursing_observations` (NEWS2 / GCS / Braden / Morse / Barthel
  + intake / output survey
  Observation cluster — this is the FHIR emit side; the compute
  functions live in
  [`../../../observation/nursing.py`](../../../observation/nursing.py));
  `_bb_oxygen_therapy` (Issue #796 — reads the per-therapy
  `on_supplemental_oxygen` flag off vitals to synthesise a
  `Procedure` with `performedPeriod` for continuous oxygen therapy;
  single-timestamp events dwell for `_SINGLE_TIMESTAMP_DWELL =
  timedelta(minutes=15)` around the flagged sample);
  `_SNOMED_OXYGEN_THERAPY = "57485005"`;
  `_bb_rehab_sessions` (Issue #3319 — one `Procedure` per CIF
  `RehabSession`: SNOMED session code per discipline from the clinician-role
  registry, `performedPeriod`, `performer` = the roster therapist with the
  therapist's SNOMED occupation as `function`; a refused session is
  `not-done` with `statusReason`).
- **Out of scope**: procedure / device / immunization / nursing
  **generation**
  ([`clinosim.modules.procedure`](../../../procedure/README.md)、
  [`clinosim.modules.device`](../../../device/README.md)、
  [`clinosim.modules.immunization`](../../../immunization/README.md)、
  [`clinosim.modules.observation`](../../../observation/README.md)
  for nursing scores and the vitals flag);
  `ImagingStudy` (that lives under
  [`../labs/imaging_study.py`](../labs/imaging_study.py) despite
  imaging being clinically procedural).

### Longitudinal service-line Procedure emission (v0.5 → v0.6.0)

Two additional Procedure code sets reach FHIR through the standard
`_build_procedure` path (no new resource-type builder needed) —
the sibling
[`clinosim.modules.procedure`](../../../procedure/README.md) module
constructs `ProcedureRecord` for both, and the FHIR post-process
pipeline picks up the code + display without further wiring:

- **Delivery Procedure** — JP no K-code (正常分娩 is uninsured; the JP
  Procedure carries the CPT coding, Issue #2340) / US CPT `59400` (routine obstetric care incl. vaginal
  delivery). Attached to mother-side delivery encounters emitted
  by [`clinosim/simulator/perinatal.py`](../../../../simulator/perinatal.py).
- **Radiation-therapy Procedure** — modality / dose / site come
  from the disease-YAML radiation block; the code + display are
  emitted by the standard Procedure builder, distinguished only
  by the code system.

## Public API

Every builder is registered with the parent facade
(`_BUNDLE_BUILDERS` in [`../builder.py`](../builder.py)). Direct
imports for cross-family consumers:

```python
from clinosim.modules.output.fhir_r4.procedures.procedures import _build_procedure
from clinosim.modules.output.fhir_r4.procedures.immunization import _bb_immunizations
from clinosim.modules.output.fhir_r4.procedures.device import _bb_device, _bb_device_use
from clinosim.modules.output.fhir_r4.procedures.nursing import _bb_nursing_observations
from clinosim.modules.output.fhir_r4.procedures.oxygen_therapy import (
    _bb_oxygen_therapy,
    _SINGLE_TIMESTAMP_DWELL,             # timedelta(minutes=15)
    _SNOMED_OXYGEN_THERAPY,              # "57485005"
)
```

## Determinism

Not applicable — pure builders over CIF procedures / immunizations /
`extensions["device"]` / vitals + nursing observations.

## Dependencies

- `clinosim.countries` — `lang_for`.
- `clinosim.country_profile` — `profile.uses("jp_core")` gates the JP Core
  profile URLs (from `lib/profile_meta.py`) and the NEWS2 LOINC coding the JP
  validators do not carry; the procedure code system decides which CIF code is
  the country's own and that a CPT code is not emitted where the system is
  another one (Issue #3202).
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — `BundleContext`,
  `survey_category`, `to_fhir_datetime`, fragment helpers;
  `lib.ids` — opaque ids.
- `clinosim.modules.output.fhir_r4.conditions.primary_ref` —
  `primary_condition_ref` for the oxygen-therapy
  `Procedure.reasonReference`.
- `..demographics.patient.patient_ref`,
  `..encounters.encounter.encounter_ref`.
- `clinosim.codes` — CPT / K-code / CVX / SNOMED display lookup;
  `clinosim.codes.snomed.snomed_for("oxygen_device", ...)`.
- `clinosim.modules.diagnosis.nonspecific_codes` (procedures).
- CIF records are read as dicts via `get_attr_or_key`; no
  `clinosim.types` classes are imported.
- `datetime`, `timedelta` — standard library (used by
  `_SINGLE_TIMESTAMP_DWELL` in oxygen_therapy).

## Constants and configuration

- **Procedure code dispatch** — US emits CPT
  (`http://www.ama-assn.org/go/cpt`); JP emits the MHLW 診療報酬
  K-code (`k-codes`, `urn:oid:1.2.392.200119.4.401`); a record-level
  `procedure_system_key` override (e.g. `snomed-ct`) takes
  precedence. JP output never carries CPT (Issue #3009): a procedure
  with no K-code keeps its Japanese `code.text` and a verified SNOMED
  coding when there is one.
- **Reason** (Issue #3868): `Procedure.reasonCode` / `reasonReference` are the
  encounter's primary diagnosis, except for a procedure with
  `indication_code` (a cancer's surveillance done on another visit), which
  carries that condition's code (country-mapped) and a reference to the
  patient's chronic Condition.
- **Surgical specimens** (`surgical_specimens.py`, Issue #3284): one
  Specimen per `ProcedureRecord.specimens_sent` entry. `type` is the
  SNOMED CT specimen concept (`snomed_for("specimen_type", key)`, dual
  slot with the `surgical_specimen` label as `text`);
  `collection.collectedDateTime` is the procedure end, `bodySite` the
  procedure's, `collector` the surgeon. R4 Specimen has no element for
  the collecting procedure, so the link is the R5
  `Specimen.collection.procedure` cross-version extension
  (`http://hl7.org/fhir/5.0/StructureDefinition/extension-Specimen.collection.procedure`)
  referencing the Procedure id (`procedure_structural_key`).
- **Oxygen therapy** (`oxygen_therapy.py`, Issue #796):
  - `_SNOMED_OXYGEN_THERAPY = "57485005"` — SNOMED CT code for
    oxygen administration.
  - `_SINGLE_TIMESTAMP_DWELL = timedelta(minutes=15)` — dwell
    window around a single-timestamp `on_supplemental_oxygen`
    vitals sample when building `Procedure.performedPeriod`.
  - Encounter-centric: every encounter with
    `on_supplemental_oxygen=True` vitals emits one Procedure whether
    or not an O2 Order exists; the session period is derived from
    the vitals flag (an Order, when present, only contributes the
    SpO2-target `note[]`).
- **Immunization emit** — CVX system + lot number written from
  `ImmunizationRecord.lot_number`; SHA-256-based lot generation
  lives in [`../../../immunization/engine.py`](../../../immunization/engine.py)
  (not Python's builtin `hash()`, which is salted per interpreter).
- **Device emit** — reads `extensions["device"]` (populated by
  [`../../../device/enricher.py`](../../../device/enricher.py) at
  POST_ENCOUNTER order=70). `DeviceUseStatement.timingPeriod` is
  derived from the per-device line-days count.
- **Implantable Device emit (US, Issue #4832)** — `implant_device.py`
  turns each entry of a procedure's `implants_used` (stent, pacemaker
  generator and leads, knee and hip prostheses, hip screws, nails,
  plates, spinal construct) into a US Core `us-core-device` Device and
  lists it in `Procedure.focalDevice`. The Device carries a GS1 UDI carrier
  (`udiCarrier.deviceIdentifier` = GTIN-14 with its check digit,
  `carrierHRF` = `(01)GTIN(11)YYMMDD(17)YYMMDD(10)LOT[(21)SERIAL]`),
  `manufactureDate`, `expirationDate`, `lotNumber`, `serialNumber` (only
  for a serialized device) — each equal to the value in the HRF — the
  SNOMED CT `type`, `manufacturer`, `modelNumber`, `deviceName` and the
  `patient`. `distinctIdentifier` is not emitted: US Core defines it for
  human cell and tissue products only. All values are synthetic and
  derived from a SHA-256 of the procedure's stable key (no random
  stream): the GTIN starts with GS1 prefix `989`, which GS1 General
  Specifications Release 18 (Figure 1.4.2-1) lists as reserved for future
  coupon identification, so no company prefix of that release begins with
  it, and invented makers; a later GS1 release could allocate the range.
  Prefix `04` (restricted circulation) is not used: the same document
  forbids Restricted Circulation Numbers in a GTIN (sections 2.1.8.1, 1.4.1.2). The device list (SNOMED code, maker, model,
  shelf life) is `../reference_data/implant-devices.yaml`; the
  manufacture date lies 30 to 540 days before the operation and the
  expiry date a shelf life after it, so the device is within its date on
  the day it is placed. US output only (`profile.uses("us_core")`); ICU
  Devices from `device.py` keep declaring no US Core profile. An
  operation after the snapshot date emits no Device.
- **Nursing survey Observation** — emits under
  `Observation.category = "survey"` for NEWS2 / GCS / Braden /
  Morse / Barthel and intake / urine / fluid-output rows. Per AGENTS.md AD-64 nursing_flowsheets vs
  nursing_assignment disambiguation, this is the emit side of the
  POST_RECORDS `enrich_nursing` enricher (order=20).

## Directory contents

```
clinosim/modules/output/fhir_r4/procedures/
  __init__.py                        namespace stub (builders imported by ../builder.py / ../lib/inline_bb.py)
  procedures.py                      _build_procedure (surgery + bedside + rehab)
  immunization.py                    _bb_immunizations (CVX + lot number)
  device.py                          _bb_device + _bb_device_use (from extensions["device"])
  implant_device.py                  _bb_implantable_device (US Core implantable Device with a GS1 UDI per implant, Issue #4832)
  nursing.py                         _bb_nursing_observations (NEWS2 / GCS / Braden / Morse / Barthel / intake-output survey Observation)
  oxygen_therapy.py                  _bb_oxygen_therapy + _SINGLE_TIMESTAMP_DWELL + _SNOMED_OXYGEN_THERAPY (Issue #796)
  rehab_sessions.py                  _bb_rehab_sessions (Procedure per RehabSession with its therapist performer, Issue #3319)
  surgical_specimens.py              _bb_procedure_specimens (Specimen per ProcedureRecord.specimens_sent, Issue #3284)
```

## Testing

```bash
pytest tests/unit -k "fhir_procedure or fhir_immunization or fhir_device or fhir_nursing or oxygen_therapy" -q
pytest tests/integration -k "procedure or hai" -q
```

Cross-verification: the `hai` AD-60 audit
([`../../../hai/audit.py`](../../../hai/audit.py)) exercises
`_bb_device` + `_bb_device_use` through its `lift_firing_proof`
because the HAI cascade consumes `extensions["device"]` line-days.
The Issue #796 oxygen-therapy contract is guarded by
[`tests/unit/output/test_fhir_oxygen_therapy_procedure.py`](../../../../../tests/unit/output/test_fhir_oxygen_therapy_procedure.py).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
