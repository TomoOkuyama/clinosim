# `fhir_r4/medications/` — MedicationRequest + MedicationAdministration builders (+ US MedicationDispense pass)

## Purpose

Emits the two medication FHIR R4 resources:
`MedicationRequest` (prescription — inpatient inflow, discharge
outflow, outpatient) and `MedicationAdministration` (MAR entry per
administered dose). JP path emits YJ code + optional MEDIS
`NOCODED` fallback per JP-CLINS Medication profile; US path emits
RxNorm. The JP `MedicationRequest.status='completed'` /
`intent='order'` pattern pin (imposed by `JP_MedicationRequest_eCS`)
is applied after the builder by
`_populate_condition_ai_mr_ecs_fields` in
[`../post_process/populate.py`](../post_process/populate.py); when
the builder-set status differs (e.g. `active`, or `stopped` for a
narrowed / discontinued
[`antibiotic`](../../../antibiotic/README.md) regimen), the original
status is preserved in a `note[]` text (Issue #3130: an undefined
`urn:` extension is not allowed by the eCS profile).

A stopped request states why it was stopped (Issue #4300): the request of
an order a stop marker names in `stops_order_id` carries the phrase of the
marker's `stop_reason` (`fhir_emit_text.medication_stop_reason_<key>`, in the
country's language, English where it has none) as `statusReason.text`, only
when its `status` is `stopped`. No code is emitted: no concept of the HL7
`medicationrequest-status-reason` code system says why a drug is stopped by a
bleed, a plan or a switch. In JP, where the eCS profile pins `status` to
`completed`, the reason is a note ("理由: ...") beside the actual-state
note and `statusReason` is absent, because a reason for `completed` would
contradict the status. A marker that names no order (`admission_hold`, a held
prophylaxis the enricher did not place) gives no reason.

An order stopped without a marker records its own reason in the CIF
(`Order.stop_reason`, Issue #4353: `superseded`, `oral_intake_resumed`,
`de_escalation`, ...; the post-stay flip writes the reason of the marker that
ends the order). The request states the order's own reason first and the
naming marker's otherwise (`order_stop_reason`), in the same slot.

A per-kg / per-m² prescription ("45mg/kg", "15-20mg/kg IV q12h") states
the amount to give (Issue #2991): `doseQuantity` is the written dose x
the patient's profile weight (or body surface area), capped by a written
maximum, the amount the MedicationAdministration records; the text keeps
the written dose as its basis ("540mg (45mg/kg) PO BID"). Rates and
continuous infusions are unchanged. Both builders take the patient's
`body=(height_cm, weight_kg)` (a child's body is the one charted on the
prescribing encounter, the weight Observation of that encounter, Issue
#3636; an adult keeps the profile body); `lib/dosage.prescribed_absolute_dose` is
the shared rule.

A prescription with a supply duration states `dispenseRequest.quantity`
(Issue #4764): the dose times the whole doses in that supply. It is written
only for a dose unit a pharmacy hands over (`{tablet}`, `{vial}`, `mL`;
[`../reference_data/dispense-quantity-units.yaml`](../reference_data/dispense-quantity-units.yaml)),
and not for an as-needed medicine. A phased discharge dose ("15mg PO BID x14
days, then 20mg PO daily") gives one `dosageInstruction` per phase, each
with the dose, frequency and length of its phase.

## Scope

- **In scope**: `_build_medication_request` (root prescription
  builder — inpatient / outpatient dispatch); `_build_discharge_medication_request`
  (discharge outflow with the `rxdc-` id prefix); `_build_medication_admin`
  (per-dose MAR); `_build_medication_request_meta` +
  `_build_medication_request_identifiers` (JP eCS meta +
  identifiers); `_build_category_block` + `_build_course_of_therapy_block`
  (MedicationRequest category + course-of-therapy CodeableConcepts
  using the terminology.hl7.org CodeSystems); ID prefixes:
  `DISCHARGE_RX_ID_PREFIX = "rxdc-"`, `OUTPATIENT_RX_ID_PREFIX =
  "rxopd-"`, `MEDICATION_REQUEST_KEY_SYSTEM =
  structural_key_system("medication-request-key")`; per-country
  supply-duration unit (the output language's `fhir_emit_text.unit_day`,
  code `_SUPPLY_DURATION_CODE = "d"`);
  JP YJ + MEDIS uncoded constants (`_JP_YJ_CODE_URI`,
  `_JP_MEDICATION_CODE_NOCODED_CS`,
  `_JP_MEDICATION_CODE_NOCODED_CODE = "NOCODED"`,
  `_JP_MEDICATION_CODE_NOCODED_DISPLAY = "標準コードなし"`).
- **Held home medication** (Issue #4352, `held_statement.py`): one
  `MedicationStatement` per `PersonRecord.held_medications` entry, emitted
  from the record of the stay that held the drug (`context` is that
  Encounter), id `mst-{sha256(encounter id + drug key)[:12]}`. An open hold
  is `on-hold` with `effectivePeriod.start` the hold date and
  `statusReason.text` the reason in the output language; a hold that ended
  is `active` from the day the drug is taken again, with a note stating the
  hold. US: base R4 (US Core 9.0.0 has no MedicationStatement profile).
  JP: `JP_MedicationStatement` (JP Core 1.2.0), standalone: JP-CLINS 1.13.0
  has no MedicationStatement profile and the eCS discharge-summary
  Composition takes only `JP_MedicationRequest_eCS`.
- **Out of scope**: prescription / MAR **generation**
  ([`order`](../../../order/README.md),
  [`simulator`](../../../../simulator/),
  [`antibiotic`](../../../antibiotic/README.md));
  drug code registries
  ([`clinosim/codes/data/{rxnorm,yj,hot7}.yaml`](../../../../codes/data/));
  discharge-medication reason / narrow-target dose defaults
  ([`antibiotic/_narrow_dose_defaults.py`](../../../antibiotic/_narrow_dose_defaults.py)).

### Pharmacy fills and adherence (US only, `dispense.py`)

Take-home prescriptions (the `rxdc-` / `rxopd-` MedicationRequests of an outpatient visit, an emergency visit and an inpatient discharge) are filled at a community pharmacy; each fill is one `MedicationDispense` (US Core 9.0.0 `us-core-medicationdispense`, USCDI v6 Medications: dispense). `build_medication_dispense_resources` runs in `_build_bundle` after the death and snapshot gates, on the MedicationRequests that survived them (as the Provenance pass does), so a dispense can only name a request that is in the export. Inpatient doses are MedicationAdministrations, not dispenses. A JP export gets none (JP Core has no MedicationDispense need that clinosim models), and no CIF field is added or changed.

The design, on the five axes:

- **Data quality**: `authorizingPrescription` is the MedicationRequest; `medicationCodeableConcept`, `subject` and `dosageInstruction` are copied from it; the first fill carries the prescribing Encounter as `context` (a refill happens at the pharmacy, with no encounter); `performer.actor` is a synthetic pharmacy Organization (`pharmacy-<key>`, listed in `reference_data/us-medication-dispense.yaml`, emitted with the facility master records); `type` is `FF` (first fill) or `RF` (refill) of `v3-ActCode`; the id is `mdsp-` + the hash of `{request id}-{fill number}` and the structural key is the identifier.
- **Clinical coherence**: `daysSupply` is the prescription's supply duration. `quantity` is the dose times the whole doses in that supply (`frequency x days / (period x days per period unit)`, rounded down), in the unit of the prescribed dose (for example 5 mg once a day for 30 days is 150 mg), and is left out when the dosage gives no exact count (an as-needed range, a rate, an open-ended supply). A chronic prescription is refilled every `daysSupply` days while it is valid, up to `refills_authorized`; an acute course, and a prescription that ended when its supply ran out, have no refill. The renewals the simulator writes at each follow-up visit are the chronic courses, so the refills only fill the time between a prescription and its renewal.
- **Temporal coherence**: a fill is handed over after the prescription was written (the first fill 30 to 360 minutes after it plus a delay in days, a refill at a pickup hour on or after the day the supply runs out), never on or after the renewal date, never after the end of the snapshot day, never on or after the day of death. A fill that was prepared and never collected is `cancelled` (FHIR: "the dispensed product was not and will never be picked up"), has `whenPrepared` and a `statusReasonCodeableConcept`, and no `whenHandedOver`; after a first fill that was not picked up there is no refill. `declined` (the pharmacy refused to dispense) is not used because no such event is modelled.
- **Module responsibility**: the module reads only the bundle entries (prescription, Patient birth date, snapshot date, death date), draws nothing from the simulation's random stream and writes no CIF field; the pharmacy list and every rate are data in `reference_data/us-medication-dispense.yaml`.
- **Statistical coherence**: the share of first fills never picked up is 28 % for a prescription with no earlier prescription of the drug in the export (a new start) and 13 % for a patient aged 18 or younger, read from Fischer et al., J Gen Intern Med 2010 (195,930 e-prescriptions: 72 % of new prescriptions and 87 % of those of patients aged 18 and younger were filled). The 15 % for a renewal, the 8 % for a refill, the pickup delays and times, the number of refills and the pharmacy list are modelling choices of this simulator, labelled as such in the file. Every draw is a `determinism.sha_*` hash of the request id, so the same options give the same fills and another prescription does not move this one's.

**Medication adherence** (`us-core-medication-adherence` extension, USCDI v6 Medications: adherence, on `MedicationRequest`): a renewed prescription carries one statement, asserted on the renewal date by the patient (`informationSource` SNOMED CT 116154003): the non-adherence finding (715036001) when no fill was picked up, otherwise the good-adherence finding (182884001) when at least 80 % of the days between the prescription and its renewal were covered by picked-up fills (proportion of days covered; 80 % is the standard threshold stated on the Pharmacy Quality Alliance adherence measures page, https://www.pqa.org/adherence-measures, read 2026-12-12), else the poor-adherence finding (400978007). A prescription that was not renewed states nothing: an unknown adherence is left unknown.

**Dose not given** (Issue #4761): a `MedicationAdministration` that is
`on-hold` (CIF `held`) or `not-done` (CIF `refused`) states why in
`statusReason[0].text` (R4 `statusReason`, 0..*, CodeableConcept, example
binding to the SNOMED CT reason-medication-not-given codes; neither JP Core
`JP_MedicationAdministration` nor any US profile constrains it). A held dose
carries its CIF `hold_reason` through `hold_reason_display` (any reason in
`locale/shared/medication_hold_reasons.yaml` in the output language, English
where a language has no text; a measured value such as `K 6.1 mmol/L` or a
reason with no table entry is shown as stored, never a key). A refused dose
carries `refusal_reason` when the CIF has one, else
`medication_administration_fhir.refused_dose` ("the patient refused the
dose", which is what the status records); no cause of a refusal is modelled,
so none is invented. No reason is stated for a held dose whose CIF has none.

### Chemotherapy cycle MR + MAR (v0.5 → v0.6.0)

For every `chemo_visit` LifeEvent, [`order`](../../../order/README.md)
emits one `MedicationRequest` plus one `MedicationAdministration` per
regimen `cycle_orders` drug — sharing the same `order_id` so this
subpackage's `_bb_medication_requests` / `_bb_medication_admins`
builders pair them cleanly at emit time. The JP path continues to
pin `MedicationRequest.status = "completed"` (see Purpose); the MAR side
carries `effectiveDateTime` = the cycle Day-1 administration
timestamp. Multi-day infusion drug expansion (e.g. FOLFOX's 46-h
5-FU) is not expanded — one MAR is emitted per
Day-1 drug.

## Public API

Every builder is registered with the parent facade
(`_BUNDLE_BUILDERS` in [`../builder.py`](../builder.py)) as
`_bb_medication_requests`, `_bb_discharge_medication_requests`,
and `_bb_medication_admins` — the low-level `_build_*` functions
live in `medications.py`:

```python
from clinosim.modules.output.fhir_r4.medications.medications import (
    _build_medication_request,
    _build_discharge_medication_request,
    _build_medication_admin,
    _build_medication_request_meta,
    _build_medication_request_identifiers,
    _build_category_block,
    _build_course_of_therapy_block,
    # ID prefixes + system URIs
    DISCHARGE_RX_ID_PREFIX,               # "rxdc-"
    OUTPATIENT_RX_ID_PREFIX,              # "rxopd-"
    MEDICATION_REQUEST_KEY_SYSTEM,        # structural key system URI
    MEDICATION_ADMINISTRATION_ID_PREFIX,  # "mar-"
)
```

The `_bb_*` registered names live in
[`../lib/inline_bb.py`](../lib/inline_bb.py)
(`_bb_medication_requests`, `_bb_discharge_medication_requests`,
`_bb_medication_admins`) — the split into a dedicated
`medications/` subpackage kept the fragment builders, not the
`_bb_*` registrations, per the FA-1 phased refactor.

## Determinism

The builders are pure over CIF orders + MAR records. The US dispense pass (`dispense.py`) draws nothing from the simulation's random stream: every choice (not picked up, pickup delay, pickup time, pharmacy) is a `determinism.sha_*` hash of the MedicationRequest id, so the same options give the same fills.

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`; `clinosim.countries` — `lang_for`.
- `clinosim.country_profile` — `profile.uses("jp_core")` gates the JP Core
  profile URLs and the `rpNumber` / `orderInRp` identifier slices,
  `profile.uses("jp_clins")` the eCS `nocoded` medication coding; the drug
  code system (`system_key_for("drug", country)`) decides whether codes come
  from the catalog by route (YJ) and whether RxNorm display / SCD rules
  apply (Issue #3202). Profile URLs come from `lib/profile_meta.py`.
- `clinosim.codes.ucum` — `ucum_quantity` (every UCUM Quantity).
- `clinosim.types.encounter` — `ACUTE_COURSE`, `ACUTE_COURSE_MAX_DAYS` (the course of a discharge prescription, `medications.py`; Issue #3998).
- `clinosim.modules.output.fhir_r4.lib.{common,context,dosage,fhir_time}` — dosage / route / status
  helpers.
- `clinosim.modules.output.fhir_r4.lib.ids` — `derive_opaque_id` +
  `structural_key_system`.
- `clinosim.modules.output.fhir_r4.conditions.primary_ref` —
  `primary_condition_ref_from_codes` for
  `MedicationRequest.reasonReference` /
  `MedicationAdministration.reasonReference` (lazy import); both omit
  `reasonReference` (the coded reason stays in `reasonCode`) when the
  principal diagnosis is a visit-reason Z-code, which has no Condition
  (Issue #3597).
- `..demographics.patient.patient_ref`,
  `..encounters.encounter.encounter_ref`.
- `clinosim.codes` — RxNorm / YJ / HOT display lookup;
  `clinosim.locale.loader.load_code_mapping`.
- Orders / MAR records are read as CIF dicts; no `clinosim.types`
  classes are imported.

## Constants and configuration

- **ID prefixes**: order-derived MedicationRequest ids are opaque
  `mr-{sha256(order_id)[:12]}` (`_resolve_mr_id`, Issue #853; the
  structural key survives in `identifier[]`); discharge outflow uses
  `DISCHARGE_RX_ID_PREFIX = "rxdc-"`; outpatient uses
  `OUTPATIENT_RX_ID_PREFIX = "rxopd-"`; MedicationAdministration
  uses `MEDICATION_ADMINISTRATION_ID_PREFIX = "mar-"`. The
  [`antibiotic`](../../../antibiotic/README.md) module additionally
  emits its regimens under `ABX_ORDER_REQ_PREFIX` — defined in
  [`antibiotic/engine.py`](../../../antibiotic/engine.py).
- **Terminology systems** (HL7 CodeSystem for `MedicationRequest`
  metadata):
  - `_MR_CATEGORY_SYSTEM = "http://terminology.hl7.org/CodeSystem/medicationrequest-category"`.
    Japanese output (JP Core) instead carries the JP Core prescription category (`JP_MedicationCategoryMERIT9_CS`: IHP / OHP / DCG), mapped in `locale/jp/code_mapping_medication_category.yaml` (`_jp_core_category_block`).
  - `_MR_COURSE_OF_THERAPY_SYSTEM = "http://terminology.hl7.org/CodeSystem/medicationrequest-course-of-therapy"`.
  - Two courses used: `_COURSE_CONTINUOUS =
    ("continuous", "Continuous long term therapy")` and
    `_COURSE_ACUTE = ("acute", "Short course (acute) therapy")`.
- **Supply-duration units**: JP emits `"日"` display,
  US emits `"d"` display, both with UCUM code `"d"`.
- **JP YJ code system**: `_JP_YJ_CODE_URI =
  "http://capstandard.jp/iyaku.info/CodeSystem/YJ-code"`. When a
  drug has no YJ mapping, the builder emits the JP eCS
  Medication_Common `NOCODED` fallback
  (`_JP_MEDICATION_CODE_NOCODED_CS`, `_JP_MEDICATION_CODE_NOCODED_CODE
  = "NOCODED"`, display `"標準コードなし"`).
- **JP `MedicationRequest.status = "completed"`** — pinned on JP
  output by `post_process/populate.py`
  (`_populate_condition_ai_mr_ecs_fields`) per
  `JP_MedicationRequest_eCS`; a differing builder status (`active`,
  `stopped`, …) is kept in a Japanese `note[]` text (Issue #3130).
  The JP dosage follows `JP_MedicationDosage_eCS` (Issue #3130,
  `reference_data/jp-medication-dosage-ecs.yaml`): `timing.code.text`
  states the usage, the uncoded usage coding carries the fixed
  `ダミー用法コード` display, an order's run period is the
  `PeriodOfUse` extension (bounds only as a Duration), and a rate is a
  per-day `rateRatio`. The builder itself
  sets `stopped` for stop orders (`MED_STOP_ORDER_ID_MARKER`).

## Directory contents

```
clinosim/modules/output/fhir_r4/medications/
  __init__.py                        namespace stub (builders imported by ../builder.py / ../lib/inline_bb.py)
  medications.py                     _build_medication_request + _build_discharge_medication_request + _build_medication_admin + JP eCS fragments
  dispense.py                        US Core MedicationDispense pass + adherence extension (settings: ../reference_data/us-medication-dispense.yaml)
```

## Testing

```bash
pytest tests/unit -k "medication_request or medication_admin or discharge_rx or fhir_medications" -q
pytest tests/integration -k "antibiotic or servicerequest_chain" -q
```

The `antibiotic` AD-60 audit plug-in
([`../../../antibiotic/audit.py`](../../../antibiotic/audit.py))
cross-verifies emit invariants on `_build_medication_request` +
`_build_medication_admin` through its `lift_firing_proof`.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
