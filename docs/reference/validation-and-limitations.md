# Validation and limitations

This page says what clinosim's output is calibrated to, what the shipped checks verify, and what nobody has verified. Read it before you put a number computed on clinosim data into a paper, a report or a product decision.

**The output is synthetic and is not for clinical use.** It must not inform any diagnostic, therapeutic or care decision. It is not an epidemiological dataset: a count, a rate or a correlation in it describes the generator, not a population.

## What the parameters come from

The simulator's parameters are YAML files, and each file records where its values come from (a `metadata` block or comments next to the value). The groups below are the ones that decide what the cohort looks like. The sources named are those written in the files; they are inputs that the parameters were set against, not a statement that the output matches the source.

| Parameter group | File | Sources named in the file |
|---|---|---|
| US age, sex, race, blood type, household size | `clinosim/locale/us/demographics.yaml` | US Census Bureau 2020, CDC NHANES, AHA statistics, American Red Cross (blood type) |
| JP age, sex, household size, blood type | `clinosim/locale/jp/demographics.yaml` | Statistics Bureau of Japan (2020 Census, population estimates), MHLW National Health and Nutrition Survey, Japanese Red Cross |
| Chronic-disease prevalence by age band (target marginal prevalence of the sampled population; the value is the DIAGNOSED prevalence, because a record carries only a diagnosis the patient was given) | the `chronic_prevalence` block of the two demographics files | per code. US: NCHS Data Brief 511 (hypertension), NCHS Data Brief 516 (type 2 diabetes), the CDC kidney disease page and NCHS FastStats "Kidney Disease" (chronic kidney disease), BRFSS (dyslipidaemia, COPD). JP: MHLW Patient Survey 2023, national table 159, the total number of patients under continuing care (hypertension, diabetes, dyslipidaemia, COPD, chronic kidney disease, depression). Codes not named here give their source in the file |
| Interval between routine visits of a stable chronic patient | `clinosim/locale/shared/chronic_followup.yaml` and the `chronic_followup_interval.yaml` of each country | JP: about monthly for hypertension, diabetes, dyslipidaemia and COPD, from the ratio of outpatients on the survey day to patients under continuing care (MHLW Patient Survey 2023, tables 5 and 159), up to 12 visits a year; US: 6 months for type 2 diabetes (ADA Standards of Care in Diabetes 2025, section 6), the shared interval for the other conditions (hypertension 4 months) |
| Acute-disease incidence | the `disease_incidence` block of the two demographics files | per disease, for example AHA Heart Disease and Stroke Statistics, CDC FluView, NHTSA (US); MHLW Patient Survey (JP) |
| Share of discharges to a facility | `clinosim/locale/<cc>/care_practice.yaml` | HCUP Statistical Brief #205 (US, 9.0 % of discharges go to a skilled nursing facility); MHLW Patient Survey, September 2020 (JP, 4.9 % to a medical or social-welfare facility) |
| Pregnancy rate by maternal age, cesarean share | `clinosim/locale/shared/perinatal.yaml` | CDC NVSR fertility rates 2022 (US), MHLW 人口動態統計 2022 (JP); cesarean share US 32.1 % (CDC NVSS 2022), JP 20.4 % (MHLW 医療施設調査 2020) |
| Laboratory reference ranges, regimens, drug doses, thresholds | the module `reference_data/` and `locale/` YAML files | guidelines and labels named per file (for example KDIGO 2012, Surviving Sepsis Campaign 2021) |

