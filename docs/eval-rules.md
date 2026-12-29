# Evaluation rules

This page catalogs every check `clinosim eval` runs, its severity, its
scoring formula, and (for the clinical-coherence checks) the literature
source for the expected band. See [Evaluation](eval.md) for the CLI
usage.

## Axis-level rollup

For every axis:

- **Score** = 100 × Σ(check pass-weight × check weight) / Σ(check weight)
- **Check weight** = severity: CRITICAL = 3, MAJOR = 2, MINOR = 1
- **Pass-weight** = PASS 1.0, WARN 0.5, FAIL 0.0, N/A 0.0

**Overall score** = arithmetic mean of the score of every applicable
axis result in the report (one per axis × country subdirectory). A
country-conditional axis that does not apply to the cohort's locale
returns no checks, reports status `N/A`, and is left out of the mean.
**Overall status** = worst of FAIL / WARN / PASS across axes.

---

## Structural axis (5 checks)

Reject cohorts that break FHIR R4 invariants regardless of content
quality.

| Name | Severity | Passes when |
|---|---|---|
| `resource_id_uniqueness` | CRITICAL | No duplicate `id` within one resourceType |
| `reference_integrity` | CRITICAL | Every internal `reference` (`Type/id`) resolves to an emitted resource |
| `required_fields_present` | MAJOR | Patient.identifier / Encounter.status / Condition.subject non-empty |
| `meta_profile_declared` | MAJOR (JP) | Every JP Core primary resourceType declares `meta.profile`; N/A for non-JP |
| `resource_type_consistency` | MINOR | Every NDJSON row's `resourceType` matches its filename |

---

## Clinical axis (7 checks)

**Plausibility** — 5 checks that guard schema-level physiological
plausibility:

| Name | Severity | Passes when |
|---|---|---|
| `lab_values_physiological_range` | MAJOR | LOINC-coded lab values fall inside gross physiological bounds (WBC 0–500, Hb 0–25, Cr 0–30, ...) |
| `age_condition_consistency` | MAJOR | No adult-only ICD codes (I10, I25, I48, I50, E11, N18, N40 and dementia, F03 in US output and F00 in JP output; list in `adult_only_codes` of `clinosim/locale/shared/chronic_onset_min_age.yaml`) on pediatric patients (< 12 y) |
| `medication_date_sanity` | MAJOR | MedicationRequest.authoredOn ≥ Patient.birthDate |
| `encounter_temporal_ordering` | MAJOR | Encounter.period.start ≤ .end |
| `condition_encounter_link` | MINOR | When Condition.encounter is set, it resolves to an emitted Encounter |

**Coherence** — 2 checks that flag data that is
schema-valid but **clinically implausible** — the "sepsis without
lactate lift" family.

### `condition_lab_coherence` (MAJOR)

For each Condition matching one of the pairings below, find the same
patient's related lab drawn within **±7 days** of the Condition
onset. If the lab value is outside the expected band, count as a
violation. Aggregate across all pairings:

- Violation rate ≤ **5%** → PASS
- 5% – 25% → WARN
- > 25% → FAIL

Rates below 5% reflect natural biological variability and small window
mismatches. Rates above 25% indicate the physiology model has decoupled
from the diagnosis label.

The pairing names its lab by LOINC, and the check finds that lab in a cohort by the coding the generator writes for it in the cohort's country (Issue #5080): the country's lab coding strategy gives the JLAC10 code (or the JP-CLINS local code of an analyte with no JLAC10 code) of each analyte, so a Japanese cohort, whose laboratory records carry no LOINC, is checked as before. The PT-INR of `medication_lab_coherence_warfarin` is found the same way. When no pair is eligible, the message states how many paired-analyte lab Observations were recognized.

