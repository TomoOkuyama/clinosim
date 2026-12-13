# Validation and limitations

This page says what clinosim's output is calibrated to, what the shipped checks verify, and what nobody has verified. Read it before you put a number computed on clinosim data into a paper, a report or a product decision.

**The output is synthetic and is not for clinical use.** It must not inform any diagnostic, therapeutic or care decision. It is not an epidemiological dataset: a count, a rate or a correlation in it describes the generator, not a population.

## What the parameters come from

The simulator's parameters are YAML files, and each file records where its values come from (a `metadata` block or comments next to the value). The groups below are the ones that decide what the cohort looks like. The sources named are those written in the files; they are inputs that the parameters were set against, not a statement that the output matches the source.

| Parameter group | File | Sources named in the file |
|---|---|---|
| US age, sex, race, blood type, household size | `clinosim/locale/us/demographics.yaml` | US Census Bureau 2020, CDC NHANES, AHA statistics, American Red Cross (blood type) |
| JP age, sex, household size, blood type | `clinosim/locale/jp/demographics.yaml` | Statistics Bureau of Japan (2020 Census, population estimates), MHLW National Health and Nutrition Survey, Japanese Red Cross |
| Chronic-disease prevalence by age band (target marginal prevalence of the sampled population) | the `chronic_prevalence` block of the two demographics files | per code, for example NHANES 2017-18 for US hypertension; MHLW National Health and Nutrition Survey and published studies for JP |
| Acute-disease incidence | the `disease_incidence` block of the two demographics files | per disease, for example AHA Heart Disease and Stroke Statistics, CDC FluView, NHTSA (US); MHLW Patient Survey (JP) |
| Discharge to a facility | `clinosim/locale/<cc>/care_practice.yaml` | HCUP Statistical Brief #205 (US, 9.0 % of discharges); MHLW Patient Survey 2020 (JP, 4.9 %) |
| Pregnancy rate by maternal age, cesarean share | `clinosim/locale/shared/perinatal.yaml` | CDC NVSR fertility rates 2022 (US), MHLW 人口動態統計 2022 (JP); cesarean share US 32.1 % (CDC 2022), JP about 20 % (MHLW 2020) |
| Laboratory reference ranges, regimens, drug doses, thresholds | the module `reference_data/` and `locale/` YAML files | guidelines and labels named per file (for example KDIGO 2012, Surviving Sepsis Campaign 2021) |

Two properties of this calibration matter to a user:

- **The sampled population follows the census; the emitted cohort does not.** The age distribution is the input to the population sample. Only people who seek care get an encounter, so the emitted patients are older and sicker than the census, and the locale files say that this is intended and must not be re-weighted away. For JP the file gives 65 years and over as about 48-56 % of the emitted patients against 30 % of the input population, in line with the share of the MHLW Patient Survey 2020 that it cites.
- **Some targets are hospital-catchment targets, not general-population ones.** The verification script accepts a value that falls in either the general-population band or a hospital-cohort band for COPD, diabetes, dyslipidaemia, median age, outpatient share and (JP) pneumonia hospitalisations, because the YAML targets for these are Medicare-user or hospital-catchment prevalences.

## What the checks verify

### `clinosim eval`

[`clinosim eval`](../eval.md) scores a built cohort on the axes **structural** (FHIR integrity: unique ids, resolving references, required fields), **clinical** (coherence), **locale** (language and code systems) and, by country, **JP Core**, **JP-CLINS laboratory** or **US Core** compliance. [Evaluation rules](../eval-rules.md) lists every check with its severity and the source of each expected band. The clinical checks include:

- laboratory values inside physiological bounds;
- no adult-only conditions on children, no medication dated before birth, encounter start not after its end;
- condition-lab pairings: for example sepsis with lactate of at least 2.0 mmol/L (Surviving Sepsis 2021), chronic kidney disease stage G3a-G5 with creatinine above 1.3 mg/dL (KDIGO 2012), and six more pairings listed in the rules page;
- warfarin patients' INR in the therapeutic range of their indication.

