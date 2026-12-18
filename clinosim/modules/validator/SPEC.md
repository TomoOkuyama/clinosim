# validator — Consistency Validation & Realism Benchmarking

> The implemented API, files and consumers are in [`README.md`](README.md);
> this page specifies the behaviour. What was designed and not built is listed
> under "Not implemented" at the end.

## Purpose
Two report-only validators run on a generated cohort (`CIFDataset`):
1. **Population-level realism benchmarks** (`benchmarks.run_benchmarks`): six cohort statistics compared with an expected value and range.
2. **Per-record consistency checks** (`consistency.run_consistency_checks`): nine rule-based invariants on the inpatient records.

Neither changes the data; they return a report that the caller prints (`clinosim validate`) or asserts on (the end-to-end test).

## Inputs
- `CIFDataset` (`clinosim/types/output.py`) and the country (`"US"` or `"JP"`)
- `reference_data/los_benchmarks.yaml` (length-of-stay benchmarks by country)

## Outputs
- `BenchmarkReport`: a list of `BenchmarkResult` (name, metric, generated value, expected value, expected range, status, deviation in percent) with pass, warn and fail counts and a pass rate
- `ConsistencyReport`: a list of `ConsistencyIssue` (patient id, severity `error` or `warning`, check name, message), the number of patients and checks run, and error and warning counts

## Dependencies
- `observation` (`PHYSIOLOGIC_LIMITS`, `canonical_lab_name`), `clinical_course` (`complication_names`), `clinosim.codes` (`has_drug`, `code_exists`, `is_icd10_shaped`, `SURGICAL_PROCEDURE`), `disease` and `encounter` (the declared ids), `pediatric` (the schedule labels)

## Specification

### Benchmarks
A row passes when the generated value lies in the expected range, warns when it lies in the range widened to `[0.5 x low, 1.5 x high]`, and fails otherwise; the deviation is `|generated - expected| / expected` in percent. The rows (expected value, range):
- `mean_age` (72, 60-82 years) and `male_ratio` (0.55, 0.40-0.70) over all records;
- `median_los` and `mean_los` over the inpatient encounters with a positive length of stay (calendar days between admission and discharge), from `los_benchmarks.yaml`: US median 4.5 (3-7) and mean 5.8 (3-8) days, Japan median 14 (10-20) and mean 15.7 (10-22) days; a country without an entry raises `KeyError`;
- `mean_labs_per_patient` (50, 20-100) and `mean_vitals_per_patient` (42, 15-80) per record.
The expected values and ranges other than the length of stay are constants in `benchmarks.py` without a cited source; the `mean_age` row is labelled "Mean age of admitted pneumonia patients" and is applied to the whole cohort. An empty cohort gives an empty report.

### Consistency checks
Run on every record whose first encounter is inpatient (`checks_run = patients_checked x 9`; `country` is accepted and not used):

| Check name | Severity | Rule |
|---|---|---|
| `discharge_hgb` | error | A patient discharged alive (not deceased, discharge recorded) has a final hemoglobin of at least 7.0 g/dL, where hemoglobin = max(3.0, base x (1 - 0.7 x final `anemia_level`)) with base 15 for men and 13 otherwise |
| `deceased_disposition`, `alive_but_expired` | error | A deceased record has disposition `exp`, and only a deceased record has it |
| `lab_range` | warning | Every numeric lab value lies inside the `PHYSIOLOGIC_LIMITS` of its canonical lab name (`observation/reference_data/lab_constants.yaml`) |
| `anticoag_in_ich`, `metformin_in_acute` | error | No anticoagulant order whose intent does not say HELD in a hemorrhagic stroke; no active metformin order (not cancelled or stopped, intent not a hold) when a ground-truth disease or a complication of the stay is diabetic ketoacidosis, sepsis, acute pancreatitis or acute kidney injury |
| `surgery_no_code`, `surgery_no_approach` | warning | A procedure of the surgical category has a procedure code and an approach |
| `los_mismatch` | warning | The calendar length of stay and the number of physiological states minus one differ by at most 1 day |
| `vital_range` | warning | Of the first five vital-sign sets, heart rate 20-250, systolic blood pressure 40-300, SpO2 50-100 |
| `bph_in_female` | error | No benign prostatic hyperplasia (N40) in a female patient |
| `ground_truth_namespace` | error | Every `ground_truth_diseases` value has a declared kind (`event_refs.event_ref_kind`: a disease id, an encounter condition id, an event label, a pediatric schedule label or `unknown_*`, or a registered ICD-10 / ICD-10-CM code) |

## Not implemented
The original design described more than the code does: validation of observation and physiology time series (`ObservationTimeline`, `PhysiologicalTimeSeries`); rate-of-change limits per hour (CRP, creatinine, temperature, hemoglobin); mutual-exclusion rules (WBC with CRP, pH with respiratory rate, shock with blood pressure); panic-value checks with a documented response; timestamp ordering, causal ordering (cultures before antibiotics) and staff plausibility checks; a `ValidationReport` with suggested corrections and auto-correction; an LLM clinical review pass (`CONSISTENCY_REVIEW`); Tier 2 clinical-pattern validation and a Tier 3 expert blind test; benchmarks for disease-specific rates (mortality, ICU transfer, readmission, complication rates) and a JSON benchmark report. Cohort scoring on structural, clinical and locale axes is `clinosim eval`, and the module audits are `clinosim audit` (see the validator README).
