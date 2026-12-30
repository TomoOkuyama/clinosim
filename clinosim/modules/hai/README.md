# `clinosim.modules.hai` — HAI onset sampling + culture + lab lift

## Purpose

Samples healthcare-associated infection (HAI) events — CLABSI,
CAUTI, VAP — per encounter based on CDC NHSN per-line-day risk
rates, writes the events into `record.extensions["hai"]`, generates
a companion `MicrobiologyResult` so the existing FHIR builder emits
the culture automatically, and lifts existing WBC + CRP observations
via a closed-form forward delta so lab values reflect the newly
introduced infection.

Combined with [`clinosim.modules.device`](../device/README.md)
(POST_ENCOUNTER order=70, produces line-days),
[`clinosim.modules.antibiotic`](../antibiotic/README.md)
(POST_ENCOUNTER order=85, empirical regimen), and the observation
microbiology emitter, this module is the middle of the four-module
HAI cascade.

## Scope

- **In scope**: `sample_hai_onset` — CDC NHSN per-line-day risk
  sampling per device (`cvc` → CLABSI, `indwelling_catheter` → CAUTI,
  `mechanical_ventilator` → VAP) on top of `extensions["device"]`
  line-days (cumulative risk `1 - (1 - per_day_risk)^line_days`, onset
  day uniform in `[2, line_days)`, line_days = 7 when the device has
  no removal date);
  `_sample_organism` — organism selection from
  `hai_organisms.yaml`; `_add_days` date helper;
  `apply_hai_lab_lift` — closed-form WBC + CRP forward
  delta with `_hai_lift_delta` mirroring the `derive_lab_values`
  CRP + WBC formula (the state at the draw time between
  `state_history[day_index]` and `state_history[day_index + 1]`,
  `physiology.engine.state_during_stay`, CRP at its lag before the draw,
  Issue #4546; then `round_to_precision` +
  `determine_flag` re-applied; called from
  `clinosim/simulator/inpatient.py` after the POST_ENCOUNTER stage, not
  from the enricher); load-time YAML validation for all six files
  (the Pydantic models `HaiOrganisms` / `HaiRates` /
  `HaiCodes` / `HaiSpecimens` in `engine.py`,
  inline checks in `load_hai_antibiogram` (`__init__.py`),
  `_validate_hai_lab_lift_config` in `lab_lift.py`); per-culture
  S/I/R susceptibility draws from `hai_antibiogram.yaml`; the
  `HAI_TYPES` canonical constant.
- **In scope (audit)**: [`audit.py`](audit.py) — the per-module
  AD-60 audit plug-in. Registers a synthetic-CAUTI
  `lift_firing_proof` that reproduces the closed-form delta the
  runtime would produce, plus canonical-constants + structural-obs-codes checks
  and a clinical-acceptance cohort gate (CAUTI WBC delta ≥ 1500,
  CRP delta ≥ 25; CLABSI / VAP each ≥ 3000 / ≥ 50). The gate
  counts events (encounters with the infection), not results: below 5
  events it reports INFO and neither warns nor fails.
- **Out of scope**: device line-day generation
  ([`device`](../device/README.md)); empirical / narrowing
  antibiotic regimen construction
  ([`antibiotic`](../antibiotic/README.md)); FHIR
  `Observation` / `DiagnosticReport` emission for the culture
  ([`output/fhir_r4/labs/`](../output/fhir_r4/) —
  `fhir_r4/labs/microbiology.py`); ServiceRequest emission
  ([`order`](../order/README.md)).

## Public API

```python
# Package __all__ (11 names)
from clinosim.modules.hai import (
    HAI_TYPES,                                     # ("clabsi", "cauti", "vap")
    load_hai_antibiogram,                          # () -> dict (@lru_cache, validated)
    sample_hai_onset,                              # (device, rate_cfg, rng) -> (occurred, onset_day_offset | None)
    load_hai_rates,                                # () -> dict (@lru_cache)
    hai_culture_order_id,                          # (encounter_id, hai_id) -> order id of the HAI culture order (engine.py)
    hai_icd10_code,                                # (hai_type) -> ICD-10 code for the HAI type
    load_hai_codes,                                # () -> dict (@lru_cache)
    load_hai_organisms,                            # () -> dict (@lru_cache)
    load_hai_specimens,                            # () -> dict (@lru_cache)
    enrich_hai,                                    # POST_ENCOUNTER entry (from enricher.py)
    cut_at_snapshot,                               # (record, snapshot_dt) -> None; AD-32 cut of HAI events, their culture orders + cultures (snapshot.py)
)
# Not re-exported by the package:
from clinosim.modules.hai.lab_lift import (
    apply_hai_lab_lift,                            # (record, encounter, state_history, admission_datetime, country)
                                                   #   -> int (# observations modified; mutates lab_results)
    _hai_lift_delta,                               # closed-form WBC / CRP delta
)
```

