# facility — Hospital Facility Definition and Operational State

## Purpose
Describe the simulated hospital and its time-varying operating state. The module has two parts: the hospital configuration (departments, wards, beds, equipment counts, staffing by shift, processing times), which is data in `clinosim/config/hospital_*.yaml` validated by `HospitalConfig`; and `HospitalState`, a deterministic queueing model that turns that configuration and the time of day into waiting times for lab, imaging and operating-room work. The institutional context for all clinical activity comes from here.

The file layout, the public API and the consumers are listed in [`README.md`](README.md).

## Inputs
- A hospital configuration file: the default `clinosim/config/hospital_operations.yaml`, or any file passed with `clinosim simulate --hospital-config PATH`. Both are validated at load with `HospitalConfig` (`hospital_config.py`).
- A timestamp, an order's resource (`lab`, `ct`, `mri`, `xray`, `ultrasound`, `or`) and its urgency (`stat` or routine), for the delay calculation.

## Outputs
- The configuration as a validated dict (`load_hospital_operations()` for the default file), read by the simulator, the staff roster generator, the outpatient department resolver and the FHIR facility output.
- `HospitalState.calculate_delay(...)`: a delay in minutes.

## Dependencies
- No other `clinosim.modules.*`. It uses `clinosim.datafiles.load_validated_yaml` and the named constants in `_hospital_state_thresholds.py`.

## Internal Design

```
modules/facility/
├── SPEC.md / SPEC.ja.md
├── README.md / README.ja.md
├── __init__.py                       ← empty
├── hospital_config.py                ← HospitalConfig (typed, validated model of the YAML)
├── hospital_state.py                 ← HospitalState, delay_cap_minutes(), load_hospital_operations()
└── _hospital_state_thresholds.py     ← named shift / queueing constants

clinosim/config/
├── hospital_small.yaml               ← hospital_scale: small
├── hospital_operations.yaml          ← hospital_scale: medium (the default)
└── hospital_large.yaml               ← hospital_scale: large
```

There is one country-agnostic file per scale. A country does not change the hospital; it changes only `recommended_population` in the medium file (a map of country to residents).

---

## Confirmed Specifications

### 1. Hospital configuration (`HospitalConfig`)

Every level rejects unknown keys. Required keys: `available_departments`, `department_rollup`, `wards`, `ward_capacity`, `resource_capacity`. All other keys are optional in the model (readers carry fallbacks), and the three shipped files set all of them.

| Key | Meaning |
|---|---|
| `hospital_scale` | `small` / `medium` / `large`; sizes the staff roster. Takes precedence over `SimulatorConfig.hospital_scale` |
| `recommended_population` | residents of the catchment area, an integer or a map of country code to integer with a `default`; the population size when `-p` is not given |
| `imaging.wado_base_url` | base web address written into the generated imaging Endpoint resources |
| `available_departments` | departments the hospital runs |
| `departments_without_physicians` | departments staffed without physicians of their own (allied health, radiology, health checkup) |
| `department_rollup` | map from a specialty the hospital does not run to the department that covers it |
| `wards` | department to list of ward ids; `ER`, `OPD` and `OPD-*` are outpatient areas without beds |
| `ward_capacity` | beds per inpatient ward |
| `resource_capacity` | units of `lab_analyzers`, `ct_scanners`, `mri_scanners`, `xray_rooms`, `ultrasound_rooms`, `operating_rooms`, and beds `ed_beds`, `inpatient_beds`, `perinatal_beds` |
| `staffing` | fraction of full staffing (0.0 to 1.0) per shift (`day`, `evening`, `night`: `hours`, `lab_staff`, `radiology_staff`, `nursing_staff`, `pharmacy_staff`, `or_staff`) and `weekend_modifier` |
| `daily_patterns` | named busy periods: `hours` window and/or `weekday`, plus `*_queue_delta`, `bed_occupancy_delta`, `ed_crowding_delta` |
| `base_processing_time` | minutes per order with no queue and full staff, keyed `<resource>` or `<resource>_stat` / `<resource>_routine` |
| `reporting_time` | minutes for a radiologist to report an imaging study (`stat`, `routine`) |
| `delay_limits` | per resource, `max_load_factor` and `max_delay_minutes.{stat,routine}` |
| `perinatal_wards` | the `maternity` and `nursery` wards the delivery pathway admits to |

