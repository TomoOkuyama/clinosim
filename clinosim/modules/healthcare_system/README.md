# `clinosim.modules.healthcare_system` — country-specific configuration loader

## Purpose

Single loader for the country-specific configuration bundle
(`HealthcareSystemConfig`) that other modules consult to switch
country-dependent behaviour: lab-order frequency, discharge criterion,
target length of stay, and the four code-system identifiers
(diagnosis / drug / lab / procedure). The YAML files live under
[`clinosim/config/`](../../config/), not under the module — this
module owns the load, cache, and country-dispatch contract.

## Scope

- **In scope**: reading `clinosim/config/{japan,us}.yaml` into a
  Pydantic `HealthcareSystemConfig`, per-country `@lru_cache`,
  the file named by the country profile (`healthcare_system` in
  `clinosim/locale/<cc>/country.yaml`: JP → `japan.yaml`, US →
  `us.yaml`; a country without a profile or without that key →
  `KeyError`, Issue #3192).
- **Out of scope**: hospital-level layout / bed count / department
  operations (in [`clinosim/config/hospital_*.yaml`](../../config/)
  and consumed by [`clinosim.modules.facility`](../facility/README.md)),
  patient demographics / lab reference ranges / drug-code mapping
  (locale-scoped, in [`clinosim/locale/<country>/`](../../locale/)),
  cross-facility referral or scheduling (not modelled today),
  FHIR `Organization` emission (in
  [`clinosim.modules.output`](../output/README.md)).

## Public API

The module exposes a single function via the `loader` submodule; the
package's `__init__.py` is empty and callers import the loader
directly:

```python
from clinosim.modules.healthcare_system.loader import load_healthcare_config

cfg = load_healthcare_config("JP")
# cfg.lab_frequency_multiplier  -> 1.3
```

`load_healthcare_config` is `@lru_cache(maxsize=2)`, so repeated
lookups within a run are free. The returned model is treated as
read-only by every consumer — do not mutate the shared instance.

## Determinism

Not applicable — the module makes no random draws. The loaded config
is a pure function of the country string (plus the on-disk YAML),
and the returned Pydantic model is shared read-only.

## Dependencies

- `yaml` — YAML parser.
- `clinosim.types.config` — `HealthcareSystemConfig` (Pydantic
  BaseModel).
- No dependency on any other `clinosim.modules.*` — this is a
  **leaf module** so every other module may depend on it without
  cycles.

## Constants and configuration

- [`clinosim/config/japan.yaml`](../../config/japan.yaml) and
  [`clinosim/config/us.yaml`](../../config/us.yaml) — the two config
  files. Fields (all documented in
  [`clinosim/types/config.py`](../../types/config.py)):
  - `country`: `"JP"` or `"US"`.
  - `lab_frequency_multiplier` (float, default `1.0`) — scales lab
    ordering rate downstream. JP config = `1.3`, US = `0.8`.
  - The former `discharge_criteria`, `target_los_multiplier` and
    `*_code_system` fields had no reader and were removed (#2208);
    code systems are chosen per country in `clinosim/codes` and LOS
    comes from the disease protocols.
- Country → file: the country profile's `healthcare_system` (the
  stem of the file in `clinosim/config/`). To add a country, add the
  YAML and name it in the country's `country.yaml`.
- Extended reference material for future fields — comorbidity
  multipliers, insurance system tables, DPC / DRG parameters,
  screening programmes — is documented in the module's
  [`SPEC.md`](SPEC.md). The runtime `HealthcareSystemConfig` today
  is intentionally the minimal v0.1 subset.

## Directory contents

```
clinosim/modules/healthcare_system/
  __init__.py                     empty
  loader.py                       load_healthcare_config only
  SPEC.md                         extended v1+ design reference (not runtime data)
```

The module has **no `engine.py`, no `enricher.py`, no `audit.py`,
and no `reference_data/`** — its entire runtime surface is
`loader.py`.

## Enricher wiring

Not applicable — this module is a country-config loader, not an
enricher. It is not registered with `register_builtin_enrichers`
and has no seed offset in `ENRICHER_SEED_OFFSETS`. The simulator
boot path calls `load_healthcare_config` directly and passes the
resulting `HealthcareSystemConfig` as the `healthcare` argument
(`ForwardContext.healthcare`, `_simulate_patient(..., healthcare, ...)`)
down to the daily loop.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Simulator boot | [`clinosim/simulator/engine.py`](../../simulator/engine.py) | Calls `load_healthcare_config(config.country)` in the cohort run and in the single-scenario path, and passes the model on as `healthcare` (e.g. `ForwardContext.healthcare`). |
| `HealthcareSystemConfig` field consumers | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | Reads `healthcare.lab_frequency_multiplier` to scale inpatient lab frequency — the only field read today. |

## Testing

`tests/unit/modules/healthcare_system/test_country_selection_3192.py` checks the file each
profile names and that a country without one fails. The loader is also
exercised by any test that boots the simulator (e.g.
`pytest tests/integration -q`).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