Calibration residuals that remain after the diagnosed-prevalence pass (the US outpatient visit rate against NAMCS, and the JP stroke incidence and all-cause mortality against their bands) are collected in [#5076](https://github.com/TomoOkuyama/clinosim/issues/5076). Two properties of this calibration matter to a user:

- **The sampled population follows the census; the emitted cohort does not.** The age distribution is the input to the population sample. Only people who seek care get an encounter, so the emitted patients are older and sicker than the census, and the locale files say that this is intended and must not be re-weighted away. For JP the file gives 65 years and over as about 48-56 % of the emitted patients against 30 % of the input population, in line with the share of the MHLW Patient Survey 2020 that it cites.
- **Some targets are hospital-catchment targets, not general-population ones.** The verification script accepts a value that falls in either the general-population band or a hospital-cohort band for US COPD and dyslipidaemia, median age, outpatient share and (JP) pneumonia hospitalisations, because the YAML targets for these are Medicare-user or hospital-catchment values. US diabetes and the JP chronic conditions (diabetes, dyslipidaemia, COPD) are judged on the general band only, since their YAML values are diagnosed prevalence.

## What the checks verify

### `clinosim eval`

[`clinosim eval`](../eval.md) scores a built cohort on the axes **structural** (FHIR integrity: unique ids, resolving references, required fields), **clinical** (coherence), **locale** (language and code systems) and, by country, **JP Core**, **JP-CLINS laboratory** or **US Core** compliance. [Evaluation rules](../eval-rules.md) lists every check with its severity and the source of each expected band. The clinical checks include:

- laboratory values inside physiological bounds;
- no adult-only conditions on children, no medication dated before birth, encounter start not after its end;
- condition-lab pairings: for example sepsis with lactate of at least 2.0 mmol/L (Surviving Sepsis 2021), chronic kidney disease stage G3a-G5 with creatinine above 1.3 mg/dL (KDIGO 2012), and six more pairings listed in the rules page;
- warfarin patients' INR in the therapeutic range of their indication.

What a good score means is limited. A check weighs 3 (critical), 2 (major) or 1 (minor); an axis scores the weighted share of its checks (PASS counts 1, WARN 0.5, FAIL and N/A 0), and the overall score is the mean of the axes that apply. A check with nothing to test is N/A, scores 0 and keeps its weight: the structural axis of both US builds scores 81.8 because the JP-only `meta_profile_declared` is N/A, and the clinical axis of both JP builds and of `us-100` scores 69.2 because no condition-lab pair and no warfarin INR reading was eligible. Read the check list before comparing scores across countries or presets. The checks test invariants that the generator is built to satisfy, so a pass says the generator kept its own rules and the FHIR is well-formed. It does not say the data resembles real data. Example overall results on the four presets (commit `8bd762ed9`): `us-100` 87.8 (PASS), `us-1000` 95.5 (PASS), `jp-100` 93.8 (PASS) and `jp-1000` 93.8 (PASS). The condition-lab check of `us-1000` finds 0 violated pairs of 8 eligible `sepsis_lactate` pairs (the other seven condition-lab pairings have no eligible pair in that build), so one violated record would move that rate by 12.5 points and turn the check to a WARN. The JP presets are built with the JP-CLINS packages, and the JP-CLINS laboratory axis passes for every laboratory Observation (356 of 356 in `jp-100`, 6,999 of 6,999 in `jp-1000`). That gate (`clinosim eval --strict --only-axes jp_clins_lab_compliance`) runs in CI on a 300-person JP cohort (`.github/workflows/jp-clins-lab-compliance-gate.yml`), and `scripts/dataset_figures.py` runs it on each JP preset (exit status 0 in this count); see the [datasheet](datasheet.md#preprocessing-cleaning-and-labelling). The figures are re-counted at the release commit.

### Epidemiology script

`scripts/verify_medical_stats.py` compares a built cohort with real-world bands: chronic prevalence (hypertension, diabetes, COPD, asthma, CKD, coronary disease, heart failure, dyslipidaemia, obesity, smoking, alcohol, depression, anxiety, cancer), incidence (myocardial infarction, stroke, pneumonia, sepsis, trauma), mortality, encounter mix and median age. The bands are written in the script with their sources, for example NHANES, NHIS 2022 and NSDUH for US, the MHLW 国民健康・栄養調査 (2019 for body mass index, 2024 for smoking) and Osaki et al., Alcohol Alcohol 2016;51:465-73 for JP. It is a developer tool, not part of `clinosim eval`. It divides per-year rates by a fixed two-year window, so on a cohort of another length every per-year rate it prints is off by the ratio of the lengths ([#4767](https://github.com/TomoOkuyama/clinosim/issues/4767)); its contraindicated-pair count pairs every medication request of a patient regardless of time ([#4709](https://github.com/TomoOkuyama/clinosim/issues/4709)); and some bands (trauma incidence) are written there as sanity gates that catch a zero or an absurd value, not as benchmarks. The 100- and 1000-patient presets are too small and too short for most of these rates to be read from them.

Other checks that bear on data quality run in the project's tests: record invariants (`tests/invariants`: temporal order, references), the determinism check (`scripts/reproduce.sh`) and guard tests for the code tables. See [Testing](../development/testing.md).

## What is not validated

- **Not an epidemiological dataset.** The cohort is a care-seeking, hospital-catchment cohort of one simulated hospital. No preset was compared with a real hospital's records, and no real data was used to train or tune the generator beyond the published statistics above.
- **Small presets are noisy.** The 100-patient presets hold 38 and 50 patients and 0 (`us-100`) or 2 (`jp-100`) inpatient stays; the 1000-patient presets hold 521 and 671 patients, 23 and 26 inpatient stays and 5 and 3 deaths (commit `8bd762ed9`). The same preset has different counts in different versions. Do not estimate a rate from them; the sepsis benchmark has 5 positive records on the `us-1000` build and 1 on the `jp-1000` build.
- **Disease coverage is a list of protocols, not the long tail.** The generator has 36 inpatient disease protocols and 47 emergency and outpatient conditions. The 1000-patient presets reach 12 of the inpatient protocols each.
- **Clinical realism is checked by invariants and by named sources, not by a clinical review of every output.** The [clinician guide](../clinical/README.md) describes how clinicians review and correct the clinical content. A clinician who reads a record can find an implausible detail; such findings are tracked as issues (see below).
- **Diagnostic error is nearly absent**, so the data cannot teach a model to handle misdiagnosis (none of the 3,747 records of the two 1000-patient builds).
- **Free text is template text** in all presets: grammatical and consistent with the structured data, but narrower and more regular than real notes.
- **The terminologies are subsets.** A build emits only the codes that the generator's disease, order and visit definitions use, which is a small part of each code system; `catalog/codes-used.ndjson` in a build lists the codes that build used.
- **Identifiers and names** are generated; they follow plausible shapes but carry no real-world meaning.

## Known limitations

Known gaps are tracked as GitHub issues, labelled by severity (the scale is defined in [Issue severity](../development/issue-severity.md)) and by area. Follow the filters rather than a copy of the list, which goes stale:

- [Open `data-quality` issues](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Adata-quality), [open `bug` issues](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Abug), [`clinical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aclinical-coherence) and [`statistical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Astatistical-coherence)
- Open issues by severity: [`low`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Alow) (25 open on 2026-12-21), [`medium`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Amedium), [`high`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Ahigh) and [`critical`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Acritical) (none open on 2026-12-21)

The open `data-quality`, `bug` and calibration issues on 2026-12-21 (all of severity `low`, except the META issue #4977, which carries none), grouped by what a data user would notice:

- Output content: [#4764](https://github.com/TomoOkuyama/clinosim/issues/4764) and [#4765](https://github.com/TomoOkuyama/clinosim/issues/4765) collect completeness and presentation gaps of the US and JP output; [#4977](https://github.com/TomoOkuyama/clinosim/issues/4977) tracks JP output elements whose code systems Japanese EHRs do not record; [#4693](https://github.com/TomoOkuyama/clinosim/issues/4693) codes the knee injection visit with `Z51.89` instead of `M17`; [#4701](https://github.com/TomoOkuyama/clinosim/issues/4701) repeats the pre-operative visit's tests at an elective admission.
- Calibration: [#5076](https://github.com/TomoOkuyama/clinosim/issues/5076) collects the residuals left after the US and JP chronic prevalence was moved to diagnosed figures (the US outpatient visit rate above the NAMCS-based expectation, the JP stroke incidence and all-cause mortality against their bands); [#4710](https://github.com/TomoOkuyama/clinosim/issues/4710) asks the medical-statistics script to judge its bands over several seeds.
- Antibiotic courses: [#4716](https://github.com/TomoOkuyama/clinosim/issues/4716) (the intravenous ceftriaxone of a COPD exacerbation is not stepped down to an oral drug), [#4717](https://github.com/TomoOkuyama/clinosim/issues/4717) (a course escalation placed hours after the oral step-down contradicts it) and [#4721](https://github.com/TomoOkuyama/clinosim/issues/4721) (an antibiotic started by a deterioration archetype runs to discharge).
- Chemotherapy: [#4704](https://github.com/TomoOkuyama/clinosim/issues/4704) (the cycle counts are keyed by cycle only, not by disease or year).
- Command line and tools: [#4726](https://github.com/TomoOkuyama/clinosim/issues/4726) (the `--seed` range is not validated, so derived random streams can repeat), [#4767](https://github.com/TomoOkuyama/clinosim/issues/4767) and [#4709](https://github.com/TomoOkuyama/clinosim/issues/4709) (see the epidemiology script above).

The [changelog](../development/changelog.md) records what each release fixed.

## Related pages

- [Datasheet](datasheet.md), [Using the data](using-the-data.md)
- [Evaluation](../eval.md), [Evaluation rules](../eval-rules.md), [Prediction benchmarks](../benchmarks.md)