| Pairing name | ICD prefix(es) | Lab (LOINC) | Expected band | Source |
|---|---|---|---|---|
| `sepsis_lactate` | A41.* | 2524-7 (venous lactate) | **≥ 2.0 mmol/L** | [Surviving Sepsis 2021](https://www.sccm.org/SurvivingSepsisCampaign/Guidelines/Adult-Patients) |
| `dka_hco3` | E10.10-11, E11.10-11 | 1963-8 (HCO₃) | **< 18 mEq/L** | [ADA DKA severity criteria](https://diabetesjournals.org/care/article/32/7/1335) |
| `acute_mi_troponin` | I21, I22 | 10839-9 (Troponin I) | **> 0.04 ng/mL** (99th %ile URL) | [Fourth Universal Definition of MI](https://www.jacc.org/doi/10.1016/j.jacc.2018.08.1038) |
| `ckd_stage_creatinine` | N18 with `Condition.stage` CKD G3a–G5 | 2160-0 (Cr), as eGFR by age and sex | **< 60 mL/min/1.73 m²** | [KDIGO 2012](https://kdigo.org/guidelines/ckd-evaluation-and-management/) |
| `t2dm_hba1c` | E11.9 (uncontrolled T2DM) | 4548-4 (HbA1c) | **≥ 6.5%** | [ADA diagnostic threshold](https://diabetesjournals.org/care/article/47/Supplement_1/S20/153954) |
| `bacterial_pneumonia_wbc` | J13, J14, J15 | 6690-2 (WBC) | **> 12.0 × 10⁹/L** | SIRS / infection response |
| `anemia_hgb` | D50–D53, D62–D64 | 718-7 (Hb) | **< 13.0 g/dL** (the higher, men's cutoff, because the check does not know the sex) | [WHO anemia cutoffs](https://www.who.int/publications/i/item/9789240088542) |
| `chf_bnp` | I50.* | 30934-4 (BNP) | **> 100 pg/mL** | Framingham / [ACC-AHA HF guidelines](https://www.acc.org/latest-in-cardiology/ten-points-to-remember/2022/04/06/12/57/2022-aha-acc-hfsa-guideline-for-the-management-of-hf) |

The pairings are loaded from
[`clinosim/eval/reference_data/condition-lab-pairings.yaml`](https://github.com/TomoOkuyama/clinosim/blob/master/clinosim/eval/reference_data/condition-lab-pairings.yaml)
The `lab_values_physiological_range` bounds of the units clinosim emits are the
generator's own `physiologic_limits`
(`clinosim/modules/observation/reference_data/lab_constants.yaml`), mapped to
LOINC through the US lab code mapping;
`clinosim/eval/reference_data/lab-plausibility-bounds.yaml` adds only the other
unit spellings, used to score third-party cohorts (see the
[lab orders and results spec](design-guides/lab-orders-and-results-spec.md)). To add a pairing,
add an entry under `pairings:` in that yaml and cite the source here.

### `medication_lab_coherence_warfarin` (MAJOR)

When a patient carries a MedicationRequest for warfarin (RxNorm
`11289` OR YJ code prefix `3332001`), each PT-INR observation
(LOINC `6301-6`) taken while a warfarin course runs must sit in the
therapeutic range of the patient's indication (Issue #4768). The range
is the generator's own, read through `therapeutic_range`: the country's
`therapeutic_ranges` row in `reference_range_lab.yaml` for the
indication (`anticoagulation_indications.yaml`, matched on the patient's
Condition codes; a patient with several indications passes in any of
their ranges) and the age on the reading date (US 2.0-3.0; JP VTE
1.5-2.5, 70 or older 1.6-2.6, otherwise 2.0-3.0). A country-less cohort
is judged by the US table.

Not judged: a reading before the course starts or after it ended
(`dispenseRequest.validityPeriod.end`; the INR falls over the washout
and the generator gives it the general reference range), a reading in
the onset ramp (`medication_effect_onset_days`, 4 days for warfarin:
`observation/reference_data/medication_effect_onset.yaml`, Issue #4274;
it replaced the fixed 5-day induction window of Issue #737), and a
reading whose own `referenceRange` carries no `therapeutic` range (the
generator judged it as not on warfarin). Courses that touch are one
treatment. Rates use the same 5% / 25% thresholds as the pairings above.

---

## Locale axis (5 checks)

Cohort-country is the country subdirectory name for the
`<root>/<country>/fhir_r4/` layout; for the flat `<root>/fhir_r4/`
layout it is auto-detected from the first Patient's
`address.country` or the presence of a JP Core `meta.profile`
(fallback: US). `--country` selects which country subdirectories are
scored; it does not override the detected locale.

### JP cohorts

| Name | Severity |
|---|---|
| `japanese_displays_on_condition` | MAJOR |
| `jlac10_or_loinc_on_lab` | MAJOR |
| `yj_code_on_medications` | MAJOR |
| `jp_core_profile_declared` | MAJOR |
| `jp_name_order` | MINOR |

### US cohorts

| Name | Severity |
|---|---|
| `ascii_only_displays` | MAJOR |
| `rxnorm_present_on_medications` | MAJOR |
| `loinc_present_on_lab_observations` | MAJOR |
| `no_japanese_leakage` | CRITICAL |
| `us_practitioner_name_order` | MINOR |

## JP-CLINS lab compliance axis (JP cohorts only)

Measures `JP_Observation_LabResult_eCS` compliance on lab
`Observation.code.coding`. Gate: strict 1.0 at 100 %-at-master
invariants (Open-slicing discriminator-system+display, so validator
pass counts alone are insufficient — see
`clinosim/eval/axes/jp_clins_lab_compliance.py`). All checks are MAJOR;
each returns N/A when the cohort has no lab Observations.

| Name | Passes when |
|---|---|
| `jp_clins_lab_cs_usage` | Every lab Observation carries a JP-CLINS-defined CodeSystem |
| `jp_clins_lab_fixed_display` | Every slice-typed coding carries the eCS fixed display |
| `jp_clins_lab_rule_satisfaction` | Every lab Observation carries `localLaboCode` + one typed coding |

## JP Core compliance axis (JP cohorts only)

Narrow-gate must-support element compliance on JP Core
Patient / Encounter / MedicationRequest. Threshold 1.0 at
invariants that already hold at 100 % on master. Kana-representation
(SYL) coverage expansion is tracked separately. The full HL7 FHIR
Validator run (`jp-validate.yml`) remains the authoritative
on-demand compliance surface. See
`clinosim/eval/axes/jp_core_compliance.py`. Checks (all MAJOR):
`jp_core_patient_profile_declared`, `jp_core_patient_identifier_present`,
`jp_core_patient_name_present`, `jp_core_patient_kanji_representation`,
`jp_core_encounter_class_present`, `jp_core_encounter_period_present`,
`jp_core_medicationrequest_medication_coding_present`.

## US Core compliance axis (US cohorts only)

Narrow-gate must-support element compliance on US Core
AllPatients / Encounter / Condition. Threshold 1.0 at 100 %-at-master
invariants (not race/ethnicity extension coverage, which is tracked
separately). The full validator run (`us-validate.yml`) is the
authoritative on-demand compliance surface. See
`clinosim/eval/axes/us_core_compliance.py`. Checks (all MAJOR):
`us_core_patient_identifier_present`, `us_core_patient_name_present`,
`us_core_patient_birthsex_extension_valid`,
`us_core_patient_race_extension_shape`,
`us_core_patient_ethnicity_extension_shape`,
`us_core_encounter_class_v3_actcode`, `us_core_condition_category_system`.

---

## Adding a rule

1. Open the relevant axis file under
   [`clinosim/eval/axes/`](https://github.com/TomoOkuyama/clinosim/tree/master/clinosim/eval/axes/).
2. Add a `_check_<name>(cohort, country) -> EvalCheck` helper. Return
   an `EvalCheck` with `Outcome.PASS` / `WARN` / `FAIL` / `NA` and a
   `Severity`.
3. Append it to the axis's `run()` return list.
4. Add a unit test in
   [`tests/unit/eval/test_eval_axes.py`](https://github.com/TomoOkuyama/clinosim/blob/master/tests/unit/eval/test_eval_axes.py)
   that crafts a minimal mini-cohort triggering the FAIL outcome.
5. If the check consumes new clinical thresholds, cite the source in
   this file.
6. Write the changelog entry in the PR body (`## Changelog`); `CHANGELOG.md` is compiled at release time.

Small, well-scoped additions review faster than a one-shot rewrite.
