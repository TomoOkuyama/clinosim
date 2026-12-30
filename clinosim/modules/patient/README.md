# `clinosim.modules.patient` — Layer-1 person → Layer-2 patient activation

## Purpose

Promotes a Layer-1 `PersonRecord` (from
[`clinosim.modules.population`](../population/README.md)) into a
Layer-2 `PatientProfile` — attaches physiological reserves (renal /
hepatic / cardiac / immune / drug-metabolism), baseline vitals
(HR / SBP / DBP / RR / SpO₂ / temperature) with age + sex scaling,
chronic-condition activation with per-condition stage sampling
(`"CKD G3a"`, `"NYHA III"`, `"GOLD 2"`, …) and severity scoring
that the physiology engine reads, home-medication assembly by
disease profile, insurance selection, and locale-ordered display
names (family-first for JP) plus a sampled emergency contact (drawn once
per person from a person-scoped stream and kept on the `PersonRecord`, so
every record of the person names the same contact) and a marital status
(drawn once per person from the census table in
`locale/<cc>/marital_status.yaml` and kept on the `PersonRecord`; the
contact relationship is drawn conditional on it, so a never-married,
divorced or widowed person names no spouse). The contact keeps its sex,
a specific v3-RoleCode (FTH/MTH, BRO/SIS, SON/DAU, HUSB/WIFE, from the
relationship slug and the sex) and the family/given name parts (Issue
#3599); the sex is the one the already-drawn given name was chosen for, so
no draw is added. An adult's named contact has a phone of their own: a mobile drawn from the country's pattern with a stream seeded by the person id and birth date (`seeding.emergency_contact_phone_seed`, Issue #3695), never the patient's own number; a minor's parent contact has its own mobile too, from the separate stream `seeding.guardian_contact_phone_seed` (Issue #3832; a child born in the simulation keeps its mother's number). A minor (below the table's `adult_min_age`) names a parent as the contact (`emergency_contact.minor_relationships`, drawn once from its own person-scoped stream `guardian_contact_seed` and kept on the person's `guardian_contact_*` fields; a child born in the simulation keeps its mother), and its `employment_status` is empty below 6 years and `student` from 6 to 17 (`employment_status.minor` of `demographics.yaml`; adults are `employed`, `retired` from 65) (Issue #3658). The
simulator activates each person once per `(person_id, as_of_year)`
cache key — the returned profile is what every downstream encounter
simulator consumes.

## Scope

- **Prenatal supplements** (the Z34 entry of `chronic_medications.yaml`) are derived as home medications only while a pregnancy is open or within `lifecycle.prenatal_supplement_postpartum_days` of `perinatal.yaml` after it ended (calendar-year granularity); outside that window they are also dropped from a carried medication list.
- **In scope**: `activate_patient(person, rng, demo, as_of_year=None)` orchestrator,
  height + weight (with age-based shrinkage past 60),
  `PatientPhysiologicalProfile` fields (immune / metabolism / renal /
  cardiac / hepatic reserves with `AGE_PENALTY_*` scaling; the renal
  reserve of a person with a staged chronic kidney disease is then set
  from the stage by `longitudinal.ckd_stage_reserve`, Issue #5347),
  age-and-sex scaled baseline vitals (all four BP / HR / RR / SpO₂
  / temperature), delirium-risk beta parameters (with elderly +
  dementia premium), chronic-condition activation with `_generate_stage`
  weighted stage sampling and `STAGE_SEVERITY` score lookup
  (Issue #637 refactor), home-medication derivation from the
  disease profile, insurance sampling per country / age, display-name
  ordering + emergency-contact name sampling. Also a deterministic
  `create_test_patient()` fixture in `test_patient.py`.
- **Out of scope**: patient *generation* (belongs to
  [`clinosim.modules.population`](../population/README.md)); disease
  protocol definitions
  ([`clinosim.modules.disease`](../disease/README.md)); physiology
  state advance ([`clinosim.modules.physiology`](../physiology/README.md));
  encounter simulation ([`clinosim.simulator`](../../simulator/));
  chronic-medication catalogue
  ([`clinosim.locale`](../../locale/) `chronic_medications.yaml`).

## Public API

`__init__.py` is empty; consumers import the entry points directly:

```python
from clinosim.modules.patient.activator import activate_patient
# (person: PersonRecord, rng: np.random.Generator, demo: dict,
#  as_of_year: int | None = None) -> PatientProfile

from clinosim.modules.patient.test_patient import create_test_patient
# () -> PatientProfile  (deterministic 72-year-old JP female with HT + T2DM)

from clinosim.modules.patient.medication_timeline import (
    medications_at_encounter, medications_of_record, medications_on, note_encounter_medications,
    with_medications,
)
# note_encounter_medications(record) -> None  (forward loop: the medications the record's
#   patient takes from the end of its last encounter on, on the shared visit ledger)
# medications_on(patient, when: datetime) -> list[HomeMedication]  (those in effect at
#   `when`; the first profile's starting list before the first encounter; the current
#   list when nothing was noted) — Issue #3199, no random draws
# medications_at_encounter(patient, start: datetime) -> list[HomeMedication]  (the list an
#   ED / outpatient visit records as its home_medications_at_admission: the live list,
#   or medications_on(start) when an already-simulated stay ends after `start`) — Issue #3262
# medications_of_record(record) -> list[HomeMedication]  (the list the record's encounter
#   began with: its home_medications_at_admission, else medications_on(first encounter start);
#   the CIF writer writes it as the record's patient.current_medications) — Issue #4577
# with_medications(patient, medications) -> patient  (the same object when `medications` is
#   its current list, else a copy taking them; the patient is not changed) — Issue #4577
```

The stage / severity tables in `_severity_activation.py` are imported
into `activator.py`'s namespace (no `__all__`), so callers that need
them can import from either module:

```python
from clinosim.modules.patient.activator import (
    STAGE_SEVERITY,           # {condition_code: {stage_text: severity_score in [0.0, 1.0]}}
    # …stage-weight tuples per chronic-condition ICD…
)
```

The stroke-sequela stage tables other packages need (`I69_3_STAGES`, `I69_3_STAGE_WEIGHTS`, `I69_1_STAGE_WEIGHTS`) are public names of `clinosim.modules.patient.stroke_sequela_stages` (Issue #4129); `_severity_activation` stays private. The home-medication sampler `activator.derive_home_medications` is public too (the longitudinal engine calls it).

## Determinism

- **No sub-seed offset in `ENRICHER_SEED_OFFSETS`**. This module is
  invoked on demand by the simulator with an explicit `rng`
  argument, so per-patient determinism is the caller's contract.
  `simulator/_setup.py::_activate_cached_person` caches profiles
  keyed by `(person_id, as_of_year)` and activates on a miss with
  `derive_phase_rng(master_seed, PHASE_INPATIENT_SIM,
  "activate|<person_id>")`, so activation is exactly-once per key and
  independent of encounter order.
- A re-activation of a person reads what the person already holds (stage from the longitudinal history, race, ethnicity, emergency contact, marital status) and draws nothing for it (the exception is hypertension, whose stage draw is always taken and discarded when the history states it, Issue #4764); the baseline vitals come from the person's own stream (`baseline_vitals_seed`) with no discarded draw beside them.
- Chronic-condition stage sampling uses `rng.choice(p=…)` with weight
  vectors validated to sum to 1.0 at import (see
  `_severity_activation.py`); swapping the previously-inline literals
  for the named tuples is byte-diff clean.
- Home-medication attachment (`derive_home_medications`) does not
  draw from the caller's `rng`: it uses a per-patient sub-RNG seeded
  by `seeding.chronic_medication_seed(patient_id)` (and
  `chemotherapy_regimen_seed(patient_id, code)` for chemo regimens),
  so it is deterministic given (patient, conditions, country, age).
- Its drug-safety gate keeps the kept side of a pair rule (`keeps`)
  whichever drug was derived first (Issue #4258): an anticoagulant
  derived after an NSAID takes the NSAID off the list
  (`drug_safety.drugs_yielding_to`). The decision is made after the
  ICD block's draws, which do not read the list: no draw is added or
  removed.
- **Chronic-continuation carryforward (v0.5.x fix)**: home-medication
  items sourced from a disease-YAML `continue_at_discharge` block
  (lifelong secondary-prevention drugs: anticoagulant, statin,
  antihypertensive, antiplatelet) survive across encounters. The
  fix lives in
  [`clinosim/simulator/discharge_rx.py`](../../simulator/discharge_rx.py)
  (`_append_item(chronic_continuation=True)` defaults to 28 days) and
  [`clinosim/simulator/helpers.py`](../../simulator/helpers.py)
  (`_deactivate_to_layer1` acute filter now guards `0 < d <= 14`
  so `duration_days=0` — the disease-YAML "long-term / unspecified"
  marker used by `atrial_fibrillation_rvr.yaml` etc. — falls through
  as chronic). Regression tests:
  `test_continue_at_discharge_items_default_to_28_day_chronic_duration`,
  `test_duration_days_zero_is_chronic_and_carries_forward`,
  `test_duration_days_seven_is_acute_and_dropped`,
  `test_anticoag_from_admission1_carries_forward_to_admission2_home_meds`.
- **Newborn Patient generation**: when a delivery fires, a paired
  newborn `PatientProfile` is built by
  [`clinosim/simulator/perinatal.py`](../../simulator/perinatal.py)
  (`_build_newborn_patient`), not by `activate_patient`: the next free
  `POP-NNNNNN` id of the population, the mother in `mother_patient_id`
  (Issue #4764; a record built without a population holding the mother
  gets `<mother_id>-BABY`),
  household and family name inherited from the mother, sex sampled via
  a per-mother sub-RNG, `birthDate` = the delivery date, neonatal
  baseline vitals from `perinatal.yaml`. The delivery returns two
  `CIFPatientRecord`s (mother + newborn) linked via `Encounter.partOf`
  on the newborn side. The newborn is then registered into the
  population via `population/newborn.py::register_newborn` and is
  enrolled (`enrollment_start`) from the day after birth-stay discharge,
  after which later encounters activate it through the normal cache. See
  [`docs/reference/oncology-obstetric-service-lines.md`](../../../docs/reference/oncology-obstetric-service-lines.md).

## Dependencies

- `clinosim.modules._shared` — `is_jp`, `normalize_probabilities`,
  `countries.lang_for`.
- `clinosim.modules.patient._patient_activator_thresholds` — 478 LOC
  of named baseline / reserve / delirium / chronic-condition
  thresholds (Issue #637 sweep).
- `clinosim.modules.patient._severity_activation` — per-condition
  stage weight vectors + `STAGE_SEVERITY` score table.
- `clinosim.modules.longitudinal.engine` — `state_at` (lazy import;
  diabetes `HbA1c x.x%` stage text and engine-owned chronic stages
  are read from `person.longitudinal_history`).
- `clinosim.modules.population.engine` — `PersonRecord` and
  `sample_active_chemo_regimen` (lazy).
- `clinosim.modules.population.person_identity` — `sample_given_name`
  (emergency-contact name sampling) and `generate_phone` (the contact's
  mobile number, lazy).
- `clinosim.modules.population.pediatric_anthropometry` —
  growth-chart height parameters for the pediatric branch.
- Asthma (J45) home medication is age-banded in `chronic_medications.yaml`
  through `min_age` / `max_age` (Issue #3264): budesonide nebulized 2-5 y,
  fluticasone propionate pMDI 6-11 y, fluticasone/salmeterol from 12 y
  (GINA 2024 Box 11-3 / Box 4-2; a band consumes no random draw).
- `clinosim.locale.loader` — `load_names(country)` (emergency-contact
  given names), `load_chronic_medications`, `load_chemo_regimens`.
- `clinosim.seeding` — `chronic_medication_seed`,
  `chemotherapy_regimen_seed`.
- `clinosim.modules.drug_safety`, `clinosim.codes.drugs` (lazy) —
  home-medication safety check and drug resolution.
- `clinosim.types.patient` — `PatientProfile`,
  `PatientPhysiologicalProfile`, `BaselineVitals`, `HomeMedication`,
  `ChronicCondition`, `PersonName`.
- `clinosim.datafiles` — `load_data_yaml` (`stage_severity.yaml`);
  `clinosim.modules.longitudinal.loader` /
  `longitudinal.patterns.markov` (lazy) — stage distributions read
  from the Markov stage YAMLs (`_severity_activation.py`).
- `numpy` — `np.random.Generator` (rng.beta, rng.choice, rng.normal).
- `pydantic` — `_StageSeverityConfig`.
- `clinosim.modules.drug_safety` — also `SEVERITY_RANK`, `SafetySkipEntry`, `SafetyVerdict`, `drugs_yielding_to`, `limit_triple_antithrombotic` (lazy, in-function import).
- `clinosim.modules.longitudinal` — also `MarkovSpec`, `load_attribute_specs` (lazy, in-function import).
- `clinosim.modules.observation` — `pediatric_vital_range` (lazy, in-function import).
- `clinosim.modules.population` — also `pediatric_height_params`.
- `clinosim.modules.disease` — `discharge_holds.held_drug_keys` (lazy, in-function import; Issue #4288: the yearly profile leaves out the drugs an open hold covers).

## Constants and configuration

- **Threshold table**: [`_patient_activator_thresholds.py`](_patient_activator_thresholds.py)
  — every scalar previously inline in `activator.py` lifted here
  (Issue #637). Named clusters include:
  - `BASELINE_{HR,SBP,DBP,RR,SPO2,TEMPERATURE}_*` — age / sex
    scaling, means, standard deviations, ceilings for the six
    vital-sign types; `PEDIATRIC_BASELINE_SPO2_{MEAN,CEILING}` centre a
    child's (under 18) baseline SpO2 on 99 % (Issue #2987). A child's
    `BaselineVitals.reference_age_months` records the age its heart and
    respiratory rate were set for (registration; birth for a newborn), and
    every measurement carries them to the age at that time at the same
    Fleming 2011 centile (`physiology.engine`, Issue #2988); adults keep
    `None` and their stored baseline.
  - `AGE_PENALTY_{MIN_AGE,SCALE,HEPATIC_RATIO}` — reserve
    depletion beyond `AGE_PENALTY_MIN_AGE`.
  - `RESERVE_FLOOR`, `IMMUNE_REACTIVITY_BETA_PARAMS` —
    physiological-reserve sampling shape (the shared reserve Beta,
    `_RESERVE_BETA_PARAMS = (30, 2)`, lives in `activator.py`).
  - The country-varying poor / normal / rapid / ultra_rapid
    drug-metabolizer distribution is in
    `clinosim/locale/<cc>/population_genetics.yaml` (Issue #3142).
  - `DELIRIUM_{BETA_PARAMS,ELDERLY_AGE_THRESHOLD,ELDERLY_PREMIUM,DEMENTIA_PREMIUM,PARKINSON_PREMIUM}`
    — delirium-risk model.
  - `DVT_{BETA_PARAMS,ELDERLY_AGE_THRESHOLD,ELDERLY_PREMIUM}` — DVT
    susceptibility.
  - `CHRONIC_{ONSET_YEAR_MIN,ONSET_YEAR_MAX_EXCLUSIVE,ONSET_MONTH_MIN,…}`
    — chronic-condition onset date sampling. The onset never precedes the birthday at the condition's minimum onset age (`locale/shared/chronic_onset_min_age.yaml`, taken in calendar years); a person still below that age at the anchor does not carry the condition (Issue #3834).
  - `CHRONIC_{CONTROLLED_PROBABILITY,SEVERITY_MILD_PROBABILITY}`.
- **Stage + severity tables**: [`_severity_activation.py`](_severity_activation.py)
  (Issue #637) —
  - Per-condition stage weight tuples (e.g. CKD, NYHA, GOLD),
    validated at import to sum to 1.0.
  - `STAGE_SEVERITY: dict[str, dict[str, float]]` — loaded at import
    from [`reference_data/stage_severity.yaml`](reference_data/stage_severity.yaml)
    (Issue #2525) and validated by the `_StageSeverityConfig` Pydantic
    model (`extra="forbid"`; every scale non-empty, scores in
    `[0, 1]`, non-decreasing along the scale). Per condition
    code, maps a stage text to a `[0.0, 1.0]` severity score consumed by
    [`clinosim.modules.physiology.engine.initialize_state`](../physiology/README.md).
    Scores above each condition's severe-threshold (defined in
    `clinosim/modules/physiology/_coupling_coefficients.py`) fire
    the "severe" physiology branch.
- **Test-patient fixture**: [`test_patient.py`](test_patient.py) —
  `create_test_patient()` returns a deterministic 72-year-old JP
  female with hypertension + type-2 diabetes; used by legacy
  v0.1-alpha tests that need a stable patient without booting the
  full population module.

## Directory contents

```
clinosim/modules/patient/
  __init__.py                          empty
  activator.py                         activate_patient orchestrator
  _patient_activator_thresholds.py     named thresholds (478 LOC, Issue #637)
  _marital.py                          marital status + contact relationship from locale marital_status.yaml (Issue #3189)
  _severity_activation.py              chronic-condition stage + severity tables (Issue #637)
  stroke_sequela_stages.py             public I69.x mRS stage labels + weights (Issue #4129)
  medication_timeline.py               home medications in effect on a day (Issue #3199)
  dialysis_marker.py                   maintenance-dialysis marker of a CKD stage G5 person, derived from the person id and a salt (Issue #4644)
  test_patient.py                      deterministic create_test_patient() fixture
  reference_data/
    stage_severity.yaml                ICD base code → stage → severity score (STAGE_SEVERITY, Issue #2525)
  SPEC.md                              extended design reference (not runtime)
```

The module has **no `enricher.py` and no `audit.py`** — the
activator is called directly by the simulator, chronic-medication
data lives in `clinosim/locale/`, and verification is via the tests
below. `reference_data/` holds only `stage_severity.yaml`.

## Enricher wiring

Not applicable — this module is invoked directly by the simulator
when a person first needs a clinical profile, not through
`register_builtin_enrichers`. It has no seed offset in
`ENRICHER_SEED_OFFSETS`. The `activate_patient` call happens inside
the caller-owned cache keyed by `(person_id, as_of_year)` so
activation is exactly-once per key.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Patient cache | [`clinosim/simulator/_setup.py`](../../simulator/_setup.py) (`_activate_cached_person`) | Activates on cache miss; called from `_dispatch.py` and the `phases/` runners (`_readmission`, `_post_discharge`, `_healthcare_calendar`, `_ed_slot`). |
| Forced scenarios | [`clinosim/simulator/engine.py`](../../simulator/engine.py) (`run_forced`) | Activates the synthetic `FORCED-NNNN` persons. |
| Enumeration path | [`clinosim/simulator/enumerate.py`](../../simulator/enumerate.py) (`run_enumeration`) | Late-imports `activate_patient` for the enumeration entry point. |
| CLI single-encounter driver | [`clinosim/simulator/cli_test_encounter.py`](../../simulator/cli_test_encounter.py) (`_run_test_encounter_debug`, `_run_test_encounter_generate`) | Activates one patient at a time for smoke runs. |
| Outpatient encounter | [`clinosim/simulator/outpatient.py`](../../simulator/outpatient.py) | Uses `PatientProfile` fields set by the activator. |
| Types layer | [`clinosim/types/patient.py`](../../types/patient.py) | The activator populates every field on `PatientProfile` + child types. |

## Testing

```bash
pytest tests/unit -k "patient or activator" -q
pytest tests/integration -k "patient_cache" -q
```

Individual files:

- [`tests/unit/types/test_patient_profile.py`](../../../tests/unit/types/test_patient_profile.py)
  — `PatientProfile` type shape.
- [`tests/unit/factories/test_patient_factory_fixture.py`](../../../tests/unit/factories/test_patient_factory_fixture.py)
  — `create_test_patient()` fixture stability.
- [`tests/unit/modules/patient/test_patient_cache_current_meds_sync.py`](../../../tests/unit/modules/patient/test_patient_cache_current_meds_sync.py)
  — patient-cache home-medication sync (the "same patient across
  encounters carries the same meds" contract).
- [`tests/unit/modules/patient/test_activator_chronic_medications_exclusive.py`](../../../tests/unit/modules/patient/test_activator_chronic_medications_exclusive.py)
  — chronic-medication attachment is exclusive per disease.
- [`tests/integration/test_patient_cache_current_meds_carryforward.py`](../../../tests/integration/test_patient_cache_current_meds_carryforward.py)
  — cross-encounter cache carryforward end-to-end.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
