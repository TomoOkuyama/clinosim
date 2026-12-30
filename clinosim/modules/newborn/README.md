# `clinosim.modules.newborn` — Newborn birth-admission clinical workup

## Purpose

Emits the clinical events every real neonatal chart carries during the
birth admission that no other module owns. Fills the gap between
`simulator/perinatal.py` (owns Encounter + Patient shells) and
`clinosim.modules.pediatric` (owns post-discharge well-child visits).

The module-boundary rationale + why a
dedicated module beats folding into `perinatal.py` or `pediatric/` is
in the [#1252 design comment](https://github.com/TomoOkuyama/clinosim/issues/1252).

## Scope

- **In scope**: birth-admission clinical events that fire on the
  baby-side CIF record (`condition_event.condition_type ==
  "newborn_birth"`). All of the following are implemented:
  - Vitamin K prophylaxis (`MedicationAdministration` — JP oral K2
    syrup on days 0 / 7 when inside the stay, US 1 mg IM).
  - Shift-cadence vital signs from the newborn's `baseline_vitals`
    (`VitalSignRecord`); each measurement varies around the baseline
    within the newborn normal range (`shift_vitals.measurement`: HR
    110-160, RR 30-60, T 36.5-37.5, SpO2 >= 95), drawn from a per-stay
    sub-stream (Issue #2989).
  - Apgar score at 1 min / 5 min (`Observation`, LOINC 9272-6 /
    9274-2).
  - AABR hearing screen (`Procedure`, SNOMED 413083006).
  - Tandem-MS metabolic mass screen (`Procedure`, SNOMED 428447008,
    plus `ServiceRequest` + `Specimen` + `Observation` +
    `DiagnosticReport` workflow). The report and its
    result name the per-country screening-laboratory `Organization`
    (`metabolic_screen.performer_organization` in the YAML) as
    `performer`.
  - Transcutaneous bilirubin (one trajectory per baby: a per-baby level shared by days 1-3, `bilirubin.level_correlation`, each day's marginal the configured normal; Issue #3668; a peak at or above `bilirubin.documentation_threshold_mg_dl` adds P59.9 neonatal jaundice to the birth encounter's diagnoses, Issue #3669), CCHD pulse-ox screen (`Observation`) and
    US erythromycin ophthalmic prophylaxis (`MedicationAdministration`;
    JP config declares no drug, so nothing is emitted).
- **Once-per-newborn dedup** (Issue #1736): the hearing and metabolic
  screens are gated by a module-level `(patient_id, SNOMED)` tracker, so
  one patient id gets each screen once. A child born during the run has
  its own `POP-NNNNNN` id (Issue #4764); only a record built without a
  population holding the mother uses `<mother_id>-BABY`. The tracker
  (`has_perinatal_baseline_emitted` /
  `mark_perinatal_baseline_emitted`), reset at the top of
  `clinosim.simulator.engine.run_beta` and by the autouse fixture in
  `tests/conftest.py`.
- **Birth diagnosis** (Issue #4877): the newborn's Z38.0-family code follows the
  mode of delivery and the country's ICD-10 variant (`perinatal.yaml`
  `newborn.birth_diagnosis_code`): US ICD-10-CM Z38.00 (vaginal) / Z38.01
  (cesarean); JP WHO ICD-10 has no such split, so both are Z38.0.
- **Out of scope**: NICU pathology (Z38.0 well-newborn only), multiple
  births (Z37.2 / 3 / 4 / 5, Z38.3x twins — singletons only), home /
  birth-centre deliveries (Z38.1 / Z38.2), post-discharge doses (e.g. the JP 1-month Vitamin K dose).

## Public API

```python
from clinosim.modules.newborn import (
    load_newborn_config,               # locale schedule loader (cached)
    is_newborn_birth_record,           # firing-gate predicate
    build_vitamin_k_administrations,   # (record, country) -> list[MedicationAdministration]
    build_newborn_shift_vitals,        # (record) -> list[VitalSignRecord]
    build_apgar_scores,                # (record) -> list[dict]
    build_hearing_screen_procedure,    # (record) -> ProcedureRecord | None
    build_metabolic_screen_procedure,  # (record, country) -> ProcedureRecord | None
    build_bilirubin_observations,      # (record) -> list[dict]
    build_cchd_pulse_ox,               # (record) -> list[dict]
    build_ophthalmic_prophylaxis,      # (record, country) -> list[MedicationAdministration]
    PERINATAL_BASELINE_SNOMEDS,        # {"413083006", "428447008"}
    has_perinatal_baseline_emitted,
    mark_perinatal_baseline_emitted,
    reset_perinatal_baseline_tracker,
    enrich_newborn,                    # POST_ENCOUNTER enricher entrypoint
)
```

`engine.build_metabolic_screen_workflow_data` (not re-exported) builds
the ServiceRequest / Specimen / DiagnosticReport payload. The payload carries
`collected_datetime` (heel-stick) and `result_datetime` (when the screening
laboratory reports, Issue #3358): days after collection, drawn from
`metabolic_screen.result_turnaround` (per country, ACHDNC time-frame goals for the
US, a Sapporo City figure for JP) from that shared draw. The FHIR
DiagnosticReport and Observation `issued` read `result_datetime`; a narrative
written before that time says the result is pending. The enricher always produces the result and reads no end date. A result that would be reported after the end date (AD-32, Issue #4344) is withheld by the output view (`simulator/snapshot_view.py::_view_newborn_screen`): the payload carries `result_pending` instead of `result_datetime` / `outcome_key` / `outcome_code` (counter `newborn.metabolic_screen.result_pending`), FHIR emits the DiagnosticReport as `registered`, the ServiceRequest as `active` and no result Observation; the heel-stick `Procedure` of the screen states no `outcome` either (it is not known before the result): `outcome_code` is left empty and `outcome_pending` is set by the same decision (Issue #4387). Once resulted, the collection `Procedure.outcome` is SNOMED 385669000 Successful for both verdicts (the specimen was obtained; `procedure_outcome` in `newborn_screening.yaml`); the pass / refer verdict is stated on the result Observation value and the DiagnosticReport `conclusionCode` as the SNOMED result concepts 260385009 Negative (pass) and 10828004 Positive (refer), `result_pass` / `result_refer` (Issue #4424). The hearing (AABR) `Procedure` is the test itself and no result resource is emitted for it, so its `Procedure.outcome` keeps carrying the verdict (`outcome_pass` / `outcome_refer`); a hearing result Observation is not part of this change. Every document reads the screen through the one status helper `document.narrative.context.newborn_metabolic_status` (not collected: nothing is said; collected: submitted, result pending; at or after `result_datetime`: the result).

## Where outputs land

`enrich_newborn` appends to the newborn record:

- `medication_administrations` — Vitamin K + ophthalmic prophylaxis.
  Each dose's `administered_by` is the giving nurse, picked by
  `enricher._set_giving_nurse` through
  `clinosim.modules.order.placed_order_mar.stable_nurse` — a nurse of
  the birth encounter's ward (else department) chosen stably by the
  order id, no RNG (Issue #2824).
  The standing order behind each dose carries the protocol dose through the
  order dose parser (`dose_quantity` / `dose_unit`; a dose with no numeric
  amount, such as the ophthalmic ribbon, is kept in `dose_text_en`), so the
  `MedicationRequest` states it (Issue #3595).
  An order that several doses are charted under (the JP vitamin K schedule)
  ends at its last dose in the stay (Issue #4042).
- `vital_signs` — shift vitals.
- `procedures` — hearing + metabolic screen `ProcedureRecord`s.
- `extensions["newborn"]` — `apgar`, `bilirubin`, `cchd_pulse_ox`,
  `metabolic_screen` payloads, rendered by the `_bb_newborn_*`
  bundle-builders in [`fhir_emit.py`](fhir_emit.py), which
  `clinosim/modules/output/fhir_r4/builder.py` imports.

## Enricher registration

Registered in `clinosim/simulator/enrichers.py` as
`POST_ENCOUNTER order=90`, always-on for JP and US locales:

- After `imaging` (same order 90, ties sort by name) so the module sees a
  fully-populated encounter.
- Before `supersede_orders` (91), which closes the medication orders of a
  finished stay, so the vitamin K / ophthalmic orders this module adds are
  closed at the newborn's discharge (Issue #2951).
- Before `triage` (93) and `document` (95), so any narrative that
  surfaces the Vitamin K administration finds the MAR entry already
  in place.

## Configuration

`reference_data/newborn_screening.yaml` — locale-specific protocol
parameters. Every clinically-meaningful constant lives here per repo
convention (constants live in yaml, not code); the engine
carries no hardcoded doses / days / drug names.

Top-level keys: `bilirubin`, `cchd_pulse_ox`, `ophthalmic_prophylaxis`,
`metabolic_screen`, `hearing_screen`, `apgar`, `shift_vitals`,
`vitamin_k`. The Vitamin K block, for example:

```yaml
vitamin_k:
  jp: {drug_name, dose, route, schedule_days, within_hours_of_birth, yj_code}
  us: {drug_name, dose, route, schedule_days, within_hours_of_birth, rxnorm_code}
```

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`, `set_attr_or_key`.
- `clinosim.codes` — `code_exists`, `display`, `loinc_for`, `snomed_for`, `procedure_anesthesia`, `ucum_quantity` and the LOINC / SNOMED maps.
- `clinosim.locale` — `t`, `language_slot`, `localized_field`, `narrative_label` (output text per language).
- `clinosim.countries` — `lang_for` (lazy import in `enricher.py`).
- `clinosim.datafiles` — `load_data_yaml`; `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`; `clinosim.determinism`.
- `clinosim.types` — `Order`, `OrderStatus`, `OrderType`, `MedicationAdministration`, `VitalSignRecord`, `ProcedureRecord`, `ChronicCondition`.
- `clinosim.modules.order` — `parse_dose_string`, `stable_nurse` (lazy, in-function import in `enricher.py`; the newborn medication orders reuse the dose parser and the MAR nurse picker).
- `clinosim.modules.output` — `dual_slot_concept`, `encounter_ref`, `patient_ref`, `wrap_as_identifier` (lazy, in-function import in `fhir_emit.py`; the FHIR emit helpers of the bundle builder).
- No other `clinosim.modules.*` is imported.

## Directory contents

```
clinosim/modules/newborn/
├── __init__.py            # Public re-exports (__all__)
├── engine.py              # Config loader, firing gate, per-event builders, perinatal-baseline dedup tracker
├── enricher.py            # enrich_newborn (POST_ENCOUNTER) + _set_giving_nurse
├── fhir_emit.py           # _bb_newborn_* bundle-builders imported by output/fhir_r4/builder.py
├── reference_data/
│   └── newborn_screening.yaml   # Locale-specific protocol parameters
├── README.md
└── README.ja.md
```

## Determinism

Vitamin K and ophthalmic prophylaxis are deterministic functions of the
birth-encounter admission datetime and the yaml schedule. Everything
sampled (shift vitals, Apgar scores, hearing / metabolic screen outcomes,
the metabolic result time, bilirubin values and CCHD SpO2 values) is
drawn from one generator per birth record, seeded by
`derive_sub_seed(master_seed, ENRICHER_SEED_OFFSETS["newborn"], <birth
encounter id>)` in `enrich_newborn` and passed to every builder as `rng`.
The same options give the same newborn; no label-keyed hash seeds remain.
The metabolic screen is drawn once (`sample_metabolic_screen`: verdict,
turnaround day, reporting hour) and the same `MetabolicScreenDraw` goes to
the heel-stick Procedure and the workflow payload, which both read the
result time. The giving nurse is a stable function of the order id
(`stable_nurse`), so it draws no RNG either. There is no Vitamin K coverage-miss / declined path.

## Testing

`tests/unit/modules/newborn/` — `test_vitamin_k.py`,
`test_shift_vitals.py`, `test_apgar.py`, `test_hearing_screen.py`,
`test_metabolic_screen.py`, `test_bilirubin_cchd_ophthalmic.py`,
`test_perinatal_baseline_dedup.py`, `test_newborn_giving_nurse_2824.py`
(giving nurse on the birth-admission doses, Issue #2824); FHIR shape in
`tests/unit/output/test_newborn_metabolic_screen_fhir_shape.py`.

## References

- JP MHLW 新生児 ビタミン K 欠乏性出血症予防 (2011 改訂, 3-dose oral
  schedule).
- AAP Guidelines for Perinatal Care 8th ed. (US Vitamin K 1 mg IM
  within 6 h of birth).
- FHIR R4 `MedicationAdministration` — the emit shape used by the
  existing `medications/` builder for the MAR entries.

Japanese counterpart: [`README.ja.md`](README.ja.md).
