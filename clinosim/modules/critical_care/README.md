# `clinosim.modules.critical_care` — organ support (oxygen course, ICU step-down, airway / shock / ICU escalation)

## Purpose

Owns the organ-support decisions of an inpatient stay: the supplemental-oxygen
course (on and off, titration, weaning, ventilation and non-invasive
ventilation), the step-down of an ICU stay to the ward, and the predicates that
say when a physiological state needs the airway secured, is in shock or needs
ICU care. They were spread over `clinosim/simulator/` and `daily_loop.py`; one
module now holds them. The
device module's removal rule reads the ICU predicate and the oxygen course from
here (Issue #4000). Only `oxygen_therapy.o2_for` draws, from the generator its
caller passes; everything else is RNG-free.

## Scope

- **In scope**:
  - `oxygen_course.py` — the oxygen state carried across the readings of a
    stay (`OxygenCourse`: on / off, device, flow, the ventilated and the NIV
    periods), its start, titration up and down (`observe`, `resolve`), weaning,
    the extubation and NIV weaning rules (`is_extubation_due`, `is_niv_wean_due`) and
    the flowmeter step (`round_oxygen_flow`, `device_for_flow`); rules in
    `reference_data/oxygen_course.yaml`.
  - `icu_step_down.py` — whether a hospital day had ICU-level support
    (`day_has_icu_support`) and the step-down day derived from that record
    (`step_down_day`); rules in `reference_data/icu_step_down.yaml`.
  - `escalation.py` — `is_airway_escalation_needed`, `is_in_shock` and
    `is_icu_escalation_needed`, pure functions of a `PhysiologicalState`, with their
    six constants in `_critical_care_thresholds.py`.
  - `oxygen_therapy.py` — the oxygen therapy of one room-air SpO2 reading: the
    target below which oxygen starts (`o2_target`), the per-reading dispatch of
    flow and device (`o2_for`) and the SpO2 recorded on a flow
    (`spo2_on_oxygen`), called by the vital-sign loop and the terminal course
    (moved from `simulator/vitals_pipeline.py`).
  - `_oxygen_therapy_thresholds.py` — the device-selection thresholds of the
    per-reading oxygen dispatcher (loaded from `reference_data/oxygen_therapy.yaml`,
    read by `oxygen_therapy.py`).
- **Out of scope**: vasoactive support and vasopressor initiation (they stay in
  `clinosim/simulator/`; `vasoactive_support.py` reads
  `is_vasoactive_infusion` from
  [`drug_safety`](../drug_safety/README.md)); the lactate course (it stays with the AKI response
  in [`renal`](../renal/README.md) until its own move); the physiological state
  and `perfusion_relative_to_baseline`
  ([`physiology`](../physiology/README.md)); the vital-sign loop that draws the
  readings (`simulator/vitals_pipeline.py`); the daily loop that calls these
  functions (`simulator/daily_loop.py`).

## Public API

`__init__.py` is empty; consumers import the non-underscore submodules:

```python
from clinosim.modules.critical_care.oxygen_course import (
    OxygenCourse,              # the oxygen state of a stay; .resolve(when, room_air_spo2, target, draw, spo2_on_oxygen) -> (on, flow, device, spo2)
    OxygenCourseRules,         # model of reference_data/oxygen_course.yaml
    VentilationRules,          # its ventilation block
    NivRules,                  # its non-invasive ventilation block
    load_oxygen_course_rules,       # () -> OxygenCourseRules (cached)
    round_oxygen_flow,         # (flow) -> the flow as set on a flowmeter, or None
    device_for_flow,           # (flow) -> "nasal_cannula" | "simple_mask" | "non-rebreather"
)
from clinosim.modules.critical_care.icu_step_down import (
    IcuStepDownRules,          # model of reference_data/icu_step_down.yaml
    load_icu_step_down_rules,       # () -> IcuStepDownRules (cached)
    day_has_icu_support,       # (*, physiology_needs_icu, ventilated, vasoactive_infusion, consciousness_levels, oxygen_flows_lpm, icu_complication) -> bool
    step_down_day,             # (transfer_day, support, actual_los, *, died) -> (day or None, basis)
)
from clinosim.modules.critical_care.escalation import (
    is_airway_escalation_needed,  # (state) -> bool — GCS <= 8 range or refractory hypoxemia
    is_in_shock,               # (state) -> bool — shock-level or distributive shock, relative to the chronic baseline
    is_icu_escalation_needed,     # (state) -> bool — airway, shock or a high-flow oxygen requirement
)
from clinosim.modules.critical_care.discharge_holds import (  # discharge criteria (Issue #4142); RNG-free
    is_on_ventilator_or_niv,      # (oxygen, day_start) -> bool — on the ventilator or NIV on or after day_start
    ventilation_blocks_release, ventilation_keeps_at_ceiling,  # (ventilated) -> bool; kept without a bound
    vasoactive_support_blocks_release,  # (on_support) -> bool
    vasoactive_support_keeps_at_ceiling,  # (on_support, los_ceiling, max_los, max_extension_days) -> bool
)
from clinosim.modules.critical_care.oxygen_therapy import (  # Issue #4188
    o2_target,                 # (disease_id) -> room-air SpO2 below which oxygen starts (88 for a COPD exacerbation, else 92)
    o2_for,                    # (spo2, disease_id, rng) -> (on, flow, device); one rng.uniform draw below the target
    spo2_on_oxygen,            # (room_air_spo2, flow, state, disease_id) -> SpO2 recorded on that flow
)
```

## Determinism

The module derives no seed and registers no seed offset. Only `oxygen_therapy.o2_for`
draws: one `rng.uniform` flow from the generator its caller passes (the stay's
stream in the vital-sign loop, the terminal-course sub-stream at a death) for a
reading below the target, none otherwise; the caller passes the result to
`OxygenCourse.resolve`. Everything else is RNG-free.

## Dependencies

- `clinosim.datafiles` — `load_data_yaml`.
- `clinosim.fired_counters` — `count` (the refactoring-proof counters).
- `clinosim.modules.physiology.engine` — `perfusion_relative_to_baseline`
  (`escalation.is_in_shock`).
- `clinosim.modules.observation.oxygenation` — `SPO2_HYPOXEMIA_TRIGGER`,
  `SPO2_SEVERE_HYPOXEMIA` (`oxygen_therapy.py`, Issue #4188).
- `clinosim.types.clinical` — `PhysiologicalState`.
- `pydantic` — the rules models (`extra="forbid"`, frozen).
- `clinosim.modules.disease.traits` — `traits_of` (`oxygen_therapy.py`, the `oxygen_target` trait, Issue #4500).

## Constants and configuration

- [`reference_data/oxygen_course.yaml`](reference_data/oxygen_course.yaml) — the
  weaning hysteresis, the flowmeter step, the titration steps and the
  ventilation and NIV blocks (Issues #3469, #3535, #3556, #3632, #3643, #3705).
- [`reference_data/icu_step_down.yaml`](reference_data/icu_step_down.yaml) — the
  minimum ICU days and the criteria of ICU-level support (Issue #3555).
- [`_critical_care_thresholds.py`](_critical_care_thresholds.py) — the six
  constants of the escalation predicates (`MIN_AIRWAY_CONSCIOUSNESS`,
  `MIN_AIRWAY_OXYGENATION`, `MAX_ICU_SHOCK_PERFUSION`,
  `ICU_DISTRIBUTIVE_SHOCK_INFLAMMATION`, `MAX_ICU_DISTRIBUTIVE_SHOCK_PERFUSION`,
  `ICU_HIGH_FLOW_OXYGENATION`), moved unchanged from
  `simulator/_daily_loop_thresholds.py`. `airway_escalation_hour` of `simulator/reference_data/daily_loop.yaml` (the hour at
  which the daily loop records an escalation) stays with the loop.
- [`reference_data/oxygen_therapy.yaml`](reference_data/oxygen_therapy.yaml) —
  flow ranges, device cut-offs and saturation targets of the per-reading oxygen
  dispatcher (Issue #5194), loaded by
  [`_oxygen_therapy_thresholds.py`](_oxygen_therapy_thresholds.py), which also
  holds the two coefficients of the saturation response.

## Directory contents

```
clinosim/modules/critical_care/
  __init__.py                       empty (import the submodules)
  oxygen_course.py                  the oxygen course of a stay, ventilation, NIV, flowmeter step
  icu_step_down.py                  ICU-level support per day and the step-down day
  escalation.py                     is_airway_escalation_needed, is_in_shock, is_icu_escalation_needed
  discharge_holds.py                the ventilation and vasoactive-support discharge criteria (Issue #4142)
  oxygen_therapy.py                 o2_target, o2_for, spo2_on_oxygen: the oxygen therapy of one reading (Issue #4188)
  _critical_care_thresholds.py      the six escalation constants
  _oxygen_therapy_thresholds.py     loader of oxygen_therapy.yaml + response coefficients
  reference_data/
    oxygen_course.yaml              weaning, titration, ventilation and NIV rules
    oxygen_therapy.yaml             device ladder, flow ranges and saturation targets
    icu_step_down.yaml              ICU-level support criteria and the step-down rule
  SPEC.md                           design reference (not runtime)
```

## Enricher wiring

Not applicable — the module is called imperatively by the simulator, not
registered with `register_builtin_enrichers`.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Inpatient daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | The airway and ICU predicates after each day's physiology, `is_in_shock` for the vasopressor decision, the oxygen course across readings, the extubation and NIV rules, and the ICU step-down record. |
| Discharge criteria | [`clinical_course/discharge_criteria.py`](../clinical_course/discharge_criteria.py) | The ventilation and vasoactive-support entries of `DISCHARGE_CRITERIA` (`discharge_holds.py`); the day loop computes the ventilation flag with `is_on_ventilator_or_niv` (Issue #4142). |
| Terminal course | [`clinical_course/terminal_course.py`](../clinical_course/terminal_course.py) | The oxygen course and `oxygen_therapy` of the final readings of a death. |
| Vitals pipeline | [`clinosim/simulator/vitals_pipeline.py`](../../simulator/vitals_pipeline.py) | The oxygen course per reading, `oxygen_therapy` per reading, and the ventilator and NIV rewrite. |
| Unknown-condition path | [`clinosim/simulator/unknown_condition.py`](../../simulator/unknown_condition.py) | An `OxygenCourse` across the stay's readings. |
| Device removal | [`clinosim/modules/device/device_removal.py`](../device/device_removal.py) | `is_icu_escalation_needed` and the ventilation and NIV rules. |

## Testing

```bash
pytest tests/unit/modules/critical_care -q
```

The tests of the module are in
[`tests/unit/modules/critical_care/`](../../../tests/unit/modules/critical_care/);
the command that runs every test of a module is in
[`tests/README.md`](../../../tests/README.md#run-the-tests-of-one-module).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