What a good score means is limited. The score is the weighted share of checks that pass; a check that is not applicable scores 0 but keeps its weight (the `us-100` structural axis scores 81.8 because the JP-only `meta_profile_declared` is N/A), so read the check list before comparing scores across countries. The checks test invariants that the generator is built to satisfy, so a pass says the generator kept its own rules and the FHIR is well-formed. It does not say the data resembles real data. Example results on the presets of the current tree (commit `4e6bc1e3a`): `us-100` 91.6 (PASS), `us-1000` 93.5 (WARN), `jp-100` 96.9 (PASS) and `jp-1000` 100.0 (PASS). The `us-1000` WARN is one violated pair of one eligible `chf_bnp` pair: of the eight condition-lab pairings, four have no eligible pair in that build and the others have 7, 2, 1 and 1, so one record moves the overall rate by 9 points. The JP presets are built with the JP-CLINS packages, and the JP-CLINS laboratory axis passes for every laboratory Observation (425 of 425 in `jp-100`, 11,642 of 11,642 in `jp-1000`); the release fails if a JP preset does not pass it (see the [datasheet](datasheet.md#preprocessing-cleaning-and-labelling)).

### Epidemiology script

`scripts/verify_medical_stats.py` compares a built cohort with real-world bands: chronic prevalence (hypertension, diabetes, COPD, asthma, CKD, coronary disease, heart failure, dyslipidaemia, obesity, smoking, alcohol, depression, anxiety, cancer), incidence (myocardial infarction, stroke, pneumonia, sepsis, trauma), mortality, encounter mix and median age. The bands are written in the script with their sources, for example NHANES, NHIS 2022 and NSDUH for US, the MHLW 国民健康・栄養調査 (2019) and Osaki et al. (2016) for JP. It is a developer tool, not part of `clinosim eval`; it assumes a two-year window, and some bands (trauma incidence) are written there as sanity gates that catch a zero or an absurd value, not as benchmarks. The 100- and 1000-patient presets are too small and too short for most of these rates to be read from them.

Other checks that bear on data quality run in the project's tests: record invariants (`tests/invariants`: temporal order, references), the determinism check (`scripts/reproduce.sh`) and guard tests for the code tables. See [Testing](../development/testing.md).

## What is not validated

- **Not an epidemiological dataset.** The cohort is a care-seeking, hospital-catchment cohort of one simulated hospital. No preset was compared with a real hospital's records, and no real data was used to train or tune the generator beyond the published statistics above.
- **Small presets are noisy.** The 100-patient presets hold 47 to 58 patients and 2 inpatient stays in the current tree; the 1000-patient presets hold 593 to 680 patients, 28 to 38 inpatient stays and 4 to 5 deaths. The same preset has different counts in different releases (the `jp-100` of v0.7.5 has no inpatient stay). Do not estimate a rate from them; the sepsis benchmark on the `us-1000` build has 5 positive records.
- **Disease coverage is a list of protocols, not the long tail.** The generator has 36 inpatient disease protocols and 47 emergency and outpatient conditions. The 1000-patient presets reach 16 of the inpatient protocols each.
- **Clinical realism is checked by invariants and by named sources, not by a clinical review of every output.** The [clinician guide](../clinical/README.md) describes how clinicians review and correct the clinical content. A clinician who reads a record can find an implausible detail; such findings are tracked as issues (see below).
- **Diagnostic error is nearly absent**, so the data cannot teach a model to handle misdiagnosis (1 record of 4,787 in the two 1000-patient builds).
- **Free text is template text** in all presets: grammatical and consistent with the structured data, but narrower and more regular than real notes.
- **The terminologies are subsets.** The code tables hold the codes the generator uses (for example 621 ICD-10-CM entries in the code table), not the full code systems.
- **Identifiers and names** are generated; they follow plausible shapes but carry no real-world meaning.

## Known limitations

Known gaps are tracked as GitHub issues, labelled by severity (the scale is defined in [Issue severity](../development/issue-severity.md)) and by area. Follow the filters rather than a copy of the list, which goes stale:

- [Open issues with severity `low`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Alow) (22 open on 2026-12-13)
- [Open issues with severity `medium`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Amedium), [`high`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Ahigh) and [`critical`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aseverity%3Acritical) (none open on 2026-12-12)
- [Open `data-quality` issues](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Adata-quality), [`clinical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Aclinical-coherence) and [`statistical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aissue+is%3Aopen+label%3Astatistical-coherence)

The [changelog](../development/changelog.md) records what each release fixed.

## Related pages

- [Datasheet](datasheet.md), [Using the data](using-the-data.md)
- [Evaluation](../eval.md), [Evaluation rules](../eval-rules.md), [Prediction benchmarks](../benchmarks.md)
