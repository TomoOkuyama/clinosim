# `clinosim.config` — runtime configuration YAMLs

## Purpose

`clinosim.config` is a **YAML-only Python package**: `__init__.py` is
empty, and the directory exists to ship a set of runtime configuration
files at a stable import-adjacent path. The YAMLs describe hospital
capacity / operations, country defaults (US / JP), and LLM-provider
settings that `clinosim.simulator` reads at startup.

Because these files ship inside the `clinosim` Python package, they
are accessible from an installed wheel via `importlib.resources` (or
by string path from the source tree) without requiring a separate
data-file path.

## Scope

- **In scope**: hospital-configuration YAMLs, country-default YAMLs
  (`us.yaml` / `japan.yaml`), LLM-service YAMLs (base +
  provider-specific overrides).
- **Out of scope**: reference clinical data (that lives in
  `clinosim/modules/*/reference_data/`), locale-specific data (that
  lives in `clinosim/locale/`), user-created dataset presets (those
  live at repo-root `datasets/`), release-artefact configuration
  (that lives in `pyproject.toml`).

## Public API

There is no Python API. `__init__.py` is empty by design. Consumers
read the YAMLs through their own loaders:

- `hospital_*.yaml` — `clinosim.simulator._setup._load_hospital_ops`
  (explicit `--hospital-config` path) or
  `clinosim.modules.facility.hospital_state.load_hospital_operations`
  (default `hospital_operations.yaml`), both validated at load by
  `clinosim.modules.facility.hospital_config.HospitalConfig` through
  `load_validated_yaml` (no unknown key at any level; the error names
  the file).
- `japan.yaml` / `us.yaml` —
  `clinosim.modules.healthcare_system.loader.load_healthcare_config`
  → `clinosim.types.config.HealthcareSystemConfig`.
- `llm_service*.yaml` — `clinosim.simulator.cli_narrate` (or an explicit
  `--llm-config` path).
- `determinism.yaml` — `clinosim.determinism`.
- `fhir_load.yaml` — `clinosim.simulator.fhir_load` (`clinosim load`).
- `pediatric_cutoff.yaml` — `clinosim.age_bands.pediatric_upper_age_years`.

## Determinism

Not applicable — the package ships static data and holds no runtime
logic. YAMLs are loaded lazily by consumers; a given file's byte
contents produce the same in-memory dict on every load (subject to
YAML library determinism, which is guaranteed for the safe-loader
subset the project uses).

## Dependencies

None at package level. Consumers pull in `pyyaml` themselves.

## Constants and configuration

### `hospital_operations.yaml` — default 50-bed community hospital

Defines resource capacity, staffing, and daily patterns that
determine how long patients wait for tests, imaging, and procedures.
Copy and adjust to simulate a different hospital shape.

Key top-level keys:

