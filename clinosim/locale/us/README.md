# `clinosim/locale/us/` — US-locale data files

Country-specific data for the US cohort. Read by the per-file loaders
re-exported from `clinosim.locale.loader` (implemented under
`clinosim/locale/loaders/`) when `config.country == "US"`.

## Scope

- US-specific demographic distributions, admission mix, chronic
  prevalence tables, and clinical-code mappings.
- Any field whose canonical reference differs between the US and
  JP cohorts (prevalence rates, test-code catalogs, department /
  specialty rollups).

## Shared vs locale-specific

Data that is the same across countries lives under
`clinosim/locale/shared/`; this directory holds **only the US-
specific files**. There is no generic shared/country merge: each
loader function reads a fixed path, either
`shared/<file>.yaml` or `<country>/<file>.yaml` (resolved by
`clinosim.locale._io._country_dir`).

## Intentional US-vs-JP asymmetry

Six files exist under `clinosim/locale/jp/` but have no US
sibling by design:

| JP file | Reason the US sibling is absent |
|---|---|
| `care_level_rates.yaml` | Japanese Long-Term Care Insurance (介護保険) specifies five explicit care levels (要支援 1-2 + 要介護 1-5) with national incidence rates. The US Medicare / Medicaid LTC pathway is not level-coded in the same way, so there is no equivalent national rate table to port. |
| `code_mapping_microbiology.yaml` + `code_mapping_microbiology_susceptibility.yaml` | JLAC10 / JSLM pins the Japanese microbiology code mapping. The US cohort reuses the shared LOINC lookups in `clinosim/codes/data/loinc.yaml` directly — no US-specific mapping needed. |
| `external_organizations.yaml` | JP MedicationRequest / Encounter resources often reference external pharmacy / referral practice names explicitly. US cohort encounters do not currently emit this directly. |
| `patient_instructions_ja.yaml` | Japanese `MedicationRequest.dosageInstruction.patientInstruction` phrase templates, read directly by the JA FHIR emitter (`clinosim/modules/output/fhir_r4/lib/dosage.py`). |
| `practitioner_qualifications.yaml` | Japanese 医籍登録番号 / 専門医制度 is a national qualification registry with specific values. The US cohort's practitioner profile does not currently require a parallel structure. |

These absences are intentional — a new US contributor adding
one of these concepts should treat the JP file as a reference
only, not as a mandatory US mirror. If the US cohort grows to
need the concept (e.g. US LTC levels, US-specific microbiology
code system), add the US file explicitly rather than
copy-pasting the JP structure.

In the other direction, two files exist here with no JP sibling:

| US file | Reason the JP sibling is absent |
|---|---|
| `code_mapping_drug.yaml` | JP drug codes are not a locale mapping: they are the YJ products of the drug-identity catalog `clinosim/codes/data/drugs.yaml`, picked by route through `clinosim.codes.drugs.jp_drug_code` (Issue #2347). `load_code_mapping("drug", "US")` unions this file with the catalog. |
| `ckd_under60_prevalence.yaml` | US CKD (N18) prevalence bands below age 60 (USRDS / NHANES), read by `load_ckd_under60_prevalence` for the RNG-neutral under-60 CKD assignment in `clinosim/modules/population/`. The loader returns an empty band list for a country without the file, so the JP cohort gets no under-60 CKD top-up. |
| `maintenance_dialysis_share.yaml` | Share of CKD stage G5 patients on maintenance dialysis (USRDS 2018 ADR dialysis prevalence over dialysis plus NHANES G5), read by `load_maintenance_dialysis_share` for the per-person dialysis marker (`modules/patient/dialysis_marker.py`, Issue #4644). |
| `sogi_demographics.yaml` | Shares behind the US Core patient demographic elements: gender identity, sexual orientation, interpreter needed and home language, email, middle name, tribal affiliation (Gallup 2024, Census ACS 2024, Census 2020 DHC-A; Issue #4829). Read by `load_us_core_demographics` for `fhir_r4/demographics/us_core_demographics.py`; JP output has no such elements. |

## Adding a new file

Files are not auto-discovered: a new `*.yaml` here is only
read once a loader function in `clinosim/locale/loaders/`
(re-exported from `clinosim.locale.loader`) reads it. Mirror the
shared / jp sibling if one exists, or add a leading docstring
block in the yaml header explaining the US-specific origin of
the data.

If the data is identical between US and JP, add it to
`clinosim/locale/shared/` instead so both locales pick it up
automatically.

## How to read these files

Every YAML here starts with a plain-language header (what it is, what it affects, who reads it, how to edit it, units, source, terms). Structures that repeat across files:

- Code-mapping files (`code_mapping_*.yaml`): a `metadata:` block (`kind: country-mapping`) and then `<internal name or code>: "<US code>"` lines. A name that is not listed is written out unchanged. A target code must also exist in the matching `clinosim/codes/data/` file so that it has a display name.
- Age-band tables (`code_status_rates.yaml`, `family_history_prevalence.yaml`, `ckd_under60_prevalence.yaml`): keys such as `"50-69"` are age ranges in years (both ends included); rows of weights are relative and only their ratios matter, rows of probabilities are between 0.0 and 1.0.
- Visit-length tables (`ambulatory_visit_length.yaml`): `min`, `mode`, `max` are minutes of a triangular distribution (values near `mode` are drawn most often).
- Population tables (`demographics.yaml`, `names.yaml`, `addresses.yaml`): a larger weight means a more common value; weights are normalised at load.

Edit as text only (loading and re-dumping YAML loses the comments). The `jp/` directory uses the same file names and structures; see its files for the Japanese values.
