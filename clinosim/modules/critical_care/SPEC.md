# critical_care — Organ Support

## Purpose
Decide the organ-support state of an inpatient stay: whether the patient is on supplemental oxygen, on the ventilator or on non-invasive ventilation and when each ends, when the ICU stay steps down to the ward, and whether a physiological state needs the airway secured, is in shock or needs ICU care. The module owns these decisions and their reference data. Vasoactive support and the lactate course are not here yet.

## Inputs
- A `PhysiologicalState` (the escalation predicates).
- The readings of a stay in time order: the room-air SpO2, the SpO2 target, the dispatcher's draw (on, flow, device) and a function that gives the SpO2 on a flow (the oxygen course).
- Per hospital day: whether the end-of-day physiology needs ICU care, whether the patient was ventilated, whether a vasoactive infusion ran, the consciousness levels and oxygen flows recorded, and whether an ICU-sending complication began (the step-down record).

## Outputs
- The oxygen state of a reading (on, flow, device, recorded SpO2) and the ventilated and NIV periods of the stay.
- The extubation and NIV weaning decisions of an end-of-day state.
- Whether a day had ICU-level support and the step-down day of a stay with its basis.
- No random draw and nothing written to CIF directly.

## Dependencies
- `physiology.engine` (`perfusion_relative_to_baseline`), `observation.oxygenation` (`SPO2_HYPOXEMIA_TRIGGER`, `SPO2_SEVERE_HYPOXEMIA`), `disease.traits` (`traits_of`), `datafiles`, `types.clinical`, `fired_counters`.

## Confirmed Specifications

### Oxygen course (`oxygen_course.py`)
- Oxygen is a state of the stay, not a per-reading flag: it starts at the first reading whose room-air SpO2 is below the target (the draw of that reading gives the device and the flow), is raised by one `up_step_lpm` per reading while the SpO2 on oxygen is below the target, is lowered one `down_step_lpm` while the SpO2 on oxygen stays above the target plus `down_margin_spo2`, and stops once the room-air SpO2 has stayed at or above the target plus `wean_margin_spo2` for `wean_hours` over at least `wean_min_readings` readings. Recorded flows are rounded to `flow_step_lpm` after the SpO2 is computed from the unrounded flow.
- While ventilated the device is the ventilator, with no flow, and the SpO2 is raised as by the ventilation's equivalent flow; the same holds for NIV with its own device and flow. Intubation during NIV ends the NIV. Extubation and NIV weaning are decided on the end-of-day state: the oxygenation and consciousness impairment must stay below their limits for the consecutive days of the rule, after the minimum days, and the maximum days (or the end of the stay) force the end. After extubation or NIV the oxygen continues on the stated post device and flow and is weaned by the usual rule.
- Every value and its source status are in `reference_data/oxygen_course.yaml`.

### ICU step-down (`icu_step_down.py`)
- A hospital day has ICU-level support when the end-of-day physiology needs ICU care, the patient was ventilated, a vasoactive infusion ran, a recorded consciousness level is outside the ward levels, a recorded oxygen flow reaches the ICU minimum, or an ICU-sending complication began that day.
- The step-down day is the first day after the transfer, at least `min_icu_days` after it, from which no support is recorded for the rest of the stay and which is before the discharge day; a survivor whose criteria are not met by then steps down on the day before the discharge day; a death, a negative transfer day or a too-short stay has none. Values: `reference_data/icu_step_down.yaml`.

### Escalation predicates (`escalation.py`)
- The airway is secured when the consciousness impairment or the oxygenation impairment reaches its constant. Shock is a perfusion, taken as the drop below the patient's chronic baseline, under the shock constant, or an inflammation level at or above the distributive constant with a perfusion under its own maximum. ICU care is needed for the airway, for shock or when the oxygenation impairment reaches the high-flow constant. The six constants are in `_critical_care_thresholds.py` and were moved unchanged.

### Discharge holds (`discharge_holds.py`)
- Two named discharge criteria of `clinical_course.discharge_criteria` (Issue #4142). Ventilation: no early release on a hospital day the patient was on the ventilator or on NIV (`is_on_ventilator_or_niv` over the stay's `OxygenCourse`), and kept at the stay ceiling without a bound of its own. Vasoactive support: no early release on or within the observation days after an infusion, and kept at the ceiling while `los_ceiling < max_los + max_extension_days` (never without a `max_los`); whether an infusion ran is computed by the caller (`simulator/vasoactive_support.py`), and `max_extension_days` is passed in. The functions are side-effect free and draw nothing.

### Not in this module
Vasoactive support and vasopressor initiation (they need the hold chain of the MAR, whose home is `drug_safety`) and the lactate course (it stays with the AKI response until its own move).
