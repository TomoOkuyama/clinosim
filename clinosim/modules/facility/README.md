# `clinosim.modules.facility` — hospital operational-state model

## Purpose

Models the time-varying operational state of a single hospital —
resource-queue utilisation (lab, CT, MRI, X-ray, ultrasound, OR),
bed occupancy, ED crowding, and shift-based staff levels — and
computes queueing-theory delays that downstream lab / imaging / OR
orders use to schedule realistic result times. Also owns the loader
for the default hospital-operations YAML.

## Scope

- **In scope**: `HospitalState` dataclass (per-resource queue floats
  in `[0, 1]`, per-role staff floats), `update_for_time(dt,
  hospital_ops)` (shift dispatch by hour + weekday, weekend modifier,
  named daily-pattern deltas from YAML), `calculate_delay(resource,
  urgency, hospital_ops)` (M/M/1-style base × congestion_factor ×
  staff_factor + reporting time, with hard caps at
  `DELAY_MAX_DELAY_ROUTINE_MINUTES` / `DELAY_MAX_DELAY_STAT_MINUTES`, or the
  resource's calibrated `delay_limits` from the hospital YAML),
  `add_to_queue` / `release_from_queue` (per-order utilisation
  bookkeeping), `load_hospital_operations()` YAML loader for the
  default config.
- **Out of scope**: staff *identities* / rostering
  ([`clinosim.modules.staff`](../staff/README.md)), cross-hospital /
  regional organisation
  ([`clinosim.modules.healthcare_system`](../healthcare_system/README.md)),
  device inventory
  ([`clinosim.modules.device`](../device/README.md)), FHIR
  `Organization` / `Location` serialisation
  ([`clinosim.modules.output`](../output/README.md)), department /
  ward definitions (data-only YAML under
  [`clinosim/config/hospital_operations.yaml`](../../config/hospital_operations.yaml)).

## Public API

`__init__.py` is empty; consumers import the symbols directly
from `hospital_state`:

```python
from clinosim.modules.facility.hospital_state import (
    HospitalState,               # dataclass — queue / occupancy / staff / helpers
    load_hospital_operations,    # () -> dict (cached load of clinosim/config/hospital_operations.yaml)
    delay_cap_minutes,               # (resource, urgency, hospital_ops) -> delay_limits.<resource>.max_delay_minutes.<stat|routine>, None when unset (Issue #4082)
)
```

`HospitalState` methods:

| Method | Contract |
|---|---|
| `update_for_time(dt, hospital_ops)` | Sets shift-based staffing (`day` / `evening` / `night`), applies weekend modifier to lab / radiology / pharmacy / OR staff (nursing is unscaled) when `weekday >= MIN_WEEKEND_WEEKDAY`, releases the work whose completion time has passed, and recomputes every queue as baseline + work in progress + the `daily_patterns.*` deltas active at `dt` (the deltas no longer accumulate across calls, #2196). |
| `calculate_delay(resource, urgency, hospital_ops)` | Returns delay in minutes for the given resource + urgency using `base × (1 / (1 - utilization)) × (1 / staff) + reporting_time × (1 / staff)`, with congestion + staff factors clamped by `DELAY_CONGESTION_CAP` + `DELAY_STAFF_CAP`, and the whole answer capped by `DELAY_MAX_DELAY_{STAT,ROUTINE}_MIN`; a resource with `delay_limits` in the YAML caps congestion × staff at `max_load_factor` and the delay at `max_delay_minutes.{stat,routine}` instead (Issue #3287). |
| `add_to_queue(resource, hospital_ops, until=None)` | Adds `1/capacity` of work in progress on the resource until `until` (default: the resource's routine base processing time from the state timestamp). `calculate_result_time_from_state` passes the result time, so each order occupies the resource until its result is out (#2196). |
| `release_from_queue(resource, hospital_ops)` | Releases `1/capacity` of work immediately. |

## Determinism

Not applicable — `HospitalState` is a deterministic
resource-contention model. It uses no `np.random.Generator`,
`derive_sub_seed`, or `ENRICHER_SEED_OFFSETS` entry. `calculate_delay`
is a pure function of `(state, resource, urgency, hospital_ops)`;
`add_to_queue` / `release_from_queue` mutate `HospitalState`
deterministically. Byte-identity at a pinned seed is guaranteed as
long as call ordering is preserved (see `_hospital_state_thresholds.py`
docstring for the byte-diff contract).

## Dependencies

- `clinosim.modules.facility._hospital_state_thresholds` — every
  clamp, cap, fallback, and shift-boundary constant.
- `clinosim.datafiles.load_validated_yaml` — reads and validates the default hospital-operations file with `HospitalConfig` (`hospital_config.py`).
- **`_UNSET_DATETIME = datetime(1970, 1, 1)`** — sentinel default for
  `HospitalState.state_datetime` (see `clinosim/types/clinical.py` for the
  determinism-chain rationale, 2026-07-04).
- No dependency on any other `clinosim.modules.*`.

## Constants and configuration

- Threshold table: [`_hospital_state_thresholds.py`](_hospital_state_thresholds.py)
  — every scalar the state model uses, lifted from inline literals
  per policy §5. Two clusters:
  - **Shift and schedule**: `SHIFT_DAY_START_HOUR`,
    `SHIFT_DAY_END_HOUR_EXCLUSIVE`, `SHIFT_EVENING_START_HOUR`,
    `MIN_WEEKEND_WEEKDAY`, `FALLBACK_WEEKEND_MODIFIER`, plus
    per-role staff fallbacks (`FALLBACK_{LAB,RADIOLOGY,NURSING,PHARMACY,OR}_STAFF`).
  - **Queueing / delay**: `DELAY_MAX_DELAY_ROUTINE_MINUTES`,
    `DELAY_MAX_DELAY_STAT_MINUTES`, `DELAY_CONGESTION_CAP`,
    `DELAY_CONGESTION_UTILIZATION_FLOOR`,
    `DELAY_QUEUE_UTILIZATION_CEILING`,
    `DELAY_QUEUE_UTILIZATION_FLOOR`, `DELAY_STAFF_CAP`,
    `DELAY_STAFF_FLOOR`, plus YAML fallbacks
    (`FALLBACK_BASE_{STAT,ROUTINE}_MIN`,
    `FALLBACK_REPORTING_{STAT,ROUTINE}_MIN`,
    `FALLBACK_QUEUE_UTILIZATION`, `FALLBACK_RESOURCE_CAPACITY`).
- Runtime YAML: [`clinosim/config/hospital_operations.yaml`](../../config/hospital_operations.yaml)
  (or the size variants `hospital_small.yaml` /
  `hospital_large.yaml` loaded via the CLI
  `--hospital-config PATH` argument). Sections consumed:
  - `staffing.{day, evening, night}.*` — per-shift staff levels;
    `weekend_modifier` for Sat / Sun scaling.
  - `daily_patterns.<name>` — `hours: [start, end]` (wrap-safe),
    optional `weekday`, and any of `lab_queue_delta`, `ct_queue_delta`,
    `mri_queue_delta`, `xray_queue_delta`, `ultrasound_queue_delta`,
    `or_queue_delta`, `bed_occupancy_delta`, `ed_crowding_delta`, each
    applied only while the pattern is active (an occupancy-level delta is
    swapped out on the next update rather than stacked on top of the
    dispatcher's own bed bookkeeping).
  - `base_processing_time.<resource>[_stat|_routine]` — base minutes
    per order (falls back to `FALLBACK_BASE_{STAT,ROUTINE}_MIN`).
  - `reporting_time.{stat, routine}` — imaging reporting minutes.
  - `delay_limits.<resource>` — optional calibrated turnaround limits
    (Issue #3287): `max_load_factor` caps congestion_factor ×
    staff_factor, `max_delay_minutes.{stat, routine}` replaces the generic
    delay caps. The shipped configs set it for `lab` from CAP Q-Probes
    turnaround benchmarks (cited in the YAML); imaging has none.
  - `resource_capacity.{lab_analyzers, ct_scanners, mri_scanners,
    xray_rooms, ultrasound_rooms, operating_rooms}` — capacity
    integers used by `add_to_queue` / `release_from_queue`.
- `load_hospital_operations()` is `@lru_cache(maxsize=1)`; the
  returned dict is treated as read-only. The CLI's custom
  `--hospital-config PATH` path loads a fresh dict directly and is
  intentionally unaffected by this cache.

## Directory contents

```
clinosim/modules/facility/
  __init__.py                     empty
  hospital_state.py               HospitalState + load_hospital_operations
  hospital_config.py              HospitalConfig: typed, validated model of config/hospital_*.yaml
  _hospital_state_thresholds.py   named threshold constants (shift + queueing)
  SPEC.md / SPEC.ja.md            specification (config schema, state model, delay formula)
```

The module has **no `engine.py`, no `enricher.py`, no `audit.py`, no
`reference_data/`**.

## Enricher wiring

Not applicable — this module is a data model + loader, not an
enricher. It is not registered with `register_builtin_enrichers` and
has no seed offset in `ENRICHER_SEED_OFFSETS`. The simulator boot
path constructs a `HospitalState` once and passes it (and the
`hospital_ops` dict) to every clinical event that needs a delay
computed.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Simulator boot | [`clinosim/simulator/_setup.py`](../../simulator/_setup.py) (`_load_hospital_ops`) + [`clinosim/simulator/engine.py`](../../simulator/engine.py) | `_load_hospital_ops` loads `hospital_ops` (either from `--hospital-config PATH` or from `load_hospital_operations()`) and validates it with `HospitalConfig`; `engine.py` constructs one per-run `HospitalState`. |
| Order-result timing | [`clinosim/modules/order/engine.py`](../order/engine.py) (`calculate_result_time_from_state`) | Calls `update_for_time`, `calculate_delay` and `add_to_queue` to timestamp lab / imaging / OR results. Called by `simulator/lab_pipeline.py` + `simulator/unknown_condition.py`. |
| Lab result-time cap | [`clinosim/modules/order/engine.py`](../order/engine.py) (`lab_turnaround_cap_minutes`, `calculate_result_time_from_state`) | Reads `delay_cap_minutes` for the lab cap of both timing models, and `load_hospital_operations()` when no hospital configuration is given (forced scenarios, unknown-condition admissions; Issue #4082). |
| Event dispatch | [`clinosim/simulator/_dispatch.py`](../../simulator/_dispatch.py) | Calls `update_for_time` at each dispatched event time. |
| Order queue-replay test | [`tests/unit/modules/order/test_order_queue_replay.py`](../../../tests/unit/modules/order/test_order_queue_replay.py) | Loads `HospitalState` + `load_hospital_operations()` to replay queue add / release semantics. |
| Wall-clock sentinel test | [`tests/unit/types/test_wallclock_sentinel_defaults.py`](../../../tests/unit/types/test_wallclock_sentinel_defaults.py) | Asserts the `_UNSET_DATETIME` sentinel default. |

## Testing

```bash
pytest tests/unit -k "facility or hospital_state or order_queue_replay" -q
```

Individual files:

- [`tests/unit/output/test_facility_ecs_organization.py`](../../../tests/unit/output/test_facility_ecs_organization.py)
  — JP-CLINS unified `hospital-main` Organization (JP_Organization +
  JP_Organization_eCS profiles on one resource, Issue #746). Anchors
  the FHIR Organization emission that reads the facility identity.
- [`tests/unit/modules/order/test_order_queue_replay.py`](../../../tests/unit/modules/order/test_order_queue_replay.py)
  — queue add / release invariants.
- [`tests/unit/types/test_wallclock_sentinel_defaults.py`](../../../tests/unit/types/test_wallclock_sentinel_defaults.py)
  — sentinel-default behaviour for `HospitalState.state_datetime`.

Coverage gap: `calculate_delay` and `update_for_time` have no direct
unit test today; they are exercised transitively via the DES engine
tests. A focused test for the delay formula (base × congestion ×
staff + reporting; caps; per-resource capacity dispatch) would be a
low-cost follow-up.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