Cross-field rules checked at load: every department in `wards` is in `available_departments`; the inpatient wards of `wards` (those that are not `ER`, `OPD`, `OPD-*`) are exactly the keys of `ward_capacity`; the `ward_capacity` values sum to `inpatient_beds + perinatal_beds`; each `perinatal_wards` ward has a capacity; every `department_rollup` target is in `available_departments`.

### 2. The three shipped hospitals

Beds are `inpatient_beds` plus `perinatal_beds` (maternity beds and nursery bassinets, counted apart from general-ward occupancy).

- small: 10 + 8 beds; 1 lab analyzer, 1 X-ray room, 1 ultrasound room, 1 operating room, no CT, no MRI; 3 ED beds; departments internal medicine, emergency medicine, primary care, obstetrics and gynecology, radiology, health checkup; one general ward plus the maternity ward and the nursery; `recommended_population` 12000.
- medium (default): 50 + 12 beds; 2 lab analyzers, 1 CT, no MRI, 2 X-ray rooms, 1 ultrasound room, 2 operating rooms; 8 ED beds; 14 departments (internal medicine, cardiology, gastroenterology, general surgery, orthopedics, emergency medicine, primary care, rehabilitation, nutrition, medical social work, oncology, obstetrics and gynecology, radiology, health checkup); six general wards plus the maternity ward and the nursery; `recommended_population` 40000 for US, 10000 for JP, `default` 40000.
- large: 200 + 36 beds; 5 lab analyzers, 2 CT, 1 MRI, 3 X-ray rooms, 2 ultrasound rooms, 4 operating rooms; 20 ED beds; 19 departments including pulmonology, neurology, nephrology, neurosurgery and psychiatry as departments of their own; eleven general wards plus the maternity ward and the nursery; `recommended_population` 50000.

The staffing fractions, processing times and `daily_patterns` also differ by file; the values are in the YAML with their comments.

### 3. Shift and weekend staffing (`HospitalState.update_for_time`)

The shift comes from the hour of the timestamp: day for `8 <= hour < 16`, evening for `hour >= 16`, night otherwise (`SHIFT_DAY_START_HOUR`, `SHIFT_DAY_END_HOUR_EXCLUSIVE`, `SHIFT_EVENING_START_HOUR`). The shift's `lab_staff`, `radiology_staff`, `nursing_staff`, `pharmacy_staff` and `or_staff` become the state's staff levels; a missing entry takes the fallback in `_hospital_state_thresholds.py` (lab 0.5, radiology 0.5, nursing 0.5, pharmacy 0.0, OR 0.1). On Saturday and Sunday (`weekday() >= 5`) the lab, radiology, pharmacy and OR levels are multiplied by `staffing.weekend_modifier` (fallback 0.6); nursing is not. The `hours` keys of the YAML shifts document the windows; the code uses the constants above.

### 4. Queue utilization

Each resource has a queue value in `[0, 0.95]` (`DELAY_QUEUE_UTILIZATION_FLOOR`, `DELAY_QUEUE_UTILIZATION_CEILING`), recomputed on every `update_for_time` as the resource's baseline (the dataclass default: lab 0.1, CT 0.1, MRI 0.1, X-ray 0.05, ultrasound 0.05, OR 0.1) plus the work in progress plus the `*_queue_delta` of every `daily_patterns` entry active at that time. A pattern is active when the hour is inside its `hours` window (`[start, end)`, wrapping past midnight when `end <= start`) and the weekday matches its `weekday`, when one is given. Deltas are recomputed, not accumulated, on each update.

`add_to_queue(resource, hospital_ops, until)` adds `1 / capacity` of work in progress, where capacity is the resource's entry in `resource_capacity` (fallback 5), until the completion time `until` (default: the routine base processing time from the state's timestamp). `update_for_time` releases the work whose completion time has passed; `release_from_queue` releases one unit at once.

