# healthcare_system — Healthcare System Configuration

## Purpose
Provide the country-level configuration bundle that other modules consult to switch country-dependent behaviour. Today that bundle holds one clinical-practice parameter, the lab-order frequency multiplier. The module has no dependencies: it is a pure configuration provider (a leaf module).

The implemented loader, its file layout and its consumers are described in [`README.md`](README.md).

## Inputs
- Country code: `"JP"` or `"US"`, as set in `SimulatorConfig.country`.
- The country profile (`clinosim/locale/<cc>/country.yaml`) names the file to read in its `healthcare_system` key (JP: `japan`, US: `us`).

## Outputs
- `HealthcareSystemConfig` (`clinosim/types/config.py`), a Pydantic model with two fields:

| Field | Type | Default | JP | US |
|---|---|---|---|---|
| `country` | `str` | required | `"JP"` | `"US"` |
| `lab_frequency_multiplier` | `float` | `1.0` | `1.3` | `0.8` |

The values are in `clinosim/config/japan.yaml` and `clinosim/config/us.yaml`. They are modelling choices of this simulator; no published figure backs them.

## Dependencies
- None on other `clinosim.modules.*`. It reads the country profile (`clinosim/country_profile.py`) to find the file name.

## Internal Design

`loader.py::load_healthcare_config(country)` is the whole module. It resolves the file name through `country_profile(country).healthcare_system`, reads `clinosim/config/<name>.yaml` with `yaml.safe_load` and returns `HealthcareSystemConfig(**data)`. The result is cached (`@lru_cache(maxsize=2)`) and shared, so callers must not mutate it. A country without a profile, or whose profile has no `healthcare_system`, raises `KeyError`; a missing file raises `FileNotFoundError`. There is no user-override layer: a key in the YAML that the model does not declare is not read.

## Confirmed Specifications

### 1. `lab_frequency_multiplier`

The simulator calls `load_healthcare_config(config.country)` in `clinosim/simulator/engine.py` and passes the model down as `healthcare`. Its only reader is the inpatient daily loop (`clinosim/simulator/daily_loop.py`), which uses the multiplier as the starting value of the day's lab-frequency factor. That factor is then multiplied by the severity, near-discharge, weekend and late-stay-stable factors (the `LAB_FREQ_MULT_*` constants in `daily_loop.py`) and passed to `place_daily_lab_orders` (`clinosim/modules/order/engine.py`). There, for a protocol test whose frequency is `daily`, the effective frequency is `japan_modifier * factor` (the test's own `japan_modifier`, default `1.0`); a value below `1.0` skips that test on a day with probability `1 - effective frequency`. A value of `1.0` or more does not add orders. Tests with the `every_3_days` frequency are unaffected by the multiplier.

So the US value `0.8` thins out the daily monitoring labs, and the JP value `1.3` keeps them at the protocol baseline unless another factor or a test's `japan_modifier` brings the product below `1.0`.

## Not implemented

Earlier drafts of this specification listed a much larger country bundle. None of the following is a field of `HealthcareSystemConfig` or a key of `clinosim/config/{japan,us}.yaml`:

- follow-up interval and compliance, medication adherence and rehabilitation-transfer rates;
- an imaging-frequency multiplier, a target length-of-stay multiplier, readmission penalty, defensive-medicine factor, prior authorization and social-admission rate;
- reimbursement parameters (DPC period multipliers, MS-DRG payment and readmission penalty) and copay rates;
- screening-programme parameters, care-transition probabilities, and a user-supplied partial override YAML.

Country-specific data that does exist lives elsewhere, one file per country under `clinosim/locale/<cc>/`: the population profile and the care-seeking parameters in `demographics.yaml`; the insurance categories in `identity.yaml`; the discharge criteria, facility discharge and time to surgery in `care_practice.yaml`; the clinic closing days in `clinic_calendar.yaml`. Code systems are chosen per country in the country profile and `clinosim/codes`; length of stay comes from the disease protocols.

## Design Notes
- The YAML files are the single source of truth for country-specific behaviour; no module hard-codes a country branch for these values.
- A key is added to `HealthcareSystemConfig` only together with the code that reads it. Keys that nothing read (`discharge_criteria`, `target_los_multiplier`, the `*_code_system` fields) were removed.