## Determinism

- Sub-seed offset `0x4841` (`"HA"`) — registered in
  [`clinosim/seeding.py`](../../seeding.py) via
  `ENRICHER_SEED_OFFSETS["hai"]`.
- Per-patient sub-RNG via `derive_sub_seed(master_seed, offset,
  patient_id)` — main patient RNG untouched (AD-16).
- Lab lift is deterministic (closed-form delta, no rng draw); the
  state snapshot input is fully determined by the pre-lift state
  history, so applying / not applying the lift is byte-clean apart
  from the WBC / CRP observation values themselves.
- **Canonical `HAI_TYPES = ("clabsi", "cauti", "vap")`** — lowercase
  strings MUST be used everywhere. The prior UPPERCASE YAML keys +
  lowercase enricher writes silently no-op'd the entire
  lab lift in production; a YAML integrity test plus
  this single source of truth prevents that class of regression.

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`,
  `get_or_create_container`, `normalize_probabilities`.
- `clinosim.modules.physiology._lab_derivation_thresholds` — WBC
  formula constants shared with `derive_lab_values`.
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`.
- `clinosim.modules.antibiotic` — `ANTIBIOTIC_LOINC_LOOKUP`
  (consumed by the enricher when writing the culture's
  susceptibilities, and by `load_hai_antibiogram` validation).
- `clinosim.modules.observation.engine` — `round_to_precision`,
  `determine_flag` (re-applied post-lift).
- `clinosim.modules.observation.microbiology` —
  `workup_culture_order` (lazy import in the enricher).
- `clinosim.modules.device.engine` — `load_devices_config` (lazy
  import in `engine.py`; each `hai_rates.yaml` `source_device_type`
  must name a device in `devices.yaml`).
- `clinosim.audit.registry` (via `audit.py`) — AD-60 audit
  registration.