| Key | Purpose | Example |
|---|---|---|
| `recommended_population` | Default catchment population per country (`US` / `JP` / `default`) | `US: 40000`, `JP: 10000`, `default: 40000` |
| `imaging.wado_base_url` | WADO base URL for imaging Endpoint emission | `https://wado.clinosim.example/dicomweb` |
| `available_departments` | Departments that exist at this hospital | `internal_medicine`, `cardiology`, … |
| `department_rollup` | Granular specialty → available department mapping | (see file) |
| `wards` / `ward_capacity` | Ward definitions and beds per ward | (see file) |
| `resource_capacity` | Analysers / scanners / OR / ED / inpatient beds | `inpatient_beds: 50`, `ed_beds: 8` |
| `staffing` | Nursing / physician / pharmacy counts | (see file) |
| `base_processing_time` / `reporting_time` | Base minutes per order and imaging reporting minutes | `lab_routine: 55` |
| `delay_limits` | Calibrated turnaround limits per resource (cited benchmark, Issue #3287) | `lab: {max_load_factor: 1.5, max_delay_minutes: {stat: 60, routine: 120}}` |

### `hospital_small.yaml` / `hospital_large.yaml`

Alternate hospital sizes:

- `hospital_small.yaml` — **10-bed clinic** with inpatient beds,
  recommended catchment `12000`. Suitable for outpatient-heavy
  simulations with occasional short admissions.
- `hospital_large.yaml` — **200-bed regional hospital**, 20 ED beds,
  recommended catchment `50000`.
  Full-service teaching / regional referral shape.

Both share the schema of `hospital_operations.yaml`; select at
generation time via `clinosim simulate --hospital-config <path>`.

### Hospital files (how to read them)

The three `hospital_*.yaml` files share one structure; each file's header says what it is, and this section explains the keys once. All files are edited as text and validated at load, so an unknown key or an inconsistent bed count stops the run.

| Key | Meaning |
|---|---|
| `hospital_scale` | Size label (small / medium / large) that sizes the generated staff roster. |
| `recommended_population` | Residents of the catchment the hospital serves; the default population size. A number, or one number per country (`US`, `JP`, `default`). |
| `imaging.wado_base_url` | Placeholder web address of the imaging server, written into the generated imaging Endpoint records. |
| `available_departments` | The departments that exist (clinical service lines). |
| `departments_without_physicians` | Departments staffed by other professionals only (dietitians, social workers, radiologists, the checkup unit). |
| `department_rollup` | Specialties without a department of their own, mapped to the department that covers them. |
| `wards` / `ward_capacity` | Ward ids per department (`ER` and `OPD*` are outpatient areas without beds) and the number of beds per inpatient ward. The capacities must sum to `inpatient_beds + perinatal_beds`. |
| `resource_capacity` | Number of lab analysers, CT and MRI scanners, X-ray and ultrasound rooms, operating rooms, ED beds, inpatient beds and perinatal (maternity and newborn) beds; 0 means the hospital does not have it. |
| `staffing` | For the day (08-16), evening (16-24) and night (00-08) shift, the fraction of full staffing (0.0-1.0) of each staff group; `weekend_modifier` scales it on Saturday and Sunday. |
| `daily_patterns` | Predictable busy periods (an hour window and/or a weekday, 0 = Monday) that add load to a resource's queue. |
| `base_processing_time` | Minutes to carry out one order with no queue and full staff, for urgent (`stat`) and normal (`routine`) orders. |
| `delay_limits` | Ceilings on the turnaround of a resource so a busy night does not produce absurd waits; calibrated to published laboratory benchmarks (cited in the file). |
| `reporting_time` | Minutes for a radiologist to read and report a study. |
| `perinatal_wards` | The maternity ward and the newborn nursery that the delivery pathway admits to. |

### `japan.yaml` / `us.yaml`

Country-default overrides. Each declares `country: "JP" | "US"` and
country-specific clinical practice knobs:

- `lab_frequency_multiplier` (JP: 1.3, US: 0.8) — scales the per-day
  lab-order rate for the country's practice pattern.

### `llm_service.yaml` and provider overrides

- `llm_service.yaml` — default LLM configuration.
- `llm_service.bedrock.yaml` — AWS Bedrock provider.
- `llm_service.sakura.yaml` — Sakura Internet GPU provider (see
  [`docs/sakura_gpu_setup.md`](../../docs/sakura_gpu_setup.md)).

See
[`clinosim/modules/llm_service/README.md`](../modules/llm_service/README.md)
for how the LLM service consumes these files and switches between
providers.

## Directory contents

```
clinosim/config/
  __init__.py                   (empty by design)
  determinism.yaml              transcendental-precision knobs
                                (mpmath prec / RNG proxy — see
                                clinosim/determinism.py)
  fhir_load.yaml                `clinosim load` settings (load order, batch size, retries)
  pediatric_cutoff.yaml         the one pediatric upper age (18 years)
  hospital_operations.yaml      default 50-bed community hospital
  hospital_small.yaml           10-bed clinic
  hospital_large.yaml           200-bed regional hospital
  japan.yaml                    JP country defaults
  us.yaml                       US country defaults
  llm_service.yaml              default LLM configuration (Ollama)
  llm_service.bedrock.yaml      AWS Bedrock provider
  llm_service.sakura.yaml       Sakura Internet GPU provider
```

## Testing

`tests/unit/modules/facility/test_hospital_config_completeness.py` checks every shipped
`hospital_*.yaml` for completeness and self-consistency. The other YAMLs
are exercised indirectly by every test that runs a simulation:
`hospital_*.yaml` is checked at load time by `validate_hospital_ops`,
and the country YAMLs are parsed into `HealthcareSystemConfig`. A
malformed YAML fails those tests fast.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
