# `clinosim.modules.procedure` — surgical + bedside procedure and rehab generation

## Purpose

Owns per-encounter procedure emission for three families:

1. **Surgical procedures** (`simulate_surgery`) — called by
   `simulator/inpatient.py` when the disease protocol sets
   `requires_surgery`, reading the protocol's `procedure` block:
   returns `(ProcedureRecord, state_impacts)` with time to surgery,
   duration, EBL, anesthesia type, ASA class, intra-op complications
   mapped to SNOMED, and a SNOMED outcome code; `state_impacts` are
   physiology deltas the caller applies.
2. **Bedside procedures** (`generate_bedside_procedures`) —
   disease/condition-matched procedures from `_PROCEDURE_RULES`
   (the `bedside_rules` of `reference_data/procedure_rules.yaml`; e.g. urinary catheter, central / arterial line, LP,
   thoracentesis, paracentesis, NG tube, chest tube, cardioversion,
   transfusion, acute dialysis, ECG, IV line, splint / closed
   reduction, wound care, oxygen therapy) with severity-scaled base
   probability + sampled post-admission time offset. A separate
   `_ISSUE939_PROCEDURE_RULES` table (the yaml's `isolated_rules`; pacemaker, craniotomy,
   ileus tube, bowel resection; Issue #939) is drawn from the
   encounter RNG in a second loop.
3. **Post-op rehabilitation** (`generate_rehab_sessions`) — daily
   PT schedule from post-op day 1 through discharge, with
   early / mid / late phase activities, a pain model, skip-day and
   refusal probabilities. Every session records the roster therapist of
   the discipline (`therapist_id`, Issue #3319): the simulator picks it with
   `staff.assign_rehab_therapist` (deterministic per encounter and discipline,
   no RNG draw — the same therapist the encounter's CareTeam lists) and passes
   it in.
4. **Intubation** (`build_intubation_procedure`, Issue #2091) —
   deterministic intubation `ProcedureRecord` built by
   `simulator/daily_loop.py` when the state crosses the airway
   threshold.

Every scalar the engines consumed used to sit inline; the
three companion `_*_thresholds.py` files (Issue #637 sweep) lift
every one with a clinical citation.

## Revascularisation of an acute MI stay (Issue #4699)

`revascularization.py` chooses, per stay, a stent (PCI, type `coronary_pci`, CPT 92920 / K546), a bypass
(CABG, type `coronary_artery_bypass`, CPT 33533 / K552) or drugs only, from
`reference_data/revascularization.yaml` (shares by country and sex, stent timing, bypass timing, who has no
bypass; the bypass shares count all stays, so the draw among the others is scaled up). The choice and timing are hashes of the encounter id. A revascularised stay always orders coronary
angiography; a stay treated with drugs only orders it for a share. The stent is built by
`engine.build_pci_record`; the bypass goes through `simulate_surgery` (surgeon from general surgery, since the
roster has no cardiac surgery department) with blood loss applied on its operation day and daily physiotherapy
afterwards. The stay is not released before the procedure (bypass: plus the postoperative days), and a procedure
planned after a death or discharge is dropped. The angiography report agrees with the choice.

## Scope

- **In scope**: `simulate_surgery` (returns `ProcedureRecord` +
  state impacts); `generate_bedside_procedures`
  (severity-scaled probability + time-offset sampling);
  `generate_rehab_sessions` (`RehabSession` list from day 1 to
  discharge); `build_intubation_procedure`; `_derive_outcome`,
  `_map_complications` (internal helpers surfaced for tests);
  `ProcedureMeta` (per-procedure SNOMED category + body site).
- **Out of scope**: procedure-code YAMLs
  ([`clinosim.codes`](../../codes/)), procedure encounter timeline
  ([`clinosim.modules.encounter`](../encounter/README.md)), FHIR
  `Procedure` emission
  ([`clinosim.modules.output.fhir_r4.procedures`](../output/fhir_r4/procedures/README.md)),
  imaging-order construction — that is
  [`clinosim.modules.imaging`](../imaging/README.md).

### Longitudinal service-line Procedures (v0.5 → v0.6.0)

Two additional Procedure surfaces sit alongside the surgical /
bedside / rehab trio above and reach FHIR via the same
`ProcedureRecord` shape:

- **Delivery Procedure** — attached to every mother-side perinatal
  delivery Encounter (see
  [`clinosim.modules.encounter`](../encounter/README.md)). Code:
  US CPT `59400` (JP: no K-code — 正常分娩 is uninsured; Issue #2340), CPT
  `59400` (routine obstetric care incl. vaginal delivery). Emitted
  by [`clinosim/simulator/perinatal.py`](../../simulator/perinatal.py)
  with the shape coming from
  [`clinosim/locale/shared/perinatal.yaml`](../../locale/shared/perinatal.yaml)
  `procedure` block; not routed through `simulate_surgery`.
- **Radiation-therapy Procedure** — attached to radiation
  encounters in the oncology service line; the Procedure carries
  JP code `M001` (体外照射) or US CPT `77412` (radiation treatment
  delivery, complex), configured in the `_radiation_therapy` block of
  `chronic_followup.yaml` (#2200), on ~40 % of follow-up visits whose
  `locale/shared/chronic_followup.yaml` entry sets
  `radiation_therapy_eligible: true` (Issue #957). Emitted inline by
  [`clinosim/simulator/outpatient.py`](../../simulator/outpatient.py)
  with an encounter-hashed RNG; not routed through `simulate_surgery`
  either.

Both retain the canonical `ProcedureRecord` fields so the FHIR
adapter ([`output/fhir_r4/procedures/`](../output/fhir_r4/procedures/README.md))
can emit them without a new resource-type builder.

## Public API

```python
from clinosim.modules.procedure import (
    ProcedureRecord,             # dataclass (from types.procedure, re-exported)
    RehabSession,                # dataclass (from types.procedure, re-exported)
    simulate_surgery,            # (patient, disease_id, encounter_id, admission_datetime, protocol, rng,
                                 #  country, surgeon_id="", anesthesiologist_id="", operating_rooms=2)
                                 #  -> (ProcedureRecord, dict[str, float])
    generate_bedside_procedures, # (patient_id, encounter_id, disease_id, admission_datetime, severity, rng,
                                 #  country, *, performer_id) -> list[ProcedureRecord]
    generate_rehab_sessions,     # (patient_id, encounter_id, surgery_date, total_days, rng,
                                 #  country) -> list[RehabSession]
)
from clinosim.modules.procedure.engine import (
    build_intubation_procedure,  # (patient_id, encounter_id, start, country, procedure_id, *, performer_id)
                                 #  -> ProcedureRecord
    age_gated_procedures,        # (patient_id, encounter_id, rules, age_days, start, first_index, country,
                                 #  *, performer_id) -> list[ProcedureRecord]
)
```

Internal `ProcedureMeta` in `engine.py` carries the per-procedure
SNOMED `category_code` + `body_site_code`, loaded (with the outcome
and complication SNOMED codes) from
[`clinosim/codes/data/procedure-snomed-metadata.yaml`](../../codes/data/procedure-snomed-metadata.yaml).
CPT / K-code / names / anesthesia per bedside procedure come from the
procedure catalog (`clinosim.codes.procedures.bedside_procedures()`
over `codes/data/clinosim-procedure-catalog.yaml`, Issue #2263) and are
projected into the `_BEDSIDE_PROCEDURES` tuple list in `engine.py`.

Specimens (Issue #3284): a resection records the tissue it sends to
histopathology in `specimens_sent`, as `specimen_type` keys of
`codes/data/snomed-maps.yaml` (`appendix`, `gallbladder`,
`colon_segment`), copied from the catalog's `specimens` table
(`clinosim.codes.procedures.procedure_specimens`) by `simulate_surgery`
and the bedside path. Catalog data, no draw. The operative / procedure
note lists them by label and the FHIR output emits one Specimen each.

Implants (Issue #3406): a procedure that leaves a device records it in
`implants_used`, as keys of `locale/shared/narrative_op_implants.yaml`
(en + ja). The device comes from the disease protocol's
`procedure.implants`, else from the catalog's `implants` table
(`clinosim.codes.procedures.procedure_implants`: drug-eluting stent for
PCI, pacemaker generator and leads, knee prosthesis, volar locking plate);
hip-fracture surgery draws its nail / screw / prosthesis with the
operation from the protocol's `procedure.alternatives` (Issue #4501). No
other draw, and no size or model (not modelled). The operative note's equipment
line states them and says "none" only when the list is empty.

Blood loss, ASA class and anesthesia (Issue #3257): `ProcedureRecord`
defaults are empty (`estimated_blood_loss_ml` / `asa_class` None,
`anesthesia_type` ""), meaning not recorded. Only `simulate_surgery`
sets blood loss (disease YAML `procedure.estimated_blood_loss_ml`) and
an ASA class. A surgical record's
anesthesia is one the disease file allows: `general`; `spinal or general`
(share: `spinal_anesthesia_probability`); or
`regional (brachial plexus block) or general` (share: the file's
`regional_anesthesia_probability`, Issue #5196). Any other wording is
rejected when the file is loaded. A bedside, age-gated or intubation record takes the
catalog's anesthesia and the caller's `performer_id` (the encounter's
attending) as `primary_surgeon_id`, and has no blood loss or ASA class.

Aftercare (Issue #3257): each catalog entry with a procedure or operative
note carries an `aftercare` category (`urinary_catheter`, `central_line`,
`vascular_access`, `surgical_wound`, ...; read by
`clinosim.codes.procedures.procedure_aftercare`). The notes write the
category's `procedure_aftercare.<category>` phrase as the post-procedure
plan; a type without one gets the `general` plan.

## Determinism

- No sub-seed offset in `ENRICHER_SEED_OFFSETS`. Every entry point
  is pure with respect to the `rng` argument the caller passes.
- The `_ISSUE939_PROCEDURE_RULES` loop in `generate_bedside_procedures`
  draws from the same `rng` as the bedside loop before it.
- Site details (Issue #3549, `details.procedure_details(proc_type,
  encounter_id, rng, disease_id)`) draw from the caller's `rng` (the stay's
  stream) only when no canonical side exists: the side of a paired-site operation, the
  access site and target vessel of a PCI and the insertion vein of a
  central line come from the stay's canonical side where one exists
  (`disease.laterality.stroke_lesion_side` for a stroke craniotomy,
  `imaging.engine.imaging_laterality` for hip / knee / wrist operations,
  so the operated side is the imaged side) and otherwise from `rng`; a type
  with no configured detail draws nothing.
- Bedside durations (Issue #3550) are still one `rng.normal` draw per
  procedure; the catalog's `duration_minutes: {mean, sd, min, max}` only
  changes the value, so the stream position is the same as with the old
  single default.
- Complication sampling uses `rng.random()` gated by
  `procedure_parameters.yaml` probabilities; outcome derivation is a
  deterministic mapping from the sampled complication list (none →
  success, otherwise partial).

## Dependencies

- `clinosim.modules._shared` — `is_jp`.
- `clinosim.codes` — `data_table` (`procedure-snomed-metadata`);
  `clinosim.codes.procedures.bedside_procedures` (procedure catalog).
- `clinosim.datafiles` — `load_data_yaml` (`procedure_rules.yaml`);
  `clinosim.locale.loader.load_code_mapping`.
- `clinosim.modules.procedure._parameters` — loader of
  `reference_data/procedure_parameters.yaml` (Issue #5186).
- `clinosim.modules.procedure._bedside_thresholds` /
  `_rehab_thresholds` / `_surgery_thresholds` — the fallback
  multiplier of an unknown severity, the rehabilitation pain-model
  coefficients and the state-impact coefficients of surgery.
- `clinosim.types.procedure` — `ProcedureRecord`, `RehabSession`.
- `numpy`, `pydantic` (`_Rule`, `_ProcedureRulesConfig`).
- `clinosim.modules.disease` — `stroke_lesion_side` (lazy, in-function import).
- `clinosim.modules.document` — `load_disease_exam` (lazy, in-function import).
- `clinosim.modules.imaging` — `imaging_laterality` (lazy, in-function import).
- `clinosim.modules.disease` — also `known_disease_ids`.
- `clinosim.modules.encounter` — `known_condition_ids`.

## Constants and configuration

- **Procedure parameters** ([`reference_data/procedure_parameters.yaml`](reference_data/procedure_parameters.yaml),
  Issue #5186): default operation time and blood loss (the protocol
  `procedure` block overrides them) with their floors, spinal-anesthesia
  probability, ASA class ladder, intra-operative complication
  probabilities; severity multipliers, timing and default duration of
  bedside procedures; rehabilitation start day, session hour, skip and
  refusal probabilities, phase boundaries and participation / progress
  cut-offs. Checked at load by the models in `_parameters.py`. The
  time-to-surgery defaults and the session length per country are in
  `locale/<cc>/care_practice.yaml`.
- **Coefficients in Python**: `_surgery_thresholds.py` (bleeding
  multiplier, post-op state-impact deltas), `_rehab_thresholds.py` (pain
  model) and `_bedside_thresholds.py` (multiplier of an unknown
  severity label). Per-procedure base probabilities are data: see
  `reference_data/procedure_rules.yaml` below. The hip-fracture
  procedure split is `procedure.alternatives` of `hip_fracture.yaml`
  (Issue #4501).
- **Procedure rules** ([`reference_data/procedure_rules.yaml`](reference_data/procedure_rules.yaml),
  Issue #2525): `bedside_rules` (drawn from the encounter RNG →
  `_PROCEDURE_RULES`) and `isolated_rules` (the Issue #939 interventions, also
  drawn from the encounter RNG → `_ISSUE939_PROCEDURE_RULES`), each a list
  of `{diseases, procedures: {type: base probability}}`. Loaded by
  `_load_procedure_rules` and validated by the `_ProcedureRulesConfig` /
  `_Rule` Pydantic models (known disease / ED-condition ids, known
  procedure types, probabilities in `[0, 1]`). Rule order is
  load-bearing (draw order).
- **Procedure details** ([`reference_data/procedure_details.yaml`](reference_data/procedure_details.yaml),
  Issue #3549): which procedure types carry a side (and where it comes
  from) and the weights of the PCI target vessel / access site and of the
  central-line vein; validated at load by `details.py` (keys must exist in
  the `snomed-maps.yaml` maps `coronary_vessel`, `arterial_access_site`,
  `central_vein`). The weights are clinosim modelling choices, not figures
  from a published series. `ProcedureRecord` gains `laterality`,
  `access_site` and `target_vessel`; a central line's vein is its
  `body_site_code`. FHIR `Procedure.bodySite` carries the vessel and the
  SNOMED laterality qualifier; the access site is a `note`.
- **Bedside durations** (Issue #3550): per-type `duration_minutes` in
  `codes/data/clinosim-procedure-catalog.yaml` (modelling choices, not
  published figures); a type without one keeps the
  `bedside.default_duration_minutes` of `procedure_parameters.yaml`.
- The module also reads the disease protocol passed in, the SNOMED
  metadata yaml and the procedure catalog under `clinosim/codes/data/`.

## Directory contents

```
clinosim/modules/procedure/
  __init__.py                        re-exports 5 symbols
  engine.py                          simulate_surgery + generate_bedside_procedures + generate_rehab_sessions + build_intubation_procedure
  _parameters.py                     loader + schema of reference_data/procedure_parameters.yaml (Issue #5186)
  _bedside_thresholds.py             multiplier of an unknown severity label
  _rehab_thresholds.py               rehab pain-model coefficients
  _surgery_thresholds.py             surgery state-impact coefficients
  details.py                         side / PCI vessel + access site / central-line vein per (encounter, procedure type), validated at load (Issue #3549)
  reference_data/
    procedure_rules.yaml             bedside_rules + isolated_rules (disease → procedure base probability, Issue #2525)
    procedure_parameters.yaml        surgery, bedside-procedure and rehabilitation values (Issue #5186)
    procedure_details.yaml           side, PCI vessel / access-site and central-line vein weights (Issue #3549)
  SPEC.md                            extended design reference (not runtime)
```

The module has **no `enricher.py` and no `audit.py`**.

## Enricher wiring

Not applicable — this module is imperatively invoked by the
encounter simulators, not registered with
`register_builtin_enrichers`. It has no seed offset in
`ENRICHER_SEED_OFFSETS`.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | Once per admission: `simulate_surgery` + `generate_rehab_sessions` when `protocol.requires_surgery`, then `generate_bedside_procedures`. |
| Emergency encounter | [`clinosim/simulator/emergency.py`](../../simulator/emergency.py) | Calls `generate_bedside_procedures` for ED bedside acts. |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | Calls `build_intubation_procedure` when the airway threshold is crossed. |
| FHIR Procedure builder | [`clinosim/modules/output/fhir_r4/procedures/`](../output/fhir_r4/procedures/) | Reads `ProcedureRecord` (+ oxygen-therapy performedPeriod) to emit FHIR `Procedure`. |

## Testing

```bash
pytest tests/unit -k "procedure or oxygen_therapy_procedure" -q
```

Individual files:

- [`tests/unit/modules/procedure/test_procedure_types.py`](../../../tests/unit/modules/procedure/test_procedure_types.py)
  — dataclass shape.
- [`tests/unit/modules/procedure/test_procedure.py`](../../../tests/unit/modules/procedure/test_procedure.py)
  — `simulate_surgery` + bedside + rehab behaviour.
- [`tests/unit/modules/procedure/test_procedure_fhir_fields.py`](../../../tests/unit/modules/procedure/test_procedure_fhir_fields.py)
  — FHIR field consistency guard.
- [`tests/integration/test_escalation_procedure_emission.py`](../../../tests/integration/test_escalation_procedure_emission.py)
  — escalation-driven procedure emission end-to-end.
- [`tests/unit/output/test_fhir_procedure_jp_text.py`](../../../tests/unit/output/test_fhir_procedure_jp_text.py)
  — JP display text guard.
- [`tests/unit/output/test_fhir_oxygen_therapy_procedure.py`](../../../tests/unit/output/test_fhir_oxygen_therapy_procedure.py)
  — oxygen-therapy `performedPeriod` derived from vitals flags
  (Issue #796).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
