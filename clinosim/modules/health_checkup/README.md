# `clinosim.modules.health_checkup` — JP employer-provided health checkup (opt-in)

## Purpose

Opt-in POST_RECORDS enricher that adds Japanese employer-provided
annual health-checkup encounters (**事業者健診**, mandated by the
Industrial Safety and Health Act 労働安全衛生法) to a JP cohort.
A patient aged 40 or over on the checkup date attends with probability 30 % each fiscal year; each attended year gives one `CHECKUP` encounter, five statutory
measurements
(BMI, systolic BP, diastolic BP, HbA1c, LDL cholesterol), and a
`HEALTH_CHECKUP_REPORT` `ClinicalDocument` stub whose narrative
[`document.narrative`](../document/narrative/README.md) fills in
during Stage 2 (AD-65 two-pass CIF). A patient who is not
alive and present on the checkup date gets no checkup (Issue #2940). The checkup BMI
is computed from the height and weight charted on the checkup encounter
(`encounter_anthropometrics`, Issue #3167).

Default OFF — the module only fires when
`SimulatorConfig.modules["health_checkup"] == True` and the country profile's `health_checkup` feature is on (JP only; `features:` in `clinosim/locale/<country>/country.yaml`).
Off keeps the simulator's default acute-hospital shape unchanged.

## Scope

- **In scope**: the yearly attendance draw (one generator per patient and fiscal year;
  age and alive gates on the checkup date), a checkup date that belongs to the person and
  the year ("Checkup dates" below), age-tier checkup-type dispatch
  (40-64 → 事業者健診, 65-74 → 特定健診, 75+ → 広域連合健診 —
  single-tier dispatch by age, not by insurance type), CHECKUP encounter build (`CHK-{patient_id}-{fiscal year}`,
  09:00-11:00 the same day, department `health_checkup`), five LAB
  `Order`s sharing `panel_key="Checkup"` (→ 1 ServiceRequest + 1
  DiagnosticReport + 5 Observations), all appended as a new
  standalone `CIFPatientRecord` per patient (so the narrative pass
  sees the CHECKUP encounter as `encounters[0]`), five statutory measurements with per-analyte
  measurement noise, per-analyte interpretation (normal / high) with
  reference-range strings, `HEALTH_CHECKUP_REPORT`
  `ClinicalDocument` stub with `narrative=None` for Stage 2 fill.
- **Out of scope**: narrative content — populated by
  [`clinosim.modules.document.narrative`](../document/narrative/README.md)
  post-simulation (AD-65 Stage 2); FHIR Composition + section text
  emission ([`clinosim.modules.output.fhir_r4.documents`](../output/fhir_r4/documents/README.md));
  insurance-based checkup-type refinement;
  non-JP cohorts.

## Checkup dates (Issue #5171)

A checkup date belongs to the person and the fiscal year (from 1 April), not to the run's end date: extending a run only adds checkups after the earlier end date.

- The generator of the (patient, fiscal year) picks one clinic day (`locale.clinic_calendar`) of the season in `reference_data/checkup_schedule.yaml` (1 May to 31 December, a convention of this simulator).
- A day before the start of the run gives no checkup; a day after the end date is not written.
- A checkup is a visit of a patient of the hospital: when the drawn day is not after the first visit, the same draw picks among the season's clinic days after it.
- A patient admitted on that day attends on the first clinic day of the season after the discharge.
- Age (eligibility and checkup type), medications, alive-and-present, and the yearly HbA1c and LDL values are all read on the checkup date. The checkup record's profile is that of the latest visit by that date.

## Public API

```python
from clinosim.modules.health_checkup import (
    enrich_health_checkup,          # POST_RECORDS enricher entry
    HEALTH_CHECKUP_SUBSET_RATE,     # 0.30 (tunable subset fraction)
)
```

Internal helpers (in `engine.py`) — not part of the public surface
but useful for tests: `_sample_checkup_attendance(rng)`,
`_select_checkup_type(age)`, `_checkup_date(draw, fiscal_year, country, *, window_start, first_visit, stays)`,
`_derive_checkup_values(patient, rng, *, charted_bmi, when)`, `_interp_for(lab_name, value)`, `checkup_lab_names()`,
`_build_checkup_encounter`, `_build_checkup_lab_results`,
`_build_checkup_document_stub`, `_is_alive_on_checkup_date` (skips a
patient who died before the checkup date — read from
`PersonRecord.is_in_population_at` when the population registry is
present, else from the profile's `date_of_death`).
The minimum age is `min_age_years` of `reference_data/checkup_schedule.yaml`; the age-tier
thresholds (`CHECKUP_TYPE_SPECIFIC_AGE_MIN = 65`,
`CHECKUP_TYPE_REGIONAL_UNION_AGE_MIN = 75`) live in
[`_checkup_thresholds.py`](_checkup_thresholds.py).

## Determinism

- **One generator per patient and fiscal year**, `derive_sub_seed(master_seed,
  ENRICHER_SEED_OFFSETS["health_checkup"], f"{patient_id}|{fiscal_year}")`. It
  draws, in order, the attendance (below `HEALTH_CHECKUP_SUBSET_RATE`), the
  date, the measurements and the attending physician (`checkup_attending`). The
  same options give the same result. A test that needs a patient selected sets
  the rate to 1.0.
- Sub-seed offset `0x4843` (`"HC"`) is registered in
  [`clinosim/seeding.py`](../../seeding.py) via
  `ENRICHER_SEED_OFFSETS["health_checkup"]` and is used for
  per-patient measurement noise on the five checkup labs; the main
  population RNG stream is not consumed (AD-16).
- The checkup date follows from one uniform of the patient's and year's generator.

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`.
- `clinosim.modules.immunization.visits` — `VAX_ENCOUNTER_PREFIX` (the record of a
  synthesised vaccination visit is told apart by it).
- `clinosim.modules.health_checkup._checkup_thresholds` — every
  physiologic bound, measurement-noise SD, interpretation cutoff,
  reference range, and age tier used by the value-derivation
  pipeline (Issue #637 sweep — every scalar in `engine.py` is
  lifted here).
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`.
- `clinosim.types.clinical` — `ClinicalDocument`.
- `clinosim.types.encounter` — `Encounter`, `EncounterStatus`,
  `EncounterType`, `Order`, `OrderResult`, `OrderStatus`, `OrderType`.
- `clinosim.types.output` — `CIFPatientRecord` (the new checkup
  record).
- `clinosim.modules.document.narrative.registry` — `document_loinc`
  (LOINC of the checkup-report document stub).
- `clinosim.modules.observation.engine` — `get_lab_unit`.
- `clinosim.modules.order.panel_grouping` — `load_panel_definitions`
  (lazy import; checkup lab panel).
- `clinosim.modules.physiology.engine` — `HBA1C_NONDM_BASE`,
  `hba1c_from_glycemic_control`, `hba1c_latent_at` (lazy imports;
  HbA1c derivation).
- `clinosim.determinism` — RNG construction for the measurement-noise
  sub-RNG.
- `clinosim.modules.physiology.engine` — `patient_lipid_panel` (the true
  LDL from the patient's lipid state — sex, diabetes, dyslipidemia, statin
  reduction — shared with encounter lab derivation, Issues #2928, #2941),
  read with the home medications in effect on the checkup date
  (`modules.patient.medication_timeline.medications_on`, Issue #3199): a
  drug started after the checkup is not yet taken. The checkup record's
  patient carries that medication list, so the report's questionnaire
  answers it too;
  `clinosim.codes.valuesets` — `concept_group`.
- `clinosim.locale` — `i18n.t`, `loader.load_reference_ranges`.
- `numpy` — `np.random.Generator` for measurement noise.
- `clinosim.modules.patient` — `medications_on` (lazy, in-function import).
- `clinosim.modules.population` — `encounter_anthropometrics` (lazy, in-function import).

## Constants and configuration

- [`reference_data/checkup_schedule.yaml`](reference_data/checkup_schedule.yaml)
  (with the fiscal year, season and visit times; Issue #5194):
  - `participation_rate` (0.30, `HEALTH_CHECKUP_SUBSET_RATE`) — deterministic subset
    fraction. It is a calibration constant; the subset is not narrowed to
    patients with `employment_status` = employed.
  - `min_age_years` (40, `HEALTH_CHECKUP_MIN_AGE`) — minimum age for eligibility.
- Age-tier dispatch (`_select_checkup_type`):
  - Ages 40-64 → `"occupational"` (事業者健診, 労安衛法定).
  - Ages 65-74 → `"specific"` (特定健診, 40-74 保険 base).
  - Ages 75+ → `"regional_union"` (広域連合健診, 後期高齢者医療).
- Threshold table: [`_checkup_thresholds.py`](_checkup_thresholds.py)
  — per-analyte physiologic min / max, measurement-noise SDs,
  reference-range strings, high-threshold cutoffs, DM- vs non-DM
  HbA1c branches (the true LDL comes from `physiology/engine.py::patient_lipid_panel`, the same as encounter labs), plus the two age-tier thresholds above.
- Chief-complaint text per checkup type
  (`health_checkup.<type>` in `locale/shared/narrative_phrases.yaml`): `occupational → "事業者健診"`,
  `specific → "特定健診"`, `regional_union → "広域連合健診"`.
- Attending physician (Issue #3153): the checkup encounter's
  `attending_physician_id` and the report's author are a physician of the
  first department in `reference_data/checkup_staffing.yaml`
  `attending_departments` (internal medicine, then primary care) that has
  any, picked stably by the encounter id (`checkup_attending`, no RNG). The
  `health_checkup` department itself is in the hospital config with no
  physicians of its own (`departments_without_physicians`).

## Directory contents

```
clinosim/modules/health_checkup/
  __init__.py                     re-exports enrich_health_checkup + HEALTH_CHECKUP_SUBSET_RATE
  engine.py                       enricher + patient selection + value derivation + record builders
  _checkup_thresholds.py          named threshold constants (Issue #637)
  reference_data/
    checkup_schedule.yaml         participation rate, minimum age, fiscal year, season and visit times
    checkup_staffing.yaml         departments whose physicians perform checkups (Issue #3153)
```

The module has **no `audit.py`, no `enricher.py`** — the enricher entry
point is `enrich_health_checkup` in `engine.py`.

## Enricher wiring

Registered in
[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py)
under `register_builtin_enrichers`:

- `name="health_checkup"`, `stage=POST_RECORDS`, `order=70`.
- `enabled=_health_checkup_enabled` — requires the country profile's
  `health_checkup` feature (`country_profile(config.country).has_feature("health_checkup")`)
  AND `config.is_module_enabled("health_checkup")`. `None`-safe (mirrors the `care_level`
  pattern) so registry-helper tests with `ctx.config=None` still pass.
- Runs after the other content-adding POST_RECORDS enrichers (nursing 20 /
  immunization 30 / family_history 40 / code_status 50 /
  care_level 60 / medication_monitoring 65), so the CHECKUP encounter cannot shift the RNG
  stream those earlier enrichers depend on.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) `register_builtin_enrichers` | POST_RECORDS order=70 registration. |
| FHIR Composition builder | [`clinosim/modules/output/fhir_r4/documents/jp_clins/echeckup_general.py`](../output/fhir_r4/documents/jp_clins/echeckup_general.py) (via `documents/composition.py`) | Emits the populated `HEALTH_CHECKUP_REPORT` as a JP-eCheckup General `Composition`. |
| FHIR DocumentReference builder | [`clinosim/modules/output/fhir_r4/documents/document_reference_checkup.py`](../output/fhir_r4/documents/document_reference_checkup.py) | Emits a companion `DocumentReference` (`drf-<document_id>`) that references the Composition; skipped while `narrative` is `None`. |
| Narrative Stage 2 | [`clinosim/modules/document/narrative/`](../document/narrative/README.md) (`registry.py`, `template_generator.py`) | Fills the stub's `narrative.sections` with the per-value interpretation + Q4-summary text. |

## Testing

```bash
pytest tests/unit -k "health_checkup or checkup" -q
```

Individual files:

- [`tests/unit/modules/health_checkup/test_health_checkup_enricher.py`](../../../tests/unit/modules/health_checkup/test_health_checkup_enricher.py)
  — enricher gating (opt-in, JP-only, age ≥ 40), subset selection
  determinism, five-measurement emission.
- [`tests/unit/modules/health_checkup/test_checkup_dates_5171.py`](../../../tests/unit/modules/health_checkup/test_checkup_dates_5171.py)
  — checkup dates: independent of the end date, one per fiscal year, spread over clinic days, first visit, admission, age and death.
- [`tests/unit/modules/health_checkup/test_health_checkup_personalization.py`](../../../tests/unit/modules/health_checkup/test_health_checkup_personalization.py)
  — per-patient value derivation (DM/non-DM branching, dyslipidemia
  lift, statin reduction).
- [`tests/unit/modules/health_checkup/test_checkup_ldl_lipid_state_2941.py`](../../../tests/unit/modules/health_checkup/test_checkup_ldl_lipid_state_2941.py)
  — the checkup LDL equals the encounter LDL of the same lipid state.
- [`tests/unit/modules/document/test_checkup_renderer_personalization.py`](../../../tests/unit/modules/document/test_checkup_renderer_personalization.py)
  — narrative-side rendering integration point.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
