# observation — Lab Values, Flags and Observation-Layer Records

## Purpose
Turn the hidden physiological state into the observed values of a record. The observation module owns the last layer between physiology and the output: the noise a real measurement adds, rounding, units, reference-range flags, and the observation-style records built beside labs (nursing scores, microbiology cultures, daily intake and output).

This page describes what the code does. The public API and the file list are in [`README.md`](README.md); every per-analyte constant is in `reference_data/lab_constants.yaml`.

## Inputs
- A "true" lab value per canonical analyte, derived by the physiology engine (`physiology.engine.derive_lab_values`, reached through `observation.true_labs.patient_true_labs`); for an analyte the physiology does not model, the normal value of `lab_constants.yaml` `baseline_normals`.
- A random generator (the caller's stream).
- The patient (sex, age, medications) and the country, for flags.

## Outputs
- Observed lab values (a rounded number, or a categorical string for a qualitative test) and their flags (`L`, `H`, `critical`, or `H*` for a hemolyzed specimen).
- Nursing flowsheet scores (`nursing.py`, `nursing_enricher.py`), microbiology cultures and susceptibilities (`microbiology.py`) and the daily intake / output means (`fluid_balance_model.py`).

## Dependencies
- `physiology` (true values), `order` (order and medication-course types), `locale` (reference ranges per country), `codes` (drug catalog for therapeutic ranges).

---

## Three layers

1. **Physiological state** (physiology module): hidden variables, never emitted.
2. **State to true value** (physiology module): `derive_lab_values` and `derive_vital_signs` turn the state into true values. This layer includes the time effects below.
3. **True value to observed value** (this module): noise, clamping, rounding, flag.

### Time effects in layer 2 (physiology, listed because they shape observed values)

- **Lag.** A CRP result reads the physiological state `CRP_STATE_LAG_HOURS` = 24 h before the draw (`physiology.engine.lab_state_lag`); every other analyte reads the state at its draw time. No other lagged analyte exists.
- **WBC** carries a diurnal cosine of amplitude `WBC_CIRCADIAN_AMPLITUDE` = 0.10 (nadir 04:00, peak 16:00) at the draw hour (`hour`, default 6 when the caller gives none).
- **Body temperature** carries a diurnal term of `TEMPERATURE_CIRCADIAN_SCALE` = 0.3 degC plus the inflammation lift.
- **Glucose** gets a post-meal lift in the hours 9-10 (+25 mg/dL), 13-14 (+20) and 19-20 (+20); outside these hours there is no post-meal lift.

No other circadian, fasting or seasonal effect is modelled (see "Not implemented").

### Layer 3: observation noise (`engine.py`)

`generate_lab_result(lab_name, true_value, rng, *, serial=False)`:

- a qualitative test (`Urinalysis`, `Urine_culture`, `Rapid_Strep`, `Tetanus_status`, `Urine_drug_screen`) returns a categorical string from the fixed distributions of `_variability_defaults.py` (for example `Rapid_Strep` 85 % `Negative` / 15 % `Positive`);
- a numeric test with a true value of 0 or less returns 0; otherwise `apply_realistic_variability` adds two independent Gaussian terms, `Normal(0, true * CVi)` (biological, day-to-day) and `Normal(0, true * CVa)` (analytical, instrument), clamps the sum to the analyte's physiologic limits (`clamp_to_physiologic_limits`, `lab_constants.yaml` `physiologic_limits`; negative values never occur), and `round_to_precision` rounds to the analyte's number of decimals (`precision`, default 1);
- `CVi` is `biological_cv` of the analyte, `CVa` is `analytical_cv`; an analyte without an entry uses 0.05 (`DEFAULT_BIOLOGICAL_CV`) and 0.03 (`DEFAULT_ANALYTICAL_CV`). With `serial=True` (repeated draws of one inpatient stay) an analyte with a `serial_biological_cv` uses it instead; today only CRP has one (0.11, against 0.423 for unselected subjects), because the course of a stay already comes from the physiological state. Both normal draws are taken either way, so the random stream does not depend on `serial`.
- An analyte named in `log_scale_variation` (today BNP) turns the same two draws into one factor on the log scale: with `CV = sqrt(CVi² + CVa²)`, `s = sqrt(ln(1 + CV²))` and `z = (bio_noise + analytical_noise) / (true × CV)`, `observed = true × exp(s × z − s² / 2)`. The result keeps the mean `true` and the spread `CV` and is never below zero; as plain noise the BNP variation of 0.40 gave results of 0.0 pg/mL (Issue #5337).

Examples of the coefficients (fractions; values from the YAML):

| Analyte | CVi | CVa |
|---|---|---|
| Na | 0.006 | 0.008 |
| K | 0.046 | 0.015 |
| Creatinine | 0.056 | 0.030 |
| WBC | 0.110 | 0.025 |
| ALT | 0.195 | 0.050 |
| CRP | 0.423 (0.11 serial) | 0.050 |
| Lactate | 0.278 | 0.040 |

CVi values follow the Ricos et al. / EFLM within-subject biological variation data; where an entry is a modelling choice the YAML says so beside it. The effect of the CVi on a high-variation analyte such as CRP is deliberate: single values of such an analyte scatter widely and a trend, not one value, carries the information.

### Flags (`determine_flag`)

A numeric result is compared with the reference range of the country (`locale/<cc>/reference_range_lab.yaml`, by sex; the same file the FHIR reference range is built from). Replacements for the range, in order of application:

1. a child is judged against the age-banded interval of `pediatric_reference_ranges.yaml` (`pediatric_lab_range`);
2. a patient taking a drug listed under `therapeutic_ranges` in the locale file (INR on warfarin) is judged against that range (`therapeutic_range`); the drug is in effect from its onset to the end of its washout, with a linear onset and fade (`medication_effect_onset.yaml`, `medication_effect_washout.yaml`), and a range row may name the indication the patient is anticoagulated for.

Then `critical` is returned when the value is below the low or at or above the high panic threshold of `lab_constants.yaml` `panic_thresholds` (K 2.5 / 6.5 mmol/L, Hb 7.0 g/dL low only, glucose 40 / 500 mg/dL, Na 120 / 160 mmol/L, pH 7.1 / 7.6); otherwise `L` below the range, `H` above it, else no flag. A qualitative result has no flag.

### Pre-analytical errors (inpatient lab pipeline)

In `simulator/lab_pipeline.py` (inpatient stays; the constants are in `pre_analytical.py`):

- a specimen is rejected with probability `SPECIMEN_REJECTION_RATE` = 0.02 (the order becomes `CANCELLED`); a panel is one specimen, so one draw cancels all its components;
- a K or LDH result (`HEMOLYSIS_PRONE_LABS`) is hemolyzed with probability `HEMOLYSIS_RATE` = 0.03: the true value is multiplied by a uniform factor in `HEMOLYSIS_LIFT_RANGE` = 1.2-1.8, clamped to the physiologic limits, and flagged `H*` (no further noise is added);
- a hemolyzed K is repeated: the daily loop places a stat order 30 minutes after the result (`reference_data/hemolysis_redraw.yaml`: `labs`, `delay_minutes`, `max_redraws` = 3, order id `ORD-<encounter>-REDRAW-<n>`) and repeats again while the repeat is hemolyzed or rejected.

Emergency, outpatient and unknown-condition visits apply the variability and rounding of `generate_lab_result` but not specimen rejection or hemolysis.

### Result timing

A result's timestamp comes from `order.engine.calculate_result_time_from_state`, which uses the hospital state and the hospital-operations configuration. The value reflects the physiological state at the draw, not the report time.

### eGFR

`relate_egfr_to_creatinine` reports each resulted eGFR as the country's equation on the creatinine measured with it (nearest in time); a patient younger than every equation covers has the eGFR order cancelled.

### Lab names and panels

`canonical_lab_name` resolves a protocol's lab name to the canonical analyte (`lab_aliases.yaml`); `lab_panel_components` expands a panel (`lab_panels.yaml`, the one panel definition shared with the FHIR grouping).

---

## Daily intake and output

The daily record is coupled to the physiology (`fluid_balance_model.py`, parameters in `reference_data/fluid_balance.yaml`; the draws stay in `simulator/vitals_pipeline.py::_generate_daily_io`). The IV, oral and urine draws keep their order and count; the means follow the clinical situation. Fluid-restricted patients (the listed restricted diseases, or, unless volume-depleted, volume status at or above 0.15, cardiac function below 0.5 or renal function below 0.3) get carrier-volume IV (100 mL) and a capped oral intake (1000 mL); the resuscitation diseases keep the acute-phase volumes; others get a lower acute-phase IV (800 mL). Urine follows the intake not lost otherwise (insensible loss of 800 mL/day at 70 kg, charted as "other" output) up to the kidney's capacity, scaled by volume status and perfusion; a failing kidney stays below half of the KDIGO oliguria ceiling of 0.5 mL/kg/h; a loop diuretic given that day drives a responding patient towards a net balance of -1000 mL. The day's net balance shifts `volume_status` by 1 per 10 000 mL (at the reference weight).

## Other records of the module

- **Nursing scores**: NEWS2, GCS, Braden and Morse from vital and activity data, thresholds in `reference_data/nursing_scores.yaml` and `_nursing_score_thresholds.py`.
- **Microbiology**: culture organism and susceptibility sampling from `reference_data/microbiology.yaml`, seeded per encounter.
- **Findings and pediatric ranges**: one table of vital-sign cut-offs (`clinical_findings.yaml`) and the age-banded pediatric vital and lab ranges.
- **Imaging results** are owned by [`clinosim.modules.imaging`](../imaging/README.md), not by this module.

## Not implemented

The earlier design of this page described features that the code does not have. They are listed so that nobody looks for them:

- Result-level missingness: no night-time, patient-refusal or difficult-draw omission of a lab (a requested analyte is resulted, or the specimen is rejected at 2 %), and no culture sensitivity loss after an antibiotic.
- A pre-analytical model of tourniquet time, posture or processing delay, IV-line contamination, post-prandial draw effects beyond the glucose lift above, and biotin interference.
- Circadian variation of cortisol, TSH, iron and testosterone; fasting-dependent triglycerides; seasonal variation (vitamin D, haemoglobin, blood pressure, IgE).
- Lagged state for analytes other than CRP (the WBC, ESR, procalcitonin and albumin delays of the earlier cascade sketch).
- A random outlier rate of 2 % beyond the hemolysis path.
- `LabResult`, `VitalSigns`, `ImagingResult` and `ObservationTimeline` output types, and `check_anomaly_pattern`, `should_be_missing`, `apply_pre_analytical_effects` and `apply_measurement_noise` as functions.
- Reference-change-value (RCV) checks of generated series; the data show scatter by construction, not by an RCV rule.
