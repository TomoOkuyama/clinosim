# clinical_course — Clinical Course Engine

## Purpose
Determine the trajectory of a patient's clinical course by selecting a course archetype and driving physiological state variable changes over time (via the physiology module). Handles both the primary disease trajectory and complication cascades.

## Inputs
- `PatientProfile`: Individual-difference parameters (treatment sensitivity, reserves)
- `DiseaseEvent`: Disease type, severity
- `DiseaseProtocol`: Expected course patterns and trigger conditions
- `DiagnosticDecision`: Current working diagnosis (may change over time)
- `TreatmentPlan`: Active treatments and their expected effects
- `HealthcareSystemConfig`: Discharge criteria, LOS targets

## Outputs
- `StateChangeDirective`: Instructions to the physiology module for state variable updates at each time step
- `ClinicalEvent`: Discrete events (fever resolution, complication onset, ICU transfer, discharge)
- `CourseArchetype`: Selected archetype for the patient's trajectory

## Dependencies
- `patient` (individual-difference parameters)
- `disease` (course pattern definitions)
- `diagnosis` (current working diagnosis)
- `treatment` (active treatment effects)
- `physiology` (reads current state, writes state changes)
- `healthcare_system` (discharge criteria)
- `order` (stop markers and the continuous-infusion test read by the complication action decisions, Issue #4145)

## Complication vocabulary (Issue #3991)

`complications.py` (the event schema: `build_complication`, `normalize_complication`, `complication_names`), `complication_dx.py` (the coded diagnosis of a complication, table `reference_data/complication_diagnosis_codes.yaml`) and `delirium.py` (delirium derived from the recorded AVPU course, rule `reference_data/delirium_derivation.yaml`) live here because document, output, observation and the validator read them and a domain module must not import `clinosim.simulator`. None draws from an RNG. The sustained holds (Issue #4188) and the action handlers (Issue #4183) of complications followed in their own moves.

## Complication action decisions (Issue #4145)

`complication_actions.py` holds the pure decisions of the `actions` a complication declares (the canonical spelling of an action, the regimen of an antibiotic, airway, treatment or stop action, the renal and label dose rules, the discharge continuation of a started drug, the withhold note entry) and the models of their table `reference_data/complication_actions.yaml`. It was moved from `clinosim/simulator/` unchanged; it draws from no RNG and imports no simulator code. The handlers that act on these decisions (order placement through the drug-safety gate, MAR charting, ICU transfer, airway and oxygen support) stay in `clinosim/simulator/daily_loop.py` until the handler registry moves them here.

The label dose rule (`dose_reductions`, Issue #3896) is one rule for every path of a patient (Issue #4252): the complication treatment and its discharge continuation apply `reduced_dose`, and the in-stay agent of a stroke's antithrombotic plan (the simulator's `_apply_antithrombotic_plan`) is built with `with_reduced_dose`, which returns the entry with the reduced dose and without its authored `dose_text` (the text of the base dose). A reduced dose carries no authored text of its own; it is rendered from the dose string like any other dose.

A rule may count criteria (Issue #4251): `at_least_of` (`CountedCriteria`) gives the reduced dose when at least `at_least` of an age limit (completed years at admission), a body-weight limit (the charted weight) and a serum creatinine limit (the latest creatinine resulted by the decision time, read from the results the caller passes) are met; an unknown value meets none. `protocols` limits a rule to the entries of the protocols of the label's indication, so the US apixaban rule of nonvalvular atrial fibrillation (2.5 mg twice daily with two of age 80 or more, 60 kg or less, creatinine 1.5 mg/dL or more) applies to the atrial fibrillation and stroke protocols and not to the treatment of a venous thromboembolism. The discharge prescription passes the stay's protocol and results; the antithrombotic plan passes the stay's protocol, results and the order time.

A rule's indication may also be a chronic diagnosis (Issue #4303): `chronic_conditions` (ICD-10 categories) extends the `protocols` scope to a continued home medication of a patient who carries one of them, so a home apixaban of a patient with atrial fibrillation (I48) is dosed by the counted criteria in an admission of any protocol. `reduced_home_dose` is the one call of both home-medication paths (the in-hospital order and the chronic continuation at discharge): it passes the stay's protocol and the patient's chronic condition codes, reads the creatinine resulted by the decision time and otherwise the patient's usual creatinine (`home_creatinine`), and applies the rule's dose only when it is below the home dose. Edoxaban's weight and interaction reduction, which has no scope, applies to a home edoxaban the same way.

## Confirmed Specifications

### Clinical course archetypes

| Archetype | Probability | Description |
|---|---|---|
| `smooth_recovery` | 55% | Steady improvement |
| `dip_then_recovery` | 20% | Temporary worsening then improvement (nadir around Day 2) |
| `plateau_then_recovery` | 10% | Plateau phase then improvement |
| `treatment_resistant` | 8% | No response to initial treatment; change required |
| `gradual_deterioration` | 5% | Slow worsening → ICU transfer |
| `sudden_deterioration` | 2% | Sudden critical worsening |

### Unknown-change generation strategy (priority order)

```
Priority 1: Can it be explained by known pathophysiology?
  → YES: Generate via Layer 1–2 rules

Priority 2: Can it be explained by individual-difference parameters?
  → YES: Adjust via PatientPhysiologicalProfile

Priority 3: Does it match a known clinical pattern (archetype)?
  → YES: Select from archetypes

Priority 4: Purely "unknown" change
  → Constrained stochastic generation (rate limits, mutual exclusion)
    + assign an "explainable anomaly" pattern
```

## Open Questions
- [ ] Treatment effect probability model: binary (effective/ineffective) or continuous improvement curve? (global open #3)
- [ ] Discharge/transfer/death outcome model details (global open #8)
- [ ] How archetype selection interacts with individual-difference parameters

## Design Notes

> **Implementation status.** There is no single `evaluate()` entry
> point and no `interpolate_state_trajectory()`. The daily loop
> (`clinosim/simulator/daily_loop.py`) calls `get_daily_directive`
> (which interpolates the YAML `trajectory` with the private
> `_interpolate`), `compute_diagnosis_effectiveness` /
> `apply_diagnosis_modifier`, `natural_recovery_directive` and
> `evaluate_complications` separately; `trigger_orders` are not
> evaluated by this module. See [`README.md`](README.md).

### Call timing (from encounter module)
- `evaluate()`: Called during daily morning rounds. Takes current `PhysiologicalState` + `TreatmentPlan` + `DifferentialDiagnosis` and produces `StateChangeDirective` for the next 24 hours.
- The archetype determines the trajectory shape; the individual-difference parameters (from patient module) modulate the amplitude and timing.
- The encounter module checks the resulting state against discharge criteria and deterioration thresholds to decide the next encounter state (continue treatment / discharge planning / ICU transfer).

### Input from disease module
- Disease protocol YAML defines `course_archetypes` with `state_trajectory` (day-by-day deltas for each state variable)
- `archetype_modifiers` adjust selection probabilities based on patient profile (immune_reactivity, age, treatment_sensitivity)
- The clinical_course module uses `interpolate_state_trajectory()` (defined in disease SPEC) to compute state deltas between key days
- `trigger_orders` conditions are evaluated by clinical_course during `evaluate()`: if a trigger fires (e.g., "Day 3, inflammation still high"), clinical_course informs encounter, which then places the trigger's orders
- Treatment change events (from treatment module) can alter the trajectory: if antibiotic is escalated, the archetype may shift from "treatment_resistant" path to a "recovery" path from that point forward

### Open question resolved
- Treatment effect model: **continuous**, not binary. The disease protocol's `state_trajectory` defines continuous daily deltas, modulated by `treatment_sensitivity`. This is the answer to global open #3.

## Treatment response of deteriorating courses (Issue #3838)

A `gradual_deterioration` or `treatment_resistant` trajectory is authored for its first days; its last value used to be held for ever, so an open-ended rising tail kept the inflammation, and with it the temperature, high for weeks. `reference_data/treatment_response.yaml` names the turn: from the last treatment change of the archetype (`treatment_modifications`; for an archetype without any, its last authored trajectory day) plus `response_delay_days`, the inflammation delta is at most `resolution_inflammation_delta` per day (an authored recovery that is faster is kept). Before that day the course deteriorates as authored. The inflammation a complication adds (`state_impact.inflammation_level`) is held in full for the same delay and then released at the same rate (`sustained_complication.py`), so it does not outlast its treatment.

## Course speed per disease and severity (Issue #3931)

The `course_archetypes` trajectories and the daily natural recovery were authored on the Japanese stay length (`target_los.japan`), which includes days a recovered patient is kept for the practice. A patient becomes clinically stable around the US target length of stay (US practice discharges at stability), so `reference_data/course_time_scale.yaml` holds, per disease and severity, how many times faster than authored the course runs: `target_los.japan mean / target_los.us mean`, bounded by `min_scale` / `max_scale`. The scale is the same in every country (a test keeps the table equal to that ratio). `course_time_scale(disease_id, severity)` returns it (1.0 when absent); `get_daily_directive` reads the trajectory at `day * scale` and multiplies each delta by the scale, `natural_recovery_directive` multiplies the inflammation, volume and symptom-axis recovery by it, so the total change of the course is kept and only its duration shortens; the marrow recovery of the anemia axis is not scaled. Order of magnitude: Halm et al., JAMA 1998;279:1452-7, median time to clinical stability of community-acquired pneumonia 3 days (most lenient definition) to 7 days (most conservative).

Country practice is separate: `locale/<cc>/care_practice.yaml` `hold_stable_patient_to_sampled_target` (Japan true) keeps a clinically stable patient until the stay's sampled target length; the discharge gates (fever, perfusion, vasoactive wean, renal) hold an unstable patient in both countries.

## Complication blocks of a disease protocol (Issue #4138)

Each block of a disease YAML's `complications:` list is checked at protocol load by `complication_entry.ComplicationEntry` through `validate_complication_entries(disease_id, entries, source=...)`, called by `load_disease_protocol` before the risk-factor vocabulary check. The model has `extra="forbid"` and strict types at every depth (`detection`, each `risk_factors` entry, each `sustained_state` entry, the `cascade` names); a block key written as `null` is rejected, because the engine falls back to its defaults (`COMPLICATION_ONSET_RANGE_DEFAULT` and its siblings) only for an absent key. An error names the file, the block (index and name) and the key path. Validation only: the protocol's `complications` stay the dicts as written, in their key order (the order of `state_impact` and `risk_factors` is the order of the RNG draws and of the probability products), and no default is added; a guard test compares the serialized lists with the YAML for every protocol.
## Discharge criteria (Issue #4142)
`discharge_criteria.py` lists, in `DISCHARGE_CRITERIA`, the named reasons that block an inpatient's early release or keep the patient at the stay ceiling (design `docs/superpowers/specs/2026-11-28-modular-hooks-design.md` section 4.3, ADR AD-72): ventilation or NIV and vasoactive support (`critical_care/discharge_holds.py`), an uncontrolled ventricular rate (`observation/ventricular_rate.py`) and unresolved AKI, fever, metabolic findings or recent dialysis (`renal/aki_response.py`). Each `DischargeCriterion(name, blocks_release, keeps_at_ceiling)` reads only the `DischargeInputs` the day loop builds once per hospital day. The loop releases a patient early only when no criterion blocks release and the state-based gate (`simulator/discharge_gate.py::_check_discharge_ready`) is met, and keeps a patient one more day at the ceiling when the gate's own state check (`extend_stay_for_symptoms`) or any criterion keeps them; the criteria are evaluated in list order and the first that keeps ends the evaluation, so the findings criterion, whose cap counts an `aki.discharge_extension.*` fired counter, is last. The criteria change no state and draw nothing. The unknown-condition admission (`simulator/unknown_condition.py`) has its own discharge logic and does not read the list.
## Complication action handlers (Issue #4183)
`complication_handlers/` is the registry of the actions a triggered complication runs on an inpatient day (design `docs/superpowers/specs/2026-11-28-modular-hooks-design.md` section 4.2, ADR AD-72). The day loop (`simulator/daily_loop.py::_apply_complications`) applies, per triggered complication, the state impact, the sustained holds, the complication record and the lowered consciousness, and then calls `run_complication_handlers(event, ctx)` (the antibiotic, kind 10, and the treatment or stop, kind 20, are handlers since Issues #4182 and #4185, see below), which runs every `ComplicationActionHandler(kind, order, applies, run)` of `COMPLICATION_ACTION_HANDLERS` whose `applies(entry)` is true, in `order`: non-invasive ventilation 30 (the NIV start action of `critical_care/reference_data/oxygen_course.yaml`; `ctx.start_oxygen_support("niv", onset)`), airway 40 (an executed airway action of `complication_actions.yaml`; secures the airway at the onset when the patient is not intubated and has not declined intubation, `complication.airway.secured`), ICU transfer 50 (the `icu_transfer` action, or an airway action of a patient who is intubated, also by the airway handler of the same complication; `ctx.trigger_icu(day)`, the first trigger day is the transfer day, `complication.icu_transfer`) and AKI drug cancellation 60 (`acute_kidney_injury`: every placed metformin medication order becomes `CANCELLED`, `complication.aki.metformin_cancelled`; literal until a behavior-changing issue declares it in YAML). `event` is a `ComplicationActionEvent(entry, onset, day)`, where `entry` is the protocol's plain dict. Handlers act on the stay only through `ComplicationActionContext` (a `Protocol`: the live `orders`, `intubated`, `airway_escalation_allowed()`, `start_oxygen_support(kind, at)`, `secure_airway(at)`, `trigger_icu(day)`), which the simulator implements over the stay (`daily_loop.py::_StayComplicationActions`); no handler imports the simulator. The four handlers draw nothing; a kind that draws seeds its own generator with `complication_action_seed(kind, encounter_id, day, complication)` (`seeding.text_seed` of `complication-action:{kind}:...`) and never reads the stay's RNG.
## Complication antibiotic handler (Issue #4182)
The empirical antibiotic of an infectious complication (Issue #3543) is handler 10 of `complication_handlers/` (`antibiotic.py`, `ANTIBIOTIC`), applying to a complication that declares an executed antibiotic action (`complication_actions.yaml` `antibiotic_actions`). For each such action, in declared order without repeats, it resolves the regimen protocol (`regimen_protocol_id`) and does nothing when none is named; it counts `stop_marker.complication_antibiotic.accepted_filter`, takes the running medication names once (`ctx.running_medication_names()`), and for the blocks `first_line` then `alternative_penicillin_allergy` takes the block's one empirical antibiotic for `ctx.country` (`first_line_antibiotics`), returns when that drug already runs (`ctx.running(drug)`), builds its orders with `order.engine.protocol_medication_orders` (order id `ORD-{encounter}-COMPABX-D{day}-{complication token}-{index}`, written at `order_hour` of the onset day, `complication.label.treatment_order` per order) and passes them through the stay's drug-safety gate (`ctx.gate_medication_orders(orders, at, accepted)`: the home medications, then the running ones); the first block whose gate accepts an order wins. The accepted orders get their renal dose decided as they are placed (`ctx.decide_renal_doses(orders)`, Issue #4179: from the creatinine resulted by the first dose, else the home creatinine), are appended to `ctx.orders` (`complication.antibiotic.ordered`) and charted for the rest of the day by `ctx.chart(orders, complication_antibiotic_seed(encounter_id, day, complication))`, as placed. The antibiotic (10) precedes the treatment step (20, `TREATMENT_ORDER`) in the registry's order.
## Complication stop markers and withholds (Issue #4184)
The half of the treatment / stop step (kind 20, `TREATMENT_ORDER`) that orders nothing lives in `complication_handlers/stop_orders.py` and acts on the stay through `ComplicationActionContext`. `complication_stop_orders(ctx, day, complication, action, onset)` returns the `DISCONTINUE` markers of the stop action `action` (`complication_actions.yaml` `stop_actions`): it counts `stop_marker.complication_stop_orders.marker_skipped` when a stop marker is among `ctx.orders`; walks the medication orders that are not stop markers, skips one whose stated `duration_days` is over at `order_hour` of the onset day, and keeps, once per drug, every drug of the action's `classes` and not of its `spared_classes` that still runs (`ctx.still_running(drug)`: no later `DISCONTINUE` marker of it); with `planned_prophylaxis` and `ctx.dvt_prophylaxis_planned` it adds the country's VTE prophylaxis drug (`prophylaxis.engine.dvt_regimen`) unless already kept; the intent is the action's `intent`, or `<intent>_no_replacement` when the action names a `replacement_block` that `ctx.protocol_drugs` lacks. Each marker is built through `order.stop_marker.stop_marker_order` (the id of `encounter, day, index, drug` with the complication-hold marker, the name `DISCONTINUE: <name>`), urgent, placed, at `order_hour` of the onset day, with the typed stop event (Issue #4180): `stops_order_id` the running order of the drug among `ctx.orders` (`order.medication_course.running_order`; empty for the planned prophylaxis, which no order gives yet) and `stop_reason` the action's `stop_reason` (`complication_hold` or `complication_stop`), `stop_marker.complication_stop_orders.written` per marker and `complication.stop_markers.<action>` by their number; the caller appends them (the treatment handler, for each stop action) or keeps them (the NSAID stops of a started anticoagulant). `log_anticoagulation_withhold(ctx, regimen_action, onset, reason_key, complication, blocker, stopped_on_day)` takes the first treatment candidate of `regimen_action` for `ctx.country` (nothing when there is none), counts `complication.treatment.withheld_for_<blocker>` and passes `complication_note_entry(event_type="hold", ...)` to `ctx.log_safety_skip`. `localize_complication_name(complication, lang)` is the complication label (`complication.label.treatment_order`). None draws a random number.
## Complication treatment handler (Issue #4185)
The treatment or stop step of a complication (Issues #3864, #3896, #3960, #3972, #4088, #4104) is handler 20 of `complication_handlers/` (`treatment.py`, `TREATMENT`, order `TREATMENT_ORDER`), applying to a complication that declares an executed stop action (`stop_actions_of`), an executed treatment action (`treatment_actions_of`) or an anticoagulation the intracranial-hemorrhage withhold names (`declares_withheld_anticoagulation`). It runs, in this order: the markers of each stop action (`complication_stop_orders`, appended to `ctx.orders`); each treatment action; and, when the complication declares a withheld anticoagulation and `ctx.principal_icd_code` is an intracranial hemorrhage (`is_intracranial_hemorrhage`), `log_anticoagulation_withhold` with the hospital day of the onset (from `ctx.admission_time`). A treatment action counts `stop_marker.complication_treatment.running_filter`; when an active complication of its `blocked_by` (`ctx.active_complications`) rules an anticoagulant out and no therapeutic anticoagulant runs, the withhold for the bleed is logged; nothing is ordered while it is blocked or a therapeutic anticoagulant still runs (`ctx.still_running`). Otherwise it takes the creatinine clearance at `order_hour` of the onset day (`ctx.creatinine_clearance(at)`), counts `stop_marker.complication_treatment.accepted_filter`, takes the running medication names, the candidates (`treatment_candidates` with `treatment_severity` over `ctx.lab_results` and `has_recurrence_risk` over `ctx.patient`) and the encounter weight (`ctx.encounter_weight_kg()`) only when a candidate has a dose-reduction rule; with `stops_interacting` it builds the NSAID stop markers and drops the leaving NSAIDs from the active and home names. The first candidate that is not already running, not avoided by its `renal_adjustment` and accepted by the stay's drug-safety gate at placement (`ctx.gate_medication_orders_against(orders, at, active)`, active = the kept home medications and the running ones) is ordered (`ORD-{encounter}-COMPTX-D{day}-{complication token}-{index}`, urgent, at `order_hour`, the intent of the action, the clearance on the order, `course_days` as its duration); the kept NSAID markers are then appended with their `switch` safety-skip entries (`complication.stop.nsaid_for_anticoagulation`, `stop_marker.complication_treatment.nsaid_named`). After a parenteral lead-in (`lead_in_days`) the next oral entry is built and gated with the parenteral names active; when accepted, the parenteral course stops at the lead-in's end and the oral agent starts `oral_switch.after_infusion_stop_hours` later (`complication.treatment.lead_in_to_oral`). With a `step_down` the oral step-down entries are built from the end of the IV course for `total_days - course_days` (`complication.treatment.step_down_built`, and `step_down_switch` when the gate accepts one, which also stops the IV course then). Finally `complication.treatment.<action>` is counted, the orders are appended and charted by `ctx.chart(orders, complication_treatment_seed(encounter_id, day, complication, action))`. Nothing draws from the stay's RNG.

## Sustained effects and terminal course (Issue #4188)

`sustained_complication.py` holds the effect of a complication's `sustained_state` (Issue #3827) and the inflammation a complication adds (Issue #3838) while their cause lasts: `start_holds` at the onset, `advance_holds` once per hospital day, RNG-free; the fired counters `clinical_course.sustained.started` (per hold started) and `clinical_course.sustained.advanced` (per hold advanced) name the path. `terminal_course.py` gives the final hours before an in-hospital death their course (Issue #2985) and removes the orders and lab results dated after the death (Issues #3280, #4039); its measurement noise comes from the per-stay sub-stream `seeding.terminal_course_seed`, its oxygen from `critical_care.oxygen_therapy` (`o2_for`, `o2_target`, `spo2_on_oxygen`) and `critical_care.oxygen_course`, and its seven `TERMINAL_*` constants from `_clinical_course_thresholds.py`. Both moved unchanged from `clinosim/simulator/` (design `docs/superpowers/specs/2026-11-28-modular-hooks-design.md` section 3.2); the daily loop calls them.

## Complication monitoring while active (Issue #4175)

`complication_monitoring.py` decides on which mornings a complication's `monitoring_labs` are drawn and records the resolution of a complication with a declared course; the daily loop (`simulator/daily_loop.py::_place_complication_monitoring_orders`) calls both each morning from day 1 and places the orders. `record_complication_resolutions(occurred, entries, held, day)` adds `resolution_day` (= `day`) and `duration_days` (= `day` - onset day) to the record of every complication whose entry declares `sustained_state` and none of whose declared state variables is in the held keys of the stay on that morning (never on or before the onset day, once per record; the inflammation push of `inflammation_push_hold` resolves nothing). `complications_monitored_on(entries, occurred, day)` returns, in protocol order, the entries with `monitoring_labs` whose record has an onset before `day` and no `resolution_day` before `day`: the morning of the resolution is drawn (it shows the recovery), and a complication without a recorded resolution is monitored to discharge, the reading every consumer of the record gives a complication without a recorded course. Before Issue #4175 the labs were drawn only while a sustained hold of the complication was held, so a complication without one was never monitored and the DIC panel stopped one morning before the draw that shows the recovery. RNG-free; the fired counters `clinical_course.complication.resolved` (per record resolved) and `clinical_course.complication.monitored` (per entry due on a morning) name the path. Rule row: `docs/design-guides/lab-orders-and-results-spec.md` section 4.

## Complication discharge effects (Issue #4201)

What the stay's complications decide for the discharge prescription is one value, `ComplicationDischargeEffects(extra_specs, excluded_classes, spared_classes, held_anticoagulants)` (`clinosim/types/complication_discharge.py`). `complication_discharge_effects(orders, patient, country, *, discharge_time, weight_kg, active_drugs)` (`complication_handlers/__init__.py`) starts from the empty value and, for every handler of `COMPLICATION_ACTION_HANDLERS` whose `discharge_effects` is set, in `order`, combines its contribution (`combined_with`: entries and held drugs appended, a held drug already named not repeated, the class sets united). The treatment / stop handler (20) is the one contributor: `excluded_classes` / `spared_classes` from `complication_stopped_antibiotic_classes(orders)`, `extra_specs` from `complication_discharge_specs(orders, country, discharge_time=, weight_kg=, active_drugs=)` and `held_anticoagulants` from `held_home_anticoagulants(orders, patient)`, called in that order. The simulator calls it once, for a stay that does not end in death (`simulator/inpatient.py::_finalize_discharge`, with the admission weight and the home and in-stay medication names), and passes the value to `build_discharge_rx(complication_effects=)` unchanged. It draws nothing.