`bed_occupancy` (default 0.7) and `ed_crowding` (default 0.3) are plain levels. The patterns' `bed_occupancy_delta` and `ed_crowding_delta` are swapped in and out on each update. In the cohort run the dispatcher moves `bed_occupancy` by `1 / inpatient_beds` per admission and discharge, and the value is written to the progress log; no delay uses either level.

### 5. Delay formula (`calculate_delay`)

For a resource and urgency:

1. `base` = `base_processing_time[<resource>_stat]` (stat) or `[<resource>_routine]` (otherwise), else `base_processing_time[<resource>]`, else the fallback of 20 (stat) / 45 (routine) minutes.
2. `utilization` = the resource's queue value clamped to `[0, 0.95]`; `congestion_factor = 1 / max(0.05, 1 - utilization)`, capped at 5.
3. `staff` = `radiology_staff` for CT, MRI, X-ray and ultrasound, `lab_staff` for lab, `or_staff` for OR; `staff_factor = 1 / max(0.1, staff)`, capped at 4.
4. For imaging only, `reporting` = `reporting_time.stat` or `.routine` (fallback 15 / 120 minutes) times `staff_factor`; it is 0 for other resources.
5. `delay = base * congestion_factor * staff_factor + reporting`. If `delay_limits.<resource>.max_load_factor` is set, the product `congestion_factor * staff_factor` is first capped at that value.
6. The delay is capped at `delay_limits.<resource>.max_delay_minutes.stat` or `.routine` when set (read by `delay_cap_minutes`), otherwise at 240 minutes (stat) / 720 minutes (routine).

The shipped files set `delay_limits` for `lab` only: `max_load_factor` 1.5, `max_delay_minutes` 60 (stat) / 120 (routine). The values are calibrated to published laboratory turnaround benchmarks cited in the YAML.

### 6. Consumers of the configuration

- The simulator (`simulator/engine.py`, `_setup.py`) loads the file, builds one `HospitalState` per run, picks the staff roster scale from `hospital_scale` and the population from `recommended_population`.
- The staff roster generator (`modules/staff/engine.py`) creates physicians per department and nurses per inpatient ward from `available_departments`, `wards` and `departments_without_physicians`.
- `simulator/hospital_ops.py` resolves a specialty to an available department (the department itself, else `department_rollup`, else internal medicine) and picks a ward from `wards`; `simulator/outpatient_dept.py` does the same for outpatient follow-up.
- Order result times (`modules/order/engine.py`) call `update_for_time`, `calculate_delay` and `add_to_queue`.
- The FHIR facility output (`modules/output/fhir_r4/encounters/facility.py`) emits an Organization and Locations from the departments, wards and capacities, and the imaging Endpoint uses `imaging.wado_base_url`.

## Not implemented

Earlier drafts of this specification described a larger facility model. None of the following exists in the code or the configuration:

- a `HospitalProfile` type built from per-country, per-scale template files with randomized ranges, and a `StaffRequirements` hint passed to the staff module (the hospital is the fixed YAML file, and the roster generator reads it directly);
- bed-range and catchment categories per scale, and per-department physician and bed tables other than those in the three YAML files;
- a diagnostic-equipment inventory with throughput per unit, scheduled maintenance and unscheduled downtime; only the unit counts in `resource_capacity` exist;
- laboratory capacity by scale (in-house versus outsourced menus, batch schedules, blood bank, microbiology and pathology turnaround); the laboratory is one resource with the delay formula above;
- bedside and point-of-care device streams (`DeviceReading`, `DEVICE_ARTIFACT_RATES`, a device-versus-manual data-origin rule); the ICU devices the simulator places are those of [`device`](../device/README.md);
- bed allocation by overflow department, hallway beds, admission delay and isolation beds, and occupancy targets per unit type;
- an outpatient clinic schedule per country and weekday inside this module (clinic closing days are in the locale `clinic_calendar.yaml`).

## Design Notes
- The hospital scale and the shipped files are the main lever on the data: the same disease produces different waiting times, departments and staff at a 10-bed hospital and at a 200-bed one.
- The queueing model has no random draws: for the same sequence of calls it returns the same values. The order module adds its own jitter on top of the delay.
- Every scalar of the model is a named constant in `_hospital_state_thresholds.py`, so the formula above can be traced to a value.