- `clinosim.determinism` — `default_rng` for the per-patient sub-RNG.
- `clinosim.fired_counters` — `count` (the `hai.event.<type>` fired counter of the refactoring proof, Issue #3976; draws nothing).
- `clinosim.codes` — `code_exists` (code validation in the YAML
  models).
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`.
- `clinosim.locale` — `loader.load_code_mapping` (`engine.py`),
  `loader.lab_codes` (`audit.py`), `i18n.t` (enricher).
- `clinosim.types.device` — `DeviceRecord`; `clinosim.types.hai` —
  `HAIEvent`; `clinosim.types.microbiology` — `MicrobiologyResult`,
  `SusceptibilityResult`; `clinosim.types.encounter` — `Order`,
  `OrderStatus`, `OrderType`.
- `numpy`, `pydantic` (reference-YAML models in `engine.py`).
- `clinosim.modules.observation` — also `clamp_to_physiologic_limits`.
- `clinosim.modules.physiology` — also `WBC_BASE`, `WBC_CIRCADIAN_AMPLITUDE`, `WBC_CIRCADIAN_HOUR_OFFSET`, `WBC_CIRCADIAN_HOUR_PERIOD`, `WBC_HIGH_INFLAMMATION_LEUKOPENIA_SCALE`, `WBC_HIGH_INFLAMMATION_THRESHOLD`, `WBC_INFLAMMATION_SCALE`, `WBC_LEUKOPENIA_FLOOR`, `pediatric_lab_scale`.
- `clinosim.modules.clinical_course` — `terminal_course.drop_reports_after_death`, `terminal_course.record_death_time` (lazy import in the enricher: no HAI culture reported after the death, Issue #4448).

## Constants and configuration

- **`HAI_TYPES`** — canonical lowercase tuple defined in
  `__init__.py` BEFORE any submodule import (avoids circular
  dependency with `enricher.py`).
- **Six YAML files** ([`reference_data/`](reference_data/)) with a
  6-layer per-validator sibling sweep (Issue #121-#122):
  - `hai_organisms.yaml` — organism SNOMED catalog per HAI type.
  - `hai_rates.yaml` — per-line-day HAI risk rates (CDC NHSN 2018-2020).
  - `hai_codes.yaml` — HAI condition codes (ICD-10 + SNOMED) per type.
  - `hai_specimens.yaml` — specimen type per HAI type.
  - `hai_antibiogram.yaml` — organism × antibiotic S/I/R rates
    (loaded by `load_hai_antibiogram` in `__init__.py` and consumed by
    the hai enricher and the antibiotic narrow-ladder validator;
    validated 3-way against
    `HAI_TYPES` + `hai_organisms.yaml` + `ANTIBIOTIC_LOINC_LOOKUP`).
  - `hai_lab_lift.yaml` — per-HAI-type WBC + CRP delta parameters
    used by `_hai_lift_delta`.
- **7-layer system-level silent-no-op defense**: canonical URIs + ID prefixes + validator
  ordering + reverse-coverage (forward + staleness) +
  `HAI_EVENT_ID_SYSTEM` shared between writer + reader; see
  [`AGENTS.md`](../../../AGENTS.md) HAI-cascade section for the
  full 7-layer + per-validator 6-layer pattern.

## Directory contents

```
clinosim/modules/hai/
  __init__.py                    HAI_TYPES canonical constant + load_hai_antibiogram + re-exports engine loaders / enrich_hai
  engine.py                      sample_hai_onset + loaders + validators + _sample_organism
  enricher.py                    POST_ENCOUNTER enrich_hai
  lab_lift.py                    apply_hai_lab_lift + _hai_lift_delta
  snapshot.py                    cut_at_snapshot (AD-32 snapshot cut of HAI events, culture orders + cultures)
  audit.py                       AD-60 audit plug-in — lift_firing_proof
  reference_data/
    hai_organisms.yaml           organism SNOMED catalog
    hai_rates.yaml               per-line-day HAI risk rates
    hai_codes.yaml               HAI ICD + SNOMED codes per type
    hai_specimens.yaml           specimen type per HAI type
    hai_antibiogram.yaml         organism × antibiotic S/I/R
    hai_lab_lift.yaml            WBC + CRP delta parameters
```

## Enricher wiring

Registered in
[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py):

- `name="hai"`, `stage=POST_ENCOUNTER`, `order=80`,
  `enabled=lambda c: True`. Runs AFTER `device` (order=70) so
  `extensions["device"]` is available.
- The `audit.py` module registers with the AD-60 audit framework at
  import time.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) | POST_ENCOUNTER order=80 registration. |
| Audit registry | [`clinosim/modules/hai/audit.py`](audit.py) | AD-60 audit plug-in — lift_firing_proof + canonical / structural / clinical checks. |
| Antibiotic enricher | [`clinosim/modules/antibiotic/enricher.py`](../antibiotic/enricher.py) | Reads `extensions["hai"]` for empirical regimen selection. |
| Inpatient simulator | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | Runs the POST_ENCOUNTER stage, then `apply_hai_lab_lift`. The cut at the end date (`cut_at_snapshot`: future HAI events, their culture orders and cultures) is made later by the output view, `simulator/snapshot_view.py`. |
| Observation microbiology emitter | [`clinosim/modules/observation/microbiology.py`](../observation/microbiology.py) | Emits `Observation.specimen.reference` and the `HAI_EVENT_ID_SYSTEM` identifier on HAI-derived cultures. |
| FHIR microbiology / diagnostic-report / servicerequest / document chain | integration tests (see below) | End-to-end HAI cascade emission. |

## Testing

```bash
pytest tests/unit -k "hai" -q
pytest tests/integration -k "hai" -q
clinosim audit run -d <cohort_dir> --module hai
```

Individual files:

- [`tests/unit/modules/hai/test_hai_yaml_validators.py`](../../../tests/unit/modules/hai/test_hai_yaml_validators.py)
  — the 6-layer per-validator sibling sweep.
- [`tests/unit/modules/hai/test_hai_engine.py`](../../../tests/unit/modules/hai/test_hai_engine.py)
  — `sample_hai_onset` + organism sampling.
- [`tests/unit/modules/hai/test_hai_enricher.py`](../../../tests/unit/modules/hai/test_hai_enricher.py)
  — POST_ENCOUNTER enricher determinism + `extensions["device"]`
  consumption.
- [`tests/unit/modules/physiology/test_derive_lab_values_hai.py`](../../../tests/unit/modules/physiology/test_derive_lab_values_hai.py)
  — lab-lift closed-form vs `derive_lab_values` parity.
- [`tests/unit/modules/hai/test_forced_scenario_hai.py`](../../../tests/unit/modules/hai/test_forced_scenario_hai.py)
  — `ForcedScenario.force_hai_event` deterministic injection. A forced run whose stays record no infection of that type raises `ValueError` (no matching device placed in an ICU stay for two days or more).
- [`tests/unit/codes/test_hai_codes_coverage.py`](../../../tests/unit/codes/test_hai_codes_coverage.py)
  — ICD / SNOMED coverage.
- [`tests/integration/test_hai_susceptibility_chain.py`](../../../tests/integration/test_hai_susceptibility_chain.py)
  — the susceptibility chain end-to-end.
- [`tests/integration/test_audit_hai_module.py`](../../../tests/integration/test_audit_hai_module.py)
  — AD-60 audit run integration.
- [`tests/integration/test_servicerequest_chain.py`](../../../tests/integration/test_servicerequest_chain.py),
  [`test_document_chain.py`](../../../tests/integration/test_document_chain.py)
  — cross-module emission.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
