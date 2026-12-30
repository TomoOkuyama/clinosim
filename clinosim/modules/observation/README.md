# `clinosim.modules.observation` — lab results, nursing flowsheets, microbiology

## Purpose

Owns three related emission-layer concerns for observed clinical data:

1. **Lab-value engine** (`engine.py`) — canonical lab naming +
   panel decomposition (`lab_aliases.yaml`, `lab_panels.yaml`),
   sex-banded reference ranges, physiologic clamping,
   noise / variability injection, precision rounding, and reference-
   range flag assignment. `generate_lab_result` is the shared
   value-generation step (variability + rounding, or a categorical
   draw for qualitative tests) the simulators call before building
   a lab `OrderResult`; `determine_flag` assigns the H / L /
   critical flag (a result at or above a `panic_thresholds` high cut-off,
   or below a low one, is critical: K >= 6.5 mmol/L, #3334). A patient on a drug listed under `therapeutic_ranges`
   in `reference_range_lab.yaml` (INR on warfarin) is judged against that
   therapeutic range instead (`therapeutic_range`, #2205). A drug a stop
   marker ended stays in effect for its washout after the stop
   (`medication_effect_washout.yaml`; warfarin 5 days, FDA label) and its
   effect fades linearly over it (`medication_effect_share`, #4178).
   A home medication held on admission (by a disease protocol or for the
   kidneys) follows the same rule from the admission day: its stop marker ends the course the patient
   was on before admission (#4270). Over that washout the drug still acts on
   the value but is no longer given: from the day after the stop day the
   result is judged against the general range, not the therapeutic range
   (`medications_being_given`, #4280). A drug started in the stay rises to its
   full effect over its onset (`medication_effect_onset.yaml`; warfarin 4
   days, FDA label) and is in effect, and judged by the therapeutic range,
   from the day after its order day; a stop or a restart moves the effect
   from the level reached (#4274). A row may name the indication the patient
   is anticoagulated for and then applies only to it (Japanese venous
   thromboembolism 1.5-2.5 beside the atrial fibrillation rows): the
   indication is the stay's disease protocol, else the patient's chronic
   condition (`anticoagulation_indication`,
   `anticoagulation_indications.yaml`, #4372); without one the rows without
   an indication apply.
2. **Nursing flowsheet observations** (`nursing.py` +
   `nursing_enricher.py`) — NEWS2 / GCS / Braden pressure-ulcer /
   Morse fall-risk score computation from vital + ADL data, plus
   the POST_RECORDS `enrich_nursing` enricher registered under
   `name="nursing"` in `simulator/enrichers.py`. (Distinct from the
   `nursing_assignment` enricher owned by
   [`clinosim.modules.nursing`](../nursing/README.md), which
   assigns `primary_nurse_id`.)
3. **Microbiology cultures + susceptibility** (`microbiology.py`) —
   deterministic culture organism sampling, S/I/R susceptibility
   generation from the antibiogram. (The `MicrobiologyResult.hai_event_id`
   backref for HAI-derived cultures is set by
   [`clinosim.modules.hai`](../hai/README.md), not here.)

Companion threshold files (`fluid_balance.py`, `oxygenation.py`,
`pre_analytical.py`, `vitals_thresholds.py`,
`_nursing_score_thresholds.py`, `_variability_defaults.py`) lift
every previously-inline scalar so a single edit propagates.

## Scope

- **In scope**: `canonical_lab_name` + `lab_panel_components`
  (single edit points for lab-alias resolution and panel expansion);
  `generate_lab_result` (noise + clamp + rounding, or categorical
  result for qualitative tests); `is_qualitative_test`;
  `apply_realistic_variability`,
  `clamp_to_physiologic_limits`, `round_to_precision`,
  `determine_flag`, `_generate_qualitative_result`,
  `_reference_ranges_by_sex`; `get_lab_unit`;
  `compute_news2` / `compute_gcs` / `compute_braden` /
  `compute_morse_fall_risk` (nursing scores);
  `enrich_nursing` POST_RECORDS enricher (fills GCS on each
  vital and NEWS2 on each complete vital set, generates daily Braden/Morse);
  `has_microbiology(disease_id)` + `culture_draws(...)` / `culture_results(...)` +
  `antibiotic_loinc_lookup()`; the threshold sub-modules with
  clinical citations.
- **Out of scope**: physiology state that drives lab values
  ([`physiology`](../physiology/README.md)); order placement
  ([`order`](../order/README.md)); vitals / imaging derivation
  (drivers in [`physiology`](../physiology/README.md) +
  `simulator/vitals_pipeline.py`); FHIR emission
  ([`output`](../output/README.md)); microbiology antibiotic
  regimen selection ([`antibiotic`](../antibiotic/README.md)).

## Public API

`__init__.py` is empty; consumers import from the submodules
directly:

```python
# Lab engine
from clinosim.modules.observation.engine import (
    canonical_lab_name,                  # (name) -> canonical str
    lab_panel_components,                # (name) -> list[str]
    get_lab_unit,                        # (lab_name) -> unit str
    reported_lab_value,                  # (lab_name, value, unit, country) -> (value, unit) in the country's reporting unit (Issue #3011)
    reported_lab_results,                # (lab_results, country) -> copies in the reporting unit (narrative context)
    clamp_to_physiologic_limits,         # (lab_name, value) -> float
    apply_realistic_variability,         # (lab_name, true_value, rng, *, serial=False) -> float; serial=True uses serial_biological_cv (inpatient draws, CRP only, #3870); log_scale_variation analytes (BNP) vary on the log scale (#5337)
    round_to_precision,                  # (lab_name, value) -> float
    format_lab_value,                    # (lab_name, value, unit="") -> text at the reported precision (Issue #3230)
    panic_side,                          # (lab_name, value) -> "low" | "high" | None (side of a panic result)
    is_qualitative_test,                 # (lab_name) -> bool
    generate_lab_result,                 # (lab_name, true_value, rng, *, serial=False) -> float | str
    determine_flag,                      # (lab_name, value, sex="F", *, country, medications=None, age=None, indication=None) -> "L" | "H" | "critical" | None
    therapeutic_range,                   # (lab_name, country, *, medications, age, indication=None) -> (low, high, text) | None
    medication_name,                     # (med) -> drug name of a home medication / order
    medications_in_effect,               # (home_medications, medication_orders=None, admission_date=None, current_day=None) -> list
    load_medication_effect_washout_days,      # () -> {drug_id: days a drug acts on lab values after its stop} (Issue #4178)
    load_medication_effect_onset_days,        # () -> {drug_id: days from a course start to the full effect on lab values} (Issue #4274)
    load_medication_effect_reversal_drugs,    # () -> {drug_id: drug ids whose order ends its effect from the next day} (Issue #4306)
    medication_effect_share,             # (drug_id, home_medications, medication_orders, admission_date, current_day) -> share 0.0-1.0 of the effect on the day (Issues #4178, #4274)
    medications_being_given,             # (in-effect list) -> its entries still being given (a drug in washout dropped); sets the therapeutic range (Issue #4280)
    load_anticoagulation_indications,         # () -> [{id, diseases, chronic_conditions}] in lookup order (Issue #4372)
    anticoagulation_indication,          # (diseases=(), chronic_conditions=()) -> indication id | None: the stay's protocol, else the chronic condition (Issue #4372)
    record_anticoagulation_indication,   # (record) -> the same from a CIF record: first ground-truth disease + patient's conditions (Issue #4372)
    anticoagulation_indications_of,      # (chronic_conditions) -> every indication the conditions have, for a FHIR reader without a stay protocol (`clinosim eval`, Issue #4768)
)

# The one lab-panel definition (lab_panels.yaml): location and schema
from clinosim.modules.observation.lab_panels import (
    lab_panels_yaml_path,                # () -> Path of lab_panels.yaml (order grouping and FHIR output read the same file)
    load_lab_panels,                     # () -> {panel: definition} (@lru_cache, validated; order.load_panel_definitions returns the same dict)
    LabPanels,                           # Pydantic model of the file (panel order, LOINC, English display, components)
    PANEL_PRIORITY_ORDER,                # the grouping priority of the panels
)

# Nursing flowsheet
from clinosim.modules.observation.nursing import (
    compute_news2,                       # (vs: dict) -> int
    news2_urgent_response_threshold,     # () -> int (RCP 2017 urgent-response aggregate)
    compute_gcs,                         # (consciousness_level, perfusion_status, rng) -> int
    compute_braden,                      # (adl, consciousness_level, volume_status, rng) -> dict
    compute_morse_fall_risk,             # (age, adl, consciousness_level, has_iv, rng, has_secondary_diagnosis=False,
                                         #  fell_recently=None, forgets_limitations=False) -> (score, risk_level, item_scores)
    morse_forgets_limitations_from,      # (chronic_conditions, complications) -> first date the mental-status item scores, or None (Issue #3307)
)
from clinosim.modules.observation.nursing_enricher import enrich_nursing

# Pediatric reference ranges
from clinosim.modules.observation.pediatric_ranges import (
    age_in_completed_months,             # (birth, when) -> int | None
    pediatric_vital_range,               # (vital, age_months) -> PediatricVitalRange | None
    pediatric_vital_max,                 # (vital, age_months) -> float | None
    carry_vital_centile,                 # (vital, value, from_months, to_months) -> float | None (same centile, Issue #2988)
    pediatric_lab_range,                 # (lab_name, age_years, sex) -> (low, high, unit, band) | None
    pediatric_lab_center,                # (lab_name, age_years, sex) -> float | None
)

# Clinical findings of a vital sign: one table of cut-offs (Issue #4502)
from clinosim.modules.observation.findings import (
    has_finding,                         # (name, value, *, age_months=None) -> bool: the reading is the named finding (fever, tachycardia, low_spo2, ...)
    finding_threshold,                   # (name, *, age_months=None) -> float: the cut-off for the age (a child's band edge where the finding has a child rule)
    exit_threshold,                      # (name) -> float: the adult value at which a course statement leaves the finding
    clinical_finding,                    # (name) -> ClinicalFinding (vital, side, threshold, inclusive, child_edge, exit_margin)
    child_low_bound,                     # (band, edge) -> float: the value below which a child's reading is low
)

# Microbiology
from clinosim.modules.observation.microbiology import (
    has_microbiology,                    # (disease_id) -> bool
    culture_draws,                       # (orders, encounter_id) -> list[(specimen, collected)]  (Issue #2640)
    culture_results,                     # (disease_id, draws, encounter_id, master_seed) -> list[MicrobiologyResult]
    antibiotic_loinc_lookup,             # () -> dict[antibiotic_key, LOINC code]
    specimen_transport_minutes,          # () -> int, collection -> laboratory receipt (Issue #3039)
)

# AVPU consciousness level (Issue #4003)
from clinosim.modules.observation.avpu import (
    avpu_from_state,                     # (state, disease_id, day, rng) -> "A" | "V" | "P" | "U"; the draws follow the order of the function
)

# Ventricular rate of an arrhythmia stay (Issue #3274)
from clinosim.modules.observation.ventricular_rate import (
    presenting_ventricular_rate,         # (spec, severity, encounter_id) -> float (beats/min), the rate before rate control
    first_rate_control_dose,             # (spec, mars) -> datetime | None, earliest given dose of a rate-control class
    VentricularRateCourse,               # build(spec, severity, archetype, encounter_id, first_dose); .at(when) -> beats/min
    ventricular_rate_course,             # (spec | None, severity, archetype, encounter_id, mars) -> VentricularRateCourse | None (Issue #4142)
    is_ventricular_rate_uncontrolled,       # (spec | None, course | None, end_of_day) -> bool, the rate at or above discharge_below_bpm
    ventricular_rate_blocks_release,     # (uncontrolled) -> bool — discharge criterion of clinical_course.discharge_criteria
    ventricular_rate_keeps_at_ceiling,   # (uncontrolled, los_ceiling, max_los) -> bool — kept up to max_los
)
# True lab values and the reported eGFR (Issue #4143; moved from simulator/lab_pipeline.py)
from clinosim.modules.observation.true_labs import (
    patient_true_labs,                   # (state, patient, at, flags, *, hour=None, sao2_pct=None) -> {lab: true value}; the one derivation every encounter kind uses, draws nothing
    relate_egfr_to_creatinine,           # (orders, patient, country) -> dropped results; each resulted eGFR becomes the equation on the nearest creatinine, an infant's eGFR order is cancelled
)
```

## Determinism

- Sub-seed offset `0x4E55` (`"NU"`) is registered in
  [`clinosim/seeding.py`](../../seeding.py) as
  `ENRICHER_SEED_OFFSETS["nursing"]` and shared between this
  module's `enrich_nursing` (POST_RECORDS order=20, registered as
  `name="nursing"`) and the primary-nurse enricher in
  [`clinosim.modules.nursing`](../nursing/README.md)
  (POST_ENCOUNTER order=94, registered as `name="nursing_assignment"`).
  `enrich_nursing` keys the sub-seed on `patient_id`, the
  primary-nurse enricher on `encounter_id`, so the shared offset
  does not conflict.
- Microbiology sampling uses an **encounter-scoped** sub-seed
  `derive_sub_seed(master_seed, ENRICHER_SEED_OFFSETS["microbiology"]
  (770_077), encounter_id:specimen:n)` per draw, so `culture_results` can be
  extended with new organisms without shifting unrelated patients'
  streams.
- Lab-result variability is drawn from the RNG the caller passes: the
  stay's stream in the lab pipeline, the visit's stream for an ED or
  outpatient visit.
- `true_labs.py` (`patient_true_labs`, `relate_egfr_to_creatinine`) draws no random number; its fired counters (`observation.true_labs.derived`, `observation.egfr.related`, `observation.egfr.cancelled`) are RNG-neutral.

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`, `set_attr_or_key`
  (nursing enricher), `normalize_probabilities` (microbiology).
- `clinosim.modules.observation.{fluid_balance,oxygenation,pre_analytical,vitals_thresholds,_nursing_score_thresholds,_variability_defaults}`
  — every clamp / noise / trigger threshold used by the three
  engines above (Issue #561 + #637 sweeps).
- `clinosim.modules.disease.protocol` — `RateBand`, `VentricularRateSpec`
  (`ventricular_rate.py`).
- `clinosim.codes.drugs` — `drug_classes`; `clinosim.determinism` —
  `sha_normal` (`ventricular_rate.py`).
- `clinosim.modules.physiology._vital_signs_thresholds` —
  `CONSCIOUSNESS_AVPU_*` (`avpu.py`; the `_<topic>_thresholds` modules are
  the allowed cross-package import of a private name).
- `clinosim.locale.loader` — `load_reference_ranges` for the
  sex-banded reference-range YAMLs (`reference_range_lab.yaml`).
- `clinosim.modules.clinical_course.complications` —
  `normalized_complications` (lazy import in `nursing.py`, the Morse
  forgets-limitations item).
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`.
- `clinosim.types` — `MicrobiologyResult`, `SusceptibilityResult`;
  `clinosim.types.encounter` — `NursingRiskAssessment`.
- `yaml`, `numpy`.
- `clinosim.modules.order` — `is_stop_marker`.
- `clinosim.modules.order` — also `medication_courses_in_time_order` and `stopped_drug` (`engine.py`, the stop of a drug in effect, Issue #4178); `clinosim.types.encounter` — `Order`, `OrderStatus`, `OrderType`.
- `clinosim.modules.physiology` — also `CONSCIOUSNESS_AVPU_NOISE_SD`, `CONSCIOUSNESS_AVPU_P_THRESHOLD`, `CONSCIOUSNESS_AVPU_U_THRESHOLD`, `CONSCIOUSNESS_AVPU_V_THRESHOLD`.
- `clinosim.modules.physiology` — also `derive_lab_values`, `hba1c_latent_at` (`engine.py`) and `estimated_gfr` (`egfr.py`), in `true_labs.py`; `clinosim.codes.valuesets` — `has_condition`; `clinosim.countries` — `country_code`; `clinosim.fired_counters` — `count`.
- `clinosim.modules.disease.traits` — `traits_of` (`avpu.py`, the `neurological_hypoperfusion` trait, Issue #4499).
- `clinosim.modules.physiology` — also `ldl_latent_at` (`engine.py`), in `true_labs.py`: the untreated LDL latent of the year (Issue #4550).
- `clinosim.modules.physiology` — also `chronic_bnp_level` (`chronic_bnp.py`), in `true_labs.py`: the stable BNP of a person with chronic heart failure (Issue #5327).

## Constants and configuration

- **Reference data** ([`reference_data/`](reference_data/)):
  - `lab_aliases.yaml` — canonical lab-name resolution
    (`canonical_lab_name`).
  - `order_routing.yaml` — protocol lab-list entries that are not one lab test (vital signs, history items, imaging studies, named groups), read by `order_routing.lab_order_targets` (Issue #2583)
  - `lab_panels.yaml` — panel → component-lab lists
    (`lab_panel_components`).
  - `microbiology.yaml` — culture organism catalog + susceptibility
    distributions + `antibiotic_loinc_lookup` source. Validated at
    load by the `MicrobiologyConfig` Pydantic model: antibiogram →
    `antibiotics` keys, disease organisms → `organisms` keys, culture
    specimens → `specimens` keys, and non-empty organism / specimen
    SNOMED and specimen / antibiotic LOINC strings, and 3-element
    [S, I, R] antibiogram triples with a positive sum.
  - `nursing_scores.yaml` — authoritative published-instrument
    bands for NEWS2, GCS, Braden, Morse (loaded by `_scores`,
    consumed by the `compute_*` functions). `morse.forgets_limitations`
    lists the conditions that score the Morse mental-status item in an
    alert patient: dementia at CDR 1-3 and in-hospital delirium from its
    onset (Issue #3307).
  - `lab_constants.yaml` — per-lab units / CVs / precision / limits /
    normals / panic values.
  - `clinical_findings.yaml` — the clinical findings of a vital sign (fever,
    unresolved fever, hypothermia, tachycardia, bradycardia, tachypnea,
    bradypnea, hypotension, low SpO2, SpO2 desaturation, hypoxemia, severe
    hypoxemia, notable pain): vital, side, adult threshold, inclusive flag,
    child rule and exit margin, read through `findings.py` and validated by
    `ClinicalFindings` (Issue #4502). The progress note, the nursing shift
    note, the ROS, the outpatient SOAP and the vitals generator name a finding
    instead of writing its number.
  - `pediatric_reference_ranges.yaml` — age-banded pediatric vital and
    lab ranges, read by `pediatric_ranges.py` (validated by
    `PediatricReferenceRanges`); `physiology` uses it to scale child labs,
    cap child vitals and carry a child's baseline heart / respiratory rate
    to the age at each measurement (Issue #2988).
  - `medication_effect_washout.yaml` — days a drug keeps acting on lab
    values after a stop marker ended its course (warfarin 5 days: the FDA
    label's "may persist for about 2 to 5 days"; source quoted in the file),
    validated by `MedicationEffectWashout` (Issue #4178).
  - `medication_effect_onset.yaml` — days from the start of a course to the
    drug's full effect on lab values, the rise linear from the order day
    (warfarin 4 days: the FDA label's "peak anticoagulant effect may be
    delayed 72 to 96 hours"; source quoted in the file), validated by
    `MedicationEffectOnset` (Issue #4274).
  - `medication_effect_reversal.yaml` — the drugs whose order in the stay
    ends another drug's effect on lab values from the day after the order
    day (warfarin: prothrombin complex concentrate or vitamin K; the KCENTRA
    and phytonadione labels quoted in the file), validated by
    `MedicationEffectReversal` (Issue #4306).
  - `anticoagulation_indications.yaml` — the indications a patient is
    anticoagulated for (atrial fibrillation, venous thromboembolism), each
    with the disease protocols whose stay names it and the ICD-10 categories
    of the chronic conditions that name it, in lookup order; chooses a
    `therapeutic_ranges` row that names an indication. Validated by
    `AnticoagulationIndications` (Issue #4372).
  - `lab_aliases.yaml`, `lab_constants.yaml` and `nursing_scores.yaml` are
    validated by the `LabAliases` / `LabConstants` / `NursingScores` models
    in `_reference_models.py`.
- **Threshold sub-modules**:
  - [`fluid_balance.py`](fluid_balance.py) (Issue #561) — daily
    intake / output balance thresholds: aggressive-IV / maintenance
    / restrictive regimen means + SDs, anuria floor for urine-output
    sampling.
  - [`fluid_balance_model.py`](fluid_balance_model.py) +
    `reference_data/fluid_balance.yaml` (Issue #3271) — physiological
    coupling of the daily intake / output record: fluid-restricted vs
    resuscitation IV regimens, urine output that follows intake, renal
    function, volume status, perfusion and a loop diuretic given that day
    (a failing kidney stays below the KDIGO 0.5 mL/kg/h oliguria
    criterion), the estimated insensible loss (about 800 mL/day for a
    70 kg adult) charted with "other" output, and the feedback of the net
    balance into `volume_status`. Parameters and their sources (or "modelling
    choice" where no source was read) are in the YAML.
  - [`iv_intake.py`](iv_intake.py) + `reference_data/iv_intake.yaml`
    (Issue #4888) — the IV intake of a hospital day derived from the day's
    charted IV administrations (`iv_intake_ml`: a continuous infusion is its
    rate times the time it ran, a dose that states a volume that volume, any
    other IV dose the bag or syringe it is given in), and
    `reconcile_iv_intake`, which sets each day's `intake_iv_ml` of the finished
    record to it (the net balance follows). The state-drawn value is only the
    value of a day with no IV dose.
  - [`oxygenation.py`](oxygenation.py) (Issue #561) — SpO₂ trigger
    thresholds for oxygen-therapy escalation
    (`SPO2_HYPOXEMIA_TRIGGER = 92 %`,
    `SPO2_SEVERE_HYPOXEMIA = 88 %`).
  - [`pre_analytical.py`](pre_analytical.py) (Issue #561) —
    specimen-rejection and K / LDH hemolysis rates, consumed
    by `simulator/lab_pipeline.py`.
  - [`hemolysis_redraw.py`](hemolysis_redraw.py) (Issue #3452) — the
    canonical hemolyzed-flag set (`HEMOLYZED_FLAGS`) and the repeat-draw
    rules (`reference_data/hemolysis_redraw.yaml`: redrawn analytes,
    `delay_minutes`, `max_redraws`). A hemolyzed potassium is never acted
    on; the daily loop orders a repeat draw and treatment follows it.
  - [`vitals_thresholds.py`](vitals_thresholds.py) (Issue #561) —
    febrile-recheck cadence (`HIGH_FEVER_RECHECK_C = 38.5`,
    `FEBRILE_RECHECK_PROBABILITY`, `FEBRILE_RECHECK_WINDOW_MINUTES`).
  - [`_nursing_score_thresholds.py`](_nursing_score_thresholds.py)
    — coefficients of the GCS and Braden formulas; score ranges and item
    cut-points are in `nursing_scores.yaml`.
  - [`_variability_defaults.py`](_variability_defaults.py) —
    fallback biological / analytical CVs (`DEFAULT_BIOLOGICAL_CV`,
    `DEFAULT_ANALYTICAL_CV`) for analytes without a per-lab CV, plus
    the categorical result distributions for qualitative tests.

## Directory contents

```
clinosim/modules/observation/
  __init__.py                        empty
  engine.py                          lab canonicalisation + result generation
  nursing.py                         NEWS2 / GCS / Braden / Morse compute_* functions
  nursing_enricher.py                POST_RECORDS enricher (enrich_nursing)
  microbiology.py                    culture + susceptibility + antibiogram
  order_routing.py                   what a protocol lab-list entry orders (Issue #2583)
  fluid_balance.py                   IV regimen + urine-output thresholds (Issue #561)
  fluid_balance_model.py             physiological coupling of the daily intake / output record (Issue #3271)
  iv_intake.py                       IV intake of a day from its charted IV administrations (Issue #4888)
  oxygenation.py                     SpO₂ escalation triggers (Issue #561)
  pre_analytical.py                  specimen-error rates (Issue #561)
  hemolysis_redraw.py                hemolyzed flags + repeat-draw rules (Issue #3452)
  vitals_thresholds.py               febrile-recheck thresholds (Issue #561)
  findings.py                        has_finding / finding_threshold / exit_threshold over clinical_findings.yaml (Issue #4502)
  _nursing_score_thresholds.py       GCS / Braden formula coefficients (Issue #637)
  _variability_defaults.py           default CVs + qualitative distributions (Issue #637)
  pediatric_ranges.py                pediatric vital / lab reference ranges by age band
  avpu.py                            avpu_from_state: AVPU consciousness level from the physiological state (Issue #4003)
  _loc_thresholds.py                 AVPU perfusion-band thresholds and probabilities (Issue #637)
  ventricular_rate.py                ventricular rate of an arrhythmia stay, e.g. AF with RVR falling with rate control (Issue #3274)
  true_labs.py                       patient_true_labs + relate_egfr_to_creatinine: true lab values and the reported eGFR (Issue #4143)
  _reference_models.py               Pydantic models for lab_aliases / lab_constants / nursing_scores
  reference_data/
    lab_aliases.yaml                 canonical lab-name aliases
    order_routing.yaml               lab-list entries routed to imaging / components / no order
    lab_constants.yaml               per-lab units / CVs / precision / limits / normals / panic (Issue #2302)
    lab_panels.yaml                  panel → components
    fluid_balance.yaml               parameters of fluid_balance_model.py (kidney / loop / intake / feedback)
    iv_intake.yaml                   volume of a charted IV dose without a stated volume, read by iv_intake.py (Issue #4888)
    hemolysis_redraw.yaml            hemolyzed flags, redrawn analytes and repeat-draw delay (hemolysis_redraw.py)
    medication_effect_washout.yaml   days a drug acts on lab values after its stop (Issue #4178)
    medication_effect_onset.yaml     days from a course start to the drug's full effect on lab values (Issue #4274)
    medication_effect_reversal.yaml  drugs whose order ends another drug's effect on lab values (Issue #4306)
    anticoagulation_indications.yaml indications that choose a therapeutic range row (Issue #4372)
    microbiology.yaml                organism + susceptibility catalog
    nursing_scores.yaml              NEWS2 / GCS / Braden / Morse bands
    pediatric_reference_ranges.yaml  age-banded pediatric vital + lab ranges
    clinical_findings.yaml           vital-sign findings: threshold, side, inclusive, child rule, exit margin (Issue #4502)
  SPEC.md                            extended design reference (not runtime)
```

The module has **no `audit.py`** — verification is load-time
(the `MicrobiologyConfig` model) plus the tests below.

## Enricher wiring

Registered in
[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py):

- **`nursing`** — `stage=POST_RECORDS`, `order=20`, always-on. Entry
  point: `clinosim.modules.observation.nursing_enricher.enrich_nursing`.
  Fills GCS on every vital record and NEWS2 on every complete vital set
  (all `news2.required_inputs` of `nursing_scores.yaml` recorded: not on
  temperature-only rechecks or HR/SpO2 monitor rows, Issue #3644); generates
  daily Braden + Morse risk assessments.

The `nursing_assignment` enricher registered by
[`clinosim.modules.nursing`](../nursing/README.md) (POST_ENCOUNTER
order=94) is a distinct enricher; both share the `0x4E55` sub-seed
offset but key it on different ids (`patient_id` vs `encounter_id`)
and run in different stages, so there is no conflict.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Enricher registry | [`clinosim/simulator/enrichers.py:228`](../../simulator/enrichers.py) | POST_RECORDS `nursing` registration. |
| Lab pipeline | [`clinosim/simulator/lab_pipeline.py`](../../simulator/lab_pipeline.py) | Calls `generate_lab_result` per placed lab order. |
| Vitals pipeline | [`clinosim/simulator/vitals_pipeline.py`](../../simulator/vitals_pipeline.py) | Consumes `fluid_balance.py` + `oxygenation.py` thresholds. |
| Inpatient / outpatient / emergency / daily_loop / unknown_condition | [`clinosim/simulator/*.py`](../../simulator/) | Consume lab canonicalisation / result generation; `inpatient.py` / `emergency.py` result each culture order with `culture_results`. |
| Order module | [`clinosim/modules/order/panel_grouping.py`](../order/panel_grouping.py) | Reads the same `lab_panels.yaml` for FHIR DiagnosticReport grouping (LOINC, display, minimum components; Issue #2332). |
| HAI lab lift | [`clinosim/modules/hai/lab_lift.py`](../hai/lab_lift.py) | Re-flags / re-rounds lifted WBC / CRP values via `determine_flag` + `round_to_precision`. |
| Monitoring enricher | [`clinosim/modules/monitoring/enricher.py`](../monitoring/enricher.py) | Uses `canonical_lab_name`, `generate_lab_result`, `get_lab_unit`, `determine_flag` for injected monitoring labs. |
| Antibiotic module | [`clinosim/modules/antibiotic/__init__.py`](../antibiotic/__init__.py) | Consumes `antibiotic_loinc_lookup` for regimen coding. |
| Discharge criteria | [`clinical_course/discharge_criteria.py`](../clinical_course/discharge_criteria.py) | The ventricular-rate entry of `DISCHARGE_CRITERIA` (`ventricular_rate_blocks_release`, `ventricular_rate_keeps_at_ceiling`); the day loop computes the flag with `is_ventricular_rate_uncontrolled` (Issue #4142). |

## Testing

```bash
pytest tests/unit -k "observation or nursing or microbiology" -q
```

Coverage cluster: multiple test files exercise the lab flag rules,
nursing scores, microbiology YAML validation, and pre-analytical
error rates — search `tests/unit -k` with any of the module names
above for the specific file.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
