# `clinosim.modules.order` — order placement + panel grouping + treatment classifier

## Purpose

Owns every clinical-order construction concern that the simulator
uses to schedule labs, imaging, medications, and supportive
treatments across the encounter timeline. Wraps three related
responsibilities:

1. **Order placement** (`engine.py`) — admission + daily-lab +
   imaging order building, medication order enrichment (parses
   free-text dose into structured dose / route / frequency),
   result-time computation (STAT / routine base timing + shift +
   weekend modifiers + M/M/1-style hospital-state delays).
2. **Panel grouping** (`panel_grouping.py`) — the single edit point
   that classifies a list of lab specs into panels (ABG, CBC, BMP,
   LFT, Lipid, Coag, UA, Checkup) vs stand-alone tests, driven by
   `observation/reference_data/lab_panels.yaml`. Every lab-ordering call
   site MUST go through `classify_lab_specs` (see
   [`AGENTS.md`](../../../AGENTS.md) — this is the AD-59 sibling
   pattern for `derive_lab_values` flag helpers).
3. **Treatment classifier** (`treatment_classifier.py`) — the
   single keyword table that decides whether a supportive /
   treatment string becomes a `MEDICATION` / `PROCEDURE` /
   `THERAPY` `Order`. Fixes the J5 pattern where inpatient
   `supportive[]` and encounter `treatment[]` each had their own
   inline keyword table.

Also owns the module's own [`audit.py`](audit.py) — the third
per-module AD-60 audit plug-in (after HAI and antibiotic), with
canonical-constants cross-check, a synthetic-Order
`lift_firing_proof` for `_bb_service_requests`, and a
`basedon_coverage` clinical-axis gate that requires 100 % of LAB
Observations to carry `basedOn` pointing to an existing
ServiceRequest.

## Scope

- **In scope**: `place_admission_orders`, `place_daily_lab_orders`,
  `place_imaging_orders` (the single entry point of the imaging order chain);
  `drop_legacy_duplicate_imaging` (a legacy `admission_orders.imaging`
  display-name order is dropped when a structured day-0 imaging order has
  the same modality and report group, or is a whole-body study and a
  structured order of its modality exists, #3394; the legacy order is still
  placed first so the stay's RNG stream is unchanged);
  `drop_redundant_scalar_labs` (a stand-alone lab order for an analyte a
  panel order of the same call already holds, or an earlier stand-alone
  order, is dropped after every draw, so a draw never carries two results
  of one analyte, #3869);
  `enrich_medication_order` + `parse_dose_string` (a "X loading, then
  Y" dose string parses as the maintenance regimen Y; in
  `place_admission_orders` it becomes a one-time loading order X plus the
  maintenance order Y, which replaces it via `prior_order_id` and is given
  from the next day via `administration_start`, #3002; `split_loading_dose`);
  a "X bolus, then Y at a stated rate" dose string ("60U/kg bolus (max
  4000U), then 12U/kg/h IV (max 1000U/h)") becomes a one-time bolus order
  and a continuous order at the stated rate, given from the bolus; a
  bolus followed by an infusion with no stated rate ("10% bolus then
  60min infusion") stays one order, #3865; `split_bolus_then_infusion`;
  a maximum written with the dose is kept as `Order.dose_max_quantity`);
  `calculate_lab_result_time` (STAT / routine + night-shift
  deferral), `calculate_imaging_result_time` (scheduling + reporting
  delay), `calculate_result_time_from_state` (hospital-state-driven
  M/M/1 delay via `facility.HospitalState`; without a state it falls
  back to the imaging model for imaging orders and the lab model
  otherwise, #2202; both lab models end in `lab_result_time`, which
  holds the turnaround at the configured `delay_limits` cap, #4082, and does not defer a specimen collected in the ED, #4099); `order_resource_type`
  (single mapping from an `Order` to its hospital-state resource key
  `"lab"` / `"ct"` / `"mri"` / `"xray"` / `"ultrasound"`, or `None`);
  `replay_order_to_state` (F4 cache-hit queue replay, used by
  `simulator/_dispatch.py`); `enrich_discontinue_flip`
  (`discontinue_flip.py`, the POST_ENCOUNTER enricher that flips the
  original order of a `DISCONTINUE: X` marker to `STOPPED`);
  `enrich_supersede_orders` (`supersede.py`, the POST_ENCOUNTER
  enricher that stops an earlier medication order superseded by a
  newer one — the same drug or a listed class switch such as one
  beta-lactam replacing another — drops the replaced drug's dose in the
  switch's administration slot (`_supersede_thresholds.py`), cancels an
  order duplicating one placed at the same time, and leaves one-time doses
  alone, Issue #2983; two orders written together whose stated periods follow
  each other (an IV course and its oral step-down) are a sequence, not a
  duplicate, and a never-given order that was to start after the discharge is
  cancelled, Issue #4095; the new order names the latest order of the drug it
  replaces as its prior order and the replaced order never ends after the
  switch, Issue #4041; before it, `drop_doses_after_stop` ends every order at
  the first `DISCONTINUE:` stop marker of its drug after it and removes the doses
  charted from then on, Issue #4015); `prescription_closures` (`prescription_supersede.py`);
  the placed-order MAR helpers (`placed_order_mar.py`); weight- /
  BSA-based dose amounts (`absolute_dose.py`); `classify_lab_specs` + `load_panel_definitions` +
  `PANEL_PRIORITY_ORDER` (`("ABG", "CBC", "BMP", "LFT", "Lipid",
  "Coag", "UA", "Checkup")`); the three `classify_*` treatment
  classifiers.
- **Out of scope**: lab-value derivation itself
  ([`observation.engine.generate_lab_result`](../observation/README.md));
  physiology state that lab / imaging results depend on
  ([`physiology`](../physiology/README.md)); hospital state
  ([`facility.HospitalState`](../facility/README.md)); FHIR
  ServiceRequest emission
  ([`output/fhir_r4/labs/service_request.py`](../output/fhir_r4/labs/service_request.py));
  antibiotic-regimen construction
  ([`antibiotic`](../antibiotic/README.md)).

### Chemotherapy cycle order emission

For each `chemo_visit` LifeEvent (see
[`clinosim.modules.population`](../population/README.md)), the
outpatient encounter builder consumes the regimen definition from
[`clinosim/locale/shared/chemo_regimens.yaml`](../../locale/shared/chemo_regimens.yaml)
and emits — for every drug in the regimen's `cycle_orders` list — one
`MedicationRequest` **plus** one `MedicationAdministration`, both
sharing the same `order_id`. Each cycle drug is a paired
Order + MAR, rather than a single chronic daily home medication. Oral daily chemo (Capecitabine,
Tamoxifen, Anastrozole, Bicalutamide) continues to flow through the
existing `chronic_medications.yaml` home-medication path — those
ARE daily home meds, not cycle drugs. The MRs / MARs carry
`intent="order"` / `status="completed"` on the day the
administration happens. A drug given in parts is one entry per part:
FOLFOX's fluorouracil is the bolus and the 22-hour infusion, a one-time order
from the pump connection at the visit until 22 hours later, charted at its
start and stated in FHIR as a 22-hour `effectivePeriod` (Issue #4439); BCG is one vial of
the product coded in the country (Issue #4348). The drugs are given in the
regimen's order and times (`starts` of a `cycle_orders` entry; FOLFOX:
oxaliplatin and leucovorin together over 120 minutes, then the fluorouracil
bolus, then the pump), and the administration Procedure lasts until the last
drug given in the clinic has run (Issue #4397). A regimen with
`administration: oral` (Temozolomide) has no administration procedure or
administration record, and a cytotoxic regimen's `pretreatment_labs: [CBC]`
orders a blood count resulted before dosing (Issue #3568). Carboplatin,
written as a target AUC ("AUC5"), is given and ordered as the Calvert dose in
mg for the Cockcroft-Gault clearance from the creatinine CarboPem draws before
dosing; the order keeps "AUC5" as its dose text (Issue #4292).

## Public API

`__init__.py` re-exports the three panel-grouping symbols; every
other entry point is imported from its submodule:

```python
# Re-exported
from clinosim.modules.order import (
    PANEL_PRIORITY_ORDER,               # tuple[str, ...]
    classify_lab_specs,                 # (lab_specs, panels) -> (panel_groups, stand_alones)
    load_panel_definitions,             # () -> dict (@lru_cache=1)
)

# Order engine (imported directly by each simulator)
from clinosim.modules.order.engine import (
    place_admission_orders,             # (protocol, patient_id, encounter_id, admission_datetime, country, rng, ordered_by="", patient_age=None, patient_weight_kg=None, id_infix="", ed_period=None, course_time_scale=1.0) -> list[Order]
    place_daily_lab_orders,             # (protocol, patient_id, encounter_id, day_number, order_time, lab_frequency_multiplier, rng, ordered_by="") -> list[Order]
    place_imaging_orders,               # (disease_protocol, encounter_id, patient_id, admission_dt, day_index, severity, rng, sequence_counter, ed_period=None) -> list[Order]
    drop_legacy_duplicate_imaging,      # (admission_orders, structured_orders) -> list[Order]
    drop_redundant_scalar_labs,         # (orders) -> list[Order]  (#3869)
    enrich_medication_order,            # (order, dose_str="") -> Order
    parse_dose_string,                  # (dose_str) -> dict: dose_quantity, dose_unit, frequency, frequency_per_day, route, and duration_days when the text states the course length (Issue #3640)
    repeats_order,                      # (candidate, order) -> whether candidate repeats order exactly (same drug, dose, unit, route, frequency); such an order is not written (Issue #4083)
    protocol_medication_orders,         # (med_spec, *, order_id, encounter_id, patient_id, country, ordered_datetime, ordered_by, urgency="stat", order_set=...) -> list[Order]; one order, or a loading dose + maintenance order (Issue #3002); an entry's `frequency` key when its dose states no cadence, its `instruction` as the order note (Issue #4269); an antibiotic is named with its regimen, `regimen_order_name` (Issue #4341)
    first_line_alternative_groups,      # (protocol, encounter_id, country, id_infix="") -> tuple[tuple[order_id, ...], ...]; the order ids of a `drugs.first_line` block declared `select: one_of` (Issue #3274)
    pre_incision_leads,                 # (protocol, encounter_id, country) -> {order_id: minutes before incision} of the pre-incision prophylaxis entries (`pre_incision_minutes`, Issue #5261)
    protocol_drug_order_code,           # (spec, country) -> the order code of a disease-YAML drug entry (Issue #2351)
    protocol_drug_order_code_system,    # (spec, country) -> its code-system key, "" when there is no code (Issue #2378)
    dosing_interval_days,               # (frequency) -> days between doses of a cadence longer than a day, None otherwise (Issue #2982; includes the 3-month / 6-month / yearly tokens, Issue #3912)
    unrecognized_cadence,               # (text) -> the first cadence phrase of a dose / frequency string the engine cannot resolve, None when all resolve; such a phrase raises in enrich_medication_order instead of becoming DAILY (Issue #3912)
    imaging_study_keys,                 # (orders) -> set of (modality, report group) of the imaging orders (Issue #3392)
    calculate_lab_result_time,          # (order, rng, hospital_ops=None, *, ed_collected=False) -> datetime
    lab_result_time,                    # (order, delay_minutes, cap_minutes, *, after_run_minutes=0.0, ed_collected=False) -> datetime; the one result-time rule of both lab models: cap, then the morning run of a routine night order (Issue #4082), not for a specimen collected in the ED (Issue #4099)
    lab_turnaround_cap_minutes,             # (urgency, hospital_ops) -> delay_limits.lab.max_delay_minutes.<stat|routine> (the default hospital configuration when none is given), None when unset
    morning_run_start,                  # (order) -> the morning run a routine night order waits for, None otherwise
    calculate_imaging_result_time,      # (order, rng) -> datetime
    calculate_result_time_from_state,   # (order, hospital_state, hospital_ops, rng, *, ed_collected=False) -> datetime
    order_resource_type,                # (order) -> "lab" | "ct" | "mri" | "xray" | "ultrasound" | None
    replay_order_to_state,              # (order, hospital_state, hospital_ops) -> None
)

# Frequency labels (cadence and as-needed facts)
from clinosim.modules.order.frequency import (
    frequency_in_text,                  # (text) -> the frequency label written inside a dose text ("70mg PO weekly" -> "weekly"), "" when none; a trailing PRN is kept (Issue #2613)
    is_as_needed_frequency,             # (freq_raw) -> whether a frequency label is an as-needed one ("prn", "q4-6h PRN", "PRN up to 3x/day"); the one PRN predicate of the outpatient prescription and of its note (Issue #1318, #3878)
    resolve_timing_repeat,              # (freq_raw, freq_per_day=None) -> (cadence dict in the shape of a FHIR timing.repeat | None, is_prn); the FHIR adapter builds the Timing from it (Issue #1348, #4508)
)

# Treatment classifier (single-source keyword tables)
from clinosim.modules.order.treatment_classifier import (
    classify_encounter_treatment,       # (display_name) -> OrderType
    classify_inpatient_supportive,      # (display_name, type_hint) -> OrderType
    classify_escalation_treatment,      # (esc_drug: object) -> OrderType
)

# POST_ENCOUNTER enrichers (registered in simulator/enrichers.py)
from clinosim.modules.order.discontinue_flip import enrich_discontinue_flip  # (ctx) -> None
from clinosim.modules.order.supersede import (
    enrich_supersede_orders,            # (ctx) -> None
    drop_doses_after_stop,              # (orders, administrations) -> kept administrations (ends stopped orders)
    supersede_orders,                   # (orders, administrations) -> kept administrations (stops orders in place)
    is_as_needed,                       # (order) -> bool, an as-needed (PRN) order (prn_markers)
    close_orders_at_discharge,          # (encounters, orders, administrations) -> None
)

# Weight- / BSA-based dose amounts (Issue #2750)
from clinosim.modules.order.absolute_dose import (
    absolute_dose,                      # (value, unit, height_cm, weight_kg, *, text="", cap_quantity=None) -> (amount, unit) | None; a "max N mg" in text caps it (Issue #2991)
    is_per_body_unit,                   # (unit) -> bool ("mg/kg", "mg/m2")
    body_surface_area,                  # (height_cm, weight_kg) -> m2 (Mosteller)
    is_continuous_infusion,             # (frequency, name="") -> bool
    is_one_time_infusion,               # (name) -> bool — "IV over 2h" with no repeat: one dose (Issue #3043)
    target_auc,                         # (text) -> float | None — the target AUC of "AUC5" (Issue #4292)
    calvert_dose,                       # (auc, gfr_ml_per_minute) -> mg — Calvert formula, GFR capped at 125 mL/min (Issue #4292)
)

# Administrations for orders placed outside the daily MAR loop (Issue #2607), RNG-free
from clinosim.modules.order.placed_order_mar import (
    daily_times,                        # (start, end, hour) -> list[datetime]
    stable_nurse,                       # (roster, key, *, ward="", department="") -> staff_id
    administrations_for,                # (order, times, nurse_id) -> list[MedicationAdministration]
)

# MAR schedule and first-dose helpers, RNG-free (Issue #4208)
from clinosim.modules.order.mar_schedule import (
    admin_hours_from_frequency,         # (freq_per_day) -> list[int] — the MAR admin hours of a prescribed frequency
    first_dose_time,                    # (order, day, admission_datetime, *, given_from, order_day, admin_hours, patient_id) -> datetime | None
    first_dose_delay_min,               # (patient_id, order_id, kind) -> int — hash-based minutes to a first dose
    first_dose_spacing_sec,             # (interval_hours) -> float — seconds the next slot is held back after a first dose
    start_day,                          # (order, admission_datetime) -> int — first hospital day of a scheduled order
    given_dose_text,                    # (order, patient, weight_kg=None) -> str — the dose an administration records
    prn_category,                       # (drug_name) -> "opioid" | "non_opioid" | "benzodiazepine" | None
    is_triggered_prn,                   # (order) -> bool
    no_amount_dose_text,                # (order) -> str — the dose of an order with no amount or rate: its dose instruction, else "" (never the drug name, Issue #4291)
    anchored_dose_times,                # (order, day, admission_datetime, interval_hours, *, first_dose_at=None) -> list[datetime] | None — the doses after a first dose at the start, one interval apart at its clock time (Issue #4440); also after the written first dose of a renally adjusted antibiotic (Issue #4115)
)

# The daily MAR of the placed medication orders (Issue #4206; moved from the simulator's medication pipeline)
from clinosim.modules.order.mar import generate_mar  # (patient, orders, day, admission_datetime, *, department="internal_medicine", roster, rng, potassium_hold=None, child=None, aki=None, dose_floor=None, lactate=None, sodium=None) -> list[MedicationAdministration]; draws from rng only for the staff assignment
from clinosim.modules.order.mar import earliest_dose_time  # (order, admission_datetime, dose_floor=None) -> datetime — the earliest time a dose of the order is given; the first dose a renal dose is decided for (Issue #4179)
from clinosim.modules.order.renal_placement import decide_renal_dose_at_placement  # (order, patient, admission_datetime, context, *, dose_floor=None) -> None — the renal dose decided when the order is placed, the label-fixed first dose recorded (Issue #4179)
from clinosim.modules.order.renal_placement import decide_home_medication_renal_dose  # (drug_id, dose, frequency, patient, encounter_id, admission_datetime, ordered_at, context) -> OralRenalDose or None — the admission order of a continued home drug decided by the oral band its discharge item reads (Issue #4319)

from clinosim.modules.order.renal_placement import renal_dose_changes  # (orders, patient, admission_datetime, context, *, day, not_before, encounter_id, patient_id, ordered_by, dose_floor=None, renal_replacement=False, disease_id="") -> list[Order] — the stop marker and replacement order of each running drug whose renal dose band a later creatinine changes (Issue #4316); the stop marker (reason renal_withhold) of a running oral drug its oral band rules out (Issue #4422)

from clinosim.modules.order.dose_placement import decide_dose_at_placement  # (order, patient, admission_datetime, renal_context, *, child, country, dose_floor=None) -> None — a minor's weight-based dose, else the renal dose, decided when the order is placed (Issue #4340)

# Take-home prescription renewals, computed at FHIR export (Issue #2610)
from clinosim.modules.order.prescription_supersede import prescription_closures  # (records, run_end) -> {(encounter_id, seq): Closure}

# The dose of a protocol drug entry: home regimen resumed, else start dose, else own fields (Issue #4186), RNG-free
from clinosim.modules.order.entry_dose import resolve_entry_dose  # (spec, home_meds, weight_kg) -> {"dose", "route", "frequency"}; weight_kg() is called only for the basal-insulin rule

# The in-hospital oral step-down of a protocol's parenteral course (Issue #4113), RNG-free
from clinosim.modules.order.step_down import step_down_entry  # (drugs, country, drug_id) -> the `discharge_oral` entry a `first_line` entry's `step_down` names, or None
from clinosim.modules.order.step_down import link_step_down  # (course_orders, oral_orders, admission_datetime) -> None; the course runs until the oral drug's first scheduled dose on the day after its last day, the oral orders start then and replace it
from clinosim.modules.order.step_down import step_down_days_left  # (orders, administrations) -> {drug_id: days}; the days of each oral step-down course left at discharge
from clinosim.modules.order.step_down import continue_parenteral_while_nil_by_mouth  # (orders, on_date, nil_by_mouth_at) -> [new orders]; before a day's MAR, the parenteral drug is given while the patient cannot take the oral step-down: the switch moves a day, or the parenteral drug is given again until the next oral dose (Issue #4466)
from clinosim.modules.order.antibiotic_step_down import meets_criteria, step_down_courses, step_down_orders, end_iv_course  # (criteria_key, vitals, day_start, *, oral_intake) -> bool; the criteria-driven IV-to-oral antibiotic step-down of a `first_line` entry (or an `antibiotics_if_infectious` entry, for a course a course archetype starts, Issue #4716) with `step_down_criteria`, decided at the start of each hospital day (Issue #4112)

# Weight-based ED doses for children (Issue #2857)
from clinosim.modules.order.pediatric_dose import pediatric_order_name  # (name, age_months, weight_kg, country, age_days=None) -> re-dosed name (unchanged for adults / unlisted drugs) | None (below minimum age)
from clinosim.modules.order.pediatric_dose import redose_order_for_child  # (order, age_months, weight_kg, country, age_days=None) -> None; a minor's inpatient order re-dosed in place (Issue #3004)
from clinosim.modules.order.pediatric_dose import pediatric_dose_text  # (drug, dose, age_months, weight_kg, country, age_days=None) -> a minor's prescription dose text
from clinosim.modules.order.pediatric_dose import maintenance_fluid_ml_per_h  # (weight_kg) -> Holliday-Segar mL/h
from clinosim.modules.order.pediatric_dose import child_dosing  # (patient, encounter_id, admission_datetime, country) -> ChildDosing | None (None for an adult); the age and the weight charted at admission a minor's doses are based on (Issue #3004, #3999)
from clinosim.modules.order.pediatric_dose import dose_orders_for_child  # (orders, child) -> None; re-doses a minor's medication orders in place, a no-op for None (Issue #3004, #3999)

# Medication route heuristic (Issue #2295, #2389, #3999)
from clinosim.modules.order.route import determine_route  # (drug_name, clinical_intent, drug_id="") -> "IV" | "SC" | "IM" | the catalog default route | "PO"

# Maintenance IV-fluid stop (Issue #3409, #3999)
from clinosim.modules.order.maintenance_iv_fluid import is_maintenance_iv_fluid  # (order) -> bool; the order's fluid_regimen is the maintenance one (Issue #4398)
from clinosim.modules.order.maintenance_iv_fluid import stop_maintenance_iv_fluid  # (orders, day, oral_diet_since_day, day_start) -> the stopped orders

# Protocol drug ordered only for a fluid-overloaded patient (Issue #4887)
from clinosim.modules.order.volume_gated_orders import (
    is_fluid_overloaded,              # (state) -> bool: the volume status is at the level the fluid model restricts intake from
    volume_gated_order_ids,        # (drugs, country_key, encounter_id) -> frozenset of the order ids of the `only_if: fluid_overload` entries
    volume_gated_orders,           # (drugs, *, state, encounter_id, patient_id, country_key, attending_id, ordered_at, existing) -> the orders placed (none unless overloaded, once per stay)
    end_resolved_overload_courses, # (orders, state, at, gated_ids) -> the orders whose course ended: the patient is no longer above normal volume
)

# AKI crystalloid challenge end (Issue #4876)
from clinosim.modules.order.crystalloid_course import end_crystalloid_courses  # (orders, day_start=, io_records=, potassium=, dialysis_starts=) -> the orders whose end moved earlier
from clinosim.modules.order.crystalloid_course import bound_fluid_course  # (order, spec) -> None; caps a maintenance drip and ends a bolus/titrated/resuscitation/perioperative fluid order at its course end (Issues #4895, #4896)

# Permissive hypertension window and antihypertensive hold (Issue #3557, #3999)
from clinosim.modules.order.permissive_hypertension import permissive_windows  # (orders) -> tuple[PermissiveWindow, ...]
from clinosim.modules.order.permissive_hypertension import permissive_hold_reason  # (drug, at, systolic_bp, windows) -> hold reason | None

# Per-country label dose limits (Issue #3012)
from clinosim.modules.order.label_dose import within_label  # (name, frequency, country) -> (name, frequency) within the label

# The strength of a dose text by a named variant (Issue #4507); the only place a strength pattern is written
from clinosim.modules.order.dose_text import StrengthVariant  # MG_ONLY, MG_ONLY_ANCHORED, MG_OR_G, COMBINATION, VOLUME, RATE_ML_H, MG_PER_KG, NARRATIVE_UNITS; the parse_dose_string / MAR variants ORDER_FIRST_QUANTITY, ORDER_RATE_ANCHORED, ORDER_PER_BODY, ORDER_COMBINATION_FIRST, ORDER_AMOUNT, MAR_AMOUNT, ML_PER_KG_BOLUS (Issue #4509)
from clinosim.modules.order.dose_text import parse_strength  # (text, *, variant) -> the first strength as a re.Match | None
from clinosim.modules.order.dose_text import rewrite_dose  # (text, replacement, *, variant) -> text with its first strength replaced
from clinosim.modules.order.dose_text import RouteVariant, parse_route  # (text, *, variant) -> the first route, upper-cased | None; ORDER, MAR (Issue #4509)
from clinosim.modules.order.dose_text import split_loading_dose  # (dose_str) -> (loading dose, maintenance regimen) of "X loading, then Y" | None (Issue #3002)
from clinosim.modules.order.dose_text import first_phase  # (text) -> the first phase of "<phase> x<N> days, then ..." | None (Issue #3864)
from clinosim.modules.order.dose_text import stated_course_days  # (text) -> the course length in days a dose text states | None (Issue #3640)

# Reversal of a home anticoagulant held at a bleed admission (Issue #4306), RNG-free
from clinosim.modules.order.anticoagulant_reversal import anticoagulant_reversal_orders  # (block, held home meds, results, ...) -> one-time orders
from clinosim.modules.order.anticoagulant_reversal import prothrombin_complex_units_per_kg  # (pre-treatment PT-INR) -> units/kg | None
from clinosim.modules.order.anticoagulant_reversal import factor_xa_reversal_regimen  # (drug, home dose, country) -> "low" | "high"

# Medication courses of one encounter's orders: which order still gives a drug (Issue #4187)
from clinosim.modules.order.medication_course import (
    medication_courses,                 # (orders) -> list[MedicationCourse] (clinosim.types.medication_course): drug_id, orders / order_ids, start, stop | None, in order placed
    running_order,                      # (orders, drug) -> the latest placed order of the drug that no later stop marker ended, None when there is none
    has_placed_order,                   # (orders, drug) -> whether any placed order of the drug exists, stop markers not considered
    medication_courses_in_time_order,   # (orders) -> the same courses read in time order (a marker before an order of the same time); the post-encounter stop flip reads it (Issue #4195)
)

# The stop marker: the one writer of a DISCONTINUE: order and its typed stop event (Issues #3989, #4180)
from clinosim.modules.order.stop_marker import (
    stop_marker_order,                  # (drug_name, *, stops_order_id, stop_reason, encounter_id, day, label, patient_id, ordered_datetime, urgency, clinical_intent, clinical_intent_ja, id_drug="", stop_action="") -> Order
    STOP_REASONS,                       # frozenset: archetype_switch, antithrombotic_plan, complication_hold, complication_stop, interaction_yield, admission_hold, and (Issue #4353) superseded, superseded_with_another, oral_intake_resumed, maintenance_fluid_day_limit, subcutaneous_insulin_transition, hemodynamics_stable, de_escalation, renal_dose_change, therapeutic_anticoagulation, and (Issue #4422) renal_withhold, ketoacidosis_resolved (Order.stop_reason)
    stop_order,                         # (order, *, stop_reason) -> None: stop an order without a marker and record why (Issue #4353)
)
```

## Determinism

- Lab results are drawn from the stay's RNG by the lab pipeline
  (`simulator/lab_pipeline.py`): a panel order is one specimen (one
  rejection draw for the parent), an individual scalar order is its own
  specimen. This module's ordering functions return `Order` objects and
  draw nothing for results.
- No sub-seed offset of this module's own in
  `ENRICHER_SEED_OFFSETS`; order construction is called imperatively
  by the encounter simulators, which pass their per-encounter RNG.
  The `discontinue_flip` and `supersede_orders` enrichers are
  RNG-free (they mutate order statuses / drop later MAR entries after
  the daily loop has finished), and `placed_order_mar.stable_nurse`
  picks a nurse from a key hash, not an RNG.
- Panel-priority classification is deterministic (dict lookup with
  the pinned `PANEL_PRIORITY_ORDER` tuple).

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key` (engine) and
  `MED_STOP_ORDER_ID_MARKER` (`discontinue_flip.py`).
- `clinosim.codes.drugs` — `drug_ref`, `get_drug`,
  `protocol_drug_name`, `jp_drug_code_for_name` (engine,
  `supersede.py`, `prescription_supersede.py`);
  `clinosim.codes.display`.
- `clinosim.datafiles` — `load_validated_yaml` (panel YAML),
  `load_data_yaml` (`medication_supersede.yaml`).
- `clinosim.locale` — `i18n.t`, `localized.language_slot`,
  `loader.load_frequency_tokens` / `load_narrative_archetypes` /
  `resolve_localized_display`.
- `clinosim.modules.drug_safety.verdict` (engine).
- `clinosim.modules.staff.engine` — `scoped_nurses`
  (`placed_order_mar.stable_nurse`).
- `clinosim.modules.facility.hospital_state` — `delay_cap_minutes`,
  `load_hospital_operations` (the lab turnaround cap, #4082).
- `clinosim.modules.imaging.engine` — `load_modalities`,
  `load_body_sites`, `resolve_imaging_procedure_code_key`,
  `body_site_key_from_snomed` for `place_imaging_orders`,
  `drop_legacy_duplicate_imaging` and `imaging_study_keys`.
- `clinosim.types.enricher` — `EnricherContext`
  (`discontinue_flip.py`).
- `clinosim.modules.order._imaging_result_timing`,
  `_lab_result_timing`, `_order_placement_timing`,
  `_state_delay_thresholds` — every timing / delay scalar (Issue
  #637 four-file sweep).
- `clinosim.codes.code_exists` — for panel
  validation (matches the sibling `hai/engine.py` pattern).
- `clinosim.audit.registry` (via `audit.py`) — AD-60 audit
  registration; `audit.py` also imports the ServiceRequest builder
  and constants from `output/fhir_r4/labs/service_request.py`.
- `clinosim.types.encounter` — `Order`, `OrderType`, `OrderStatus`,
  `MedicationAdministration`.
- `numpy`, `pydantic`.
- `clinosim.modules.disease` — `FIRST_LINE_SELECT_ALL`, `FIRST_LINE_SELECT_ONE_OF` (lazy, in-function import).
- `clinosim.modules.drug_safety` — also `SafetySkipEntry`, `SafetyVerdict` (lazy, in-function import).
- `clinosim.modules.imaging` — also `infer_imaging_metadata` (lazy, in-function import).
- `clinosim.modules.observation` — `lab_analytes`, `lab_panel_components` (lazy, in-function import).
- `clinosim.modules.output` — also `BundleContext`, `LAB_CATEGORY_SNOMED`, `LAB_CATEGORY_V2_0074`, `PLACER_ORDER_NUMBER_SYSTEM`, `SERVICE_REQUEST_KEY_SYSTEM`, `SR_ID_PREFIX`, `build_panel_counter`, `order_to_sr_id`.
- `clinosim.modules.observation` — also `PANEL_PRIORITY_ORDER`, `lab_panels_yaml_path`, `load_lab_panels`; `age_in_completed_months` (lazy, in-function import).
- `clinosim.modules.population` — `encounter_weight_kg` (lazy, in-function import).
- `clinosim.modules.drug_safety` — also `MarHolds`, `mar_hold_flags`, `mar_hold_reason`, `PotassiumHold`, `vasoactive_hold_reason`, `vasoactive_infusions` (`mar.py`, Issue #4206).
- `clinosim.modules.renal` — `AkiCourse`, `LactateCourse` (`mar.py`, Issue #4206); `RenalDoseContext`, `apply_renal_dose_at_placement`, `has_renal_dose_rule`, `keeps_first_dose` (`renal_placement.py`, Issue #4179).
- `clinosim.modules.staff.engine` — also `assign_staff`, `FALLBACK_NURSE_ID`, `StaffRoster` (`mar.py`, Issue #4206).

## Constants and configuration

- **Panel priority** (`PANEL_PRIORITY_ORDER`, `panel_grouping.py`):
  `("ABG", "CBC", "BMP", "LFT", "Lipid", "Coag", "UA", "Checkup")`.
  Order is load-bearing — HCO3 belongs to BOTH ABG and BMP, and the
  classifier assigns it to ABG first because ABG appears earlier.
- **Panel YAML**: [`observation/reference_data/lab_panels.yaml`](../observation/reference_data/lab_panels.yaml)
  — moved from `output/reference_data/` because "panel" is
  fundamentally an ordering concept. Header comment enumerates the
  priority tuple and is cross-verified at import
  (the `LabPanels` Pydantic model, owned by the observation module in
  `observation/lab_panels.py` together with `PANEL_PRIORITY_ORDER`).
- **Timing thresholds** (Issue #637 four-file sweep):
  - [`_lab_result_timing.py`](_lab_result_timing.py) — STAT vs
    routine base delay, night-shift deferral to next-morning
    behaviour, urgency multipliers.
  - [`_imaging_result_timing.py`](_imaging_result_timing.py) —
    scheduling delay (order → exam) + reporting delay separately.
  - [`_order_placement_timing.py`](_order_placement_timing.py) —
    per-order placement offset from encounter events.
  - [`_state_delay_thresholds.py`](_state_delay_thresholds.py) —
    hospital-state-driven delay for
    `calculate_result_time_from_state`.
- **Treatment classifier keywords** (`treatment_classifier.py`) —
  three keyword tuples (`PROCEDURE_KEYWORDS`,
  `PROTOCOL_TEXT_KEYWORDS`, `THERAPY_KEYWORDS`) plus two type-hint
  frozensets (`MEDICATION_TYPE_HINTS`, `CARE_PLAN_TYPE_HINTS`) that
  dispatch a display name to `MEDICATION`, `PROCEDURE`, `THERAPY`. Text-based substring
  matching so the same tables cover English encounter-YAML names
  and English disease-YAML detail strings. Localisation to JP is
  intentionally deferred to the FHIR builder.
- **Dose ranges** ([`reference_data/dose_range_resolution.yaml`](reference_data/dose_range_resolution.yaml),
  read by `dose_range.py`; Issue #3265): a disease protocol may write a dose
  as a range ("25-100mg PO daily", "15-20mg/kg IV q12h", "NS 80-125 mL/h"),
  but an order, a prescription and a MAR line state one dose.
  `load_disease_protocol` resolves every `dose` / `detail` range once, by the
  rule of the range's unit: the starting (lower) dose by default, the upper
  rate for a maintenance-fluid rate in mL/h (the rate the MAR has always
  given, and the written adult rate the pediatric Holliday-Segar rule caps).
  The written range stays on the entry as `titration_range`. A `discharge_oral` maintenance drug states the 28-day renewal supply as `duration_days` (never 0 / "ongoing"), and a discharge supply longer than the acute-course ceiling (14 days) is a continuous course of therapy in FHIR. A range with no
  dose unit ("target INR 1.5-2.5", "q6-8h") or after "target" / a comparison
  sign is not a dose and is left. No random draw.
- **Insulin initiation** ([`reference_data/insulin_initiation.yaml`](reference_data/insulin_initiation.yaml),
  read by `insulin_initiation.py`; Issues #3462, #3450): the starting basal-insulin dose of an
  insulin-naive patient is `units_per_kg` (0.2, a model choice inside the 0.15-0.3 units/kg
  low-dose basal range of ADA Standards of Care 2025 section 16) times the weight charted at
  the encounter, rounded to whole units, with its route and frequency as separate fields. A
  `discharge_oral` entry names it as `start_dose: {rule: basal_insulin}` and the discharge
  prescription (`simulator/discharge_rx.py`) uses it unless the patient has a home regimen of
  the drug (`home_dose: resume`). No random draw.
- **Pediatric dosing** ([`reference_data/pediatric_dosing.yaml`](reference_data/pediatric_dosing.yaml),
  read by `pediatric_dose.py`, validated by `PediatricDosingFile`,
  `extra="forbid"`): per-drug `mg_per_kg`,
  `max_mg`, `min_age_months`. An ED order for a listed drug given to a
  patient below the pediatric cut-off (`age_bands.pediatric_upper_age_years`, 18) is re-dosed from the weight, and not
  given below its minimum age. `withheld_below_age_months` (Issue #3829)
  lists drugs with no pediatric dose (cyclobenzaprine, butylscopolamine):
  they are not given below the age. A combination strength written
  "875/125mg" is re-dosed on its first ingredient and keeps the tablet
  ratio ("280/40mg"). A computed dose is rounded to the step of its band in
  `rounding_steps` of [`reference_data/dose_rounding.yaml`](reference_data/dose_rounding.yaml)
  (`dose_rounding.py::rounded_mg`, which FHIR output also applies to a child's prescription
  written per kg; 10 mg between 100 and 500 mg, 50 mg above; within 5 % of
  the computed dose, never above the maximum or the written adult dose;
  Issue #5344). A drug in neither table keeps its written dose; a
  guard test lists those a child can still reach and must not grow.
  `fluids` lists IV crystalloids by
  `ml_per_kg` (Issue #2977): a child's bolus written as an adult volume
  ("IV normal saline 1000mL") becomes `ml_per_kg` × weight, never more
  than the written volume. `country_overrides.<CC>` replaces a drug's
  rule for one country (Issue #3012: JP ibuprofen 4 mg/kg, at most 200 mg,
  from 5 years, per the ブルフェン label).
  Inpatient (Issue #3004): `redose_order_for_child` re-doses a minor's
  inpatient medication orders (mg doses of listed drugs) and maintenance
  fluids (hourly rate of listed fluids, Holliday-Segar 4-2-1 rule from
  `maintenance_fluid_bands`) by the weight charted at admission, and
  `pediatric_dose_text` the discharge prescription doses — never more than
  the written adult dose or rate. Antibiotics (Issue #3082): per-dose mg/kg
  and maximum from the Harriet Lane Handbook / AAP Red Book; doses written in
  grams ("1g", "3.375g") are re-dosed too, in mg, and the antibiotic
  enricher's post-stay regimens go through `pediatric_dose_text`.
  Neonates (Issue #3063): `neonatal_drugs` gives a drug postnatal-age
  bands (`max_postnatal_age_days`, `mg_per_kg`, `interval_hours`) that
  replace its rule up to 28 days of life, with no adult cap. Ampicillin is
  50 mg/kg q8h, gentamicin 4 mg/kg q24h, and cefotaxime 50 mg/kg q12h in the
  first week and q8h after it. The ED and the inpatient path resolve them in
  the same rule lookup from `child_dosing` (`age_days`); an inpatient
  order also takes the band's interval as its frequency.
- **Anticoagulant reversal** ([`reference_data/anticoagulant_reversal.yaml`](reference_data/anticoagulant_reversal.yaml),
  read by `anticoagulant_reversal.py`, validated by `AnticoagulantReversalFile`):
  the antidote class that reverses each held home anticoagulant and the
  countries whose label indicates it, the minutes from the PT-INR to the
  orders, the prothrombin complex units per kg by pre-treatment PT-INR band
  (weight capped at 100 kg) and the andexanet alfa low / high regimens by
  inhibitor and last dose (KCENTRA, ANDEXXA, PRAXBIND labels and the
  ケイセントラ / オンデキサ / プリズバインド inserts, quoted in the file; Issue #4306).
- **Label dose limits** ([`reference_data/label_dose_limits.yaml`](reference_data/label_dose_limits.yaml),
  read by `label_dose.py`, validated by `LabelDoseLimitsFile`): per country
  and catalog drug the label's single dose, doses a day and daily maximum
  (JP ibuprofen 200 mg, 3 a day, 600 mg/day, Issue #3012). `within_label`
  lowers a written single dose to the label dose and, when the daily total
  is still above the maximum, the doses a day (a PRN regimen stays PRN). It
  is applied to ED treatment orders, ED / clinic take-home prescriptions and
  the postpartum take-home bundle; encounter-YAML prescriptions also carry
  the JP regimen as `locale_name` / `locale_frequency`.
- **Culture-guided discharge antibiotic** ([`reference_data/culture_guided_discharge.yaml`](reference_data/culture_guided_discharge.yaml),
  Issue #5260): per organism, the drugs that may treat it and the susceptibility
  results each needs, the organisms treated intravenously when they grew in blood,
  and the oral and intravenous drugs tried when the protocol's one is not supported.
- **Calvert dosing** ([`reference_data/calvert_dosing.yaml`](reference_data/calvert_dosing.yaml),
  read by `absolute_dose.calvert_dose`, validated by `CalvertDosing`, Issue
  #4292): a carboplatin dose written as a target AUC is
  `auc x (min(GFR, gfr_cap_ml_per_minute) + nonrenal_clearance_ml_per_minute)` mg (the
  label's Calvert formula, the FDA's 125 mL/min cap on an estimated GFR). The
  outpatient chemotherapy cycle passes the Cockcroft-Gault clearance from the
  cycle's pre-treatment creatinine.
- **Admission order sets** ([`reference_data/admission_order_sets.yaml`](reference_data/admission_order_sets.yaml),
  read by `engine.load_admission_care_supportive_types`, validated by
  `_AdmissionOrderSets`, `extra="forbid"`; Issue #3242): every order
  `place_admission_orders` writes, and the admission day's
  `place_imaging_orders` orders, carry `Order.order_set`
  `"admission_initial"` (the initial workup and first treatment; for a
  patient admitted through the ED, the ED orders), except supportive orders
  of a `care_supportive_types` type (bed rest, diet, catheters, precautions,
  ward prophylaxis), which carry `"admission_care"`. A drug-safety
  substitute keeps the order set of the order it replaces. Every other order
  (continued home medications, daily and later orders, ED-visit orders)
  carries `""`. The ED note of an admitted patient lists only the
  `"admission_initial"` orders placed by the time it is authored as its
  workup. Written at creation, no random draw.
- **Drugs-section pointer lines** (`drugs_section_pointer_phrases` in the same file, `engine.is_drugs_section_pointer`; Issue #3596): a supportive line whose detail holds one of these phrases ("... (see drugs section)") only points to the protocol's `drugs` section, so `place_admission_orders` does not turn it into a drug order (it would have named one alternative with a defaulted PO route); the drug, dose and route come from the patient's country entry in `drugs.first_line`.
- **Supportive lines that name a drug** (Issue #3917): a supportive type in `MEDICATION_TYPE_HINTS` becomes a medication order (`stress_ulcer_prophylaxis`: famotidine injection 20 mg IV q12h x7 days, renally adjusted by `renal_antibiotic_dosing.yaml`). A line that names a catalogue drug and stays a therapy order must name a first-line drug of the protocol (a care-plan restatement, e.g. appendicitis `antibiotic_prophylaxis`) or be a listed non-prescription; `tests/unit/order/test_sepsis_stress_ulcer_order_3917.py` guards this over every protocol.
- **One order per ingredient** (Issue #3915): a supportive medication is not ordered when a medication order of the same ingredient (drug catalogue identity) is already placed, the first-line drug or an earlier supportive line; the first order stays (`engine._is_ingredient_already_ordered`). The COPD exacerbation protocol therefore orders its corticosteroid once, from `drugs.first_line`.
- **Archetype stop markers** (`daily_loop._stop_archetype_medications`; Issue #3596): `treatment_modifications.<day>.stop` is not keyed by country, so a `DISCONTINUE: <drug>` marker is written only when the stay has a running order of that drug (`medication_course.running_order`); a stop of a drug the country's regimen never gave (cefmetazole in a US stay) and a repeated stop of an already stopped drug write nothing. No random draw.
- **Via-ED order times** (Issue #3434): for a patient admitted through the ED
  the simulator passes `ed_period=(ED arrival, admission)` (the ED phase is
  `[admission - admitted_ed_stay(), admission]`) to `place_admission_orders`
  and the admission day's `place_imaging_orders`. The initial order set (labs,
  imaging, first-line drugs and the initial supportive treatment such as
  oxygen, a nebulised bronchodilator or a fluid bolus) is placed at the ED
  arrival plus the same placement offset, kept within the ED period
  (`workup_order_time`); ward care (`care_supportive_types`) and the
  maintenance IV fluid
  (a protocol line whose `regimen` is `maintenance`, Issue #4398) stay at the
  admission time. Only the anchor changes, no draw is added or reordered.
  Specimen collection, result times, imaging study times and the MAR first
  doses (`generate_mar(dose_floor=ED arrival)`) follow the order time.

## Directory contents

```
clinosim/modules/order/
  __init__.py                        re-exports the three panel symbols
  engine.py                          admission + daily + imaging order placement, result-time computation
  panel_grouping.py                  classify_lab_specs + load_panel_definitions + PANEL_PRIORITY_ORDER
  treatment_classifier.py            classify_{encounter,inpatient,escalation}_* keyword tables
  discontinue_flip.py                POST_ENCOUNTER enricher: DISCONTINUE marker → the orders of its drug placed before it STOPPED, read in time order (Issues #1346, #4195); `align_switch_stop_days` dates a switch event by the day its drug last ran, called from `supersede_orders` (Issue #3914)
  supersede.py                       POST_ENCOUNTER enricher: a newer order for the same drug / a listed class switch stops the earlier one (Issue #2615)
  stop_marker.py                     the one place that knows the DISCONTINUE: text and the -STOP- / -COMPHOLD- id markers (Issue #3989)
  prescription_supersede.py          prescription_closures — renewal / supply-end closure of take-home prescriptions at FHIR export (Issue #2610)
  _supersede_thresholds.py           constants of the supersede pass (Issue #2983)
  placed_order_mar.py                daily_times + stable_nurse + administrations_for — RNG-free MAR for orders placed outside the daily loop (Issue #2607)
  mar_schedule.py                    admin_hours_from_frequency + first_dose_time + first_dose_delay_min + first_dose_spacing_sec + start_day + given_dose_text + prn_category + is_triggered_prn — the pure MAR schedule helpers (Issue #4208)
  mar.py                             generate_mar — the daily MAR of the placed medication orders (Issue #4206)
  post_dialysis_dose.py              post_dialysis_administrations — the supplemental dose some labels state after each hemodialysis session, charted at the session's end (Issue #4657)
  renal_placement.py                 decide_renal_dose_at_placement — the renal dose of an antibiotic decided when it is placed (Issue #4179)
                                     decide_home_medication_renal_dose — a home drug's admission order by its oral renal band (Issue #4319)

                                     + renal_dose_changes — the renal dose reviewed when a later creatinine changes its band (Issue #4316)

  dose_placement.py                  decide_dose_at_placement — a minor's weight-based dose, else the renal dose, decided when an order is placed (Issue #4340)
  _mar_thresholds.py                 constants of MAR generation (Issues #637, #4106, #4109)
  absolute_dose.py                   absolute_dose + body_surface_area + is_continuous_infusion + is_one_time_infusion — per-kg / per-m2 dose amounts (Issue #2750), infusion kinds (Issue #3043); target_auc + calvert_dose — target-AUC doses in mg (Issue #4292)
  dose_rounding.py                   rounded_mg — the step a computed mg dose is rounded to (Issue #5344)
  frequency.py                       is_as_needed_frequency + frequency_in_text + resolve_timing_repeat — the cadence and as-needed (PRN) facts of a frequency label, read by the simulator, the narrative and the FHIR adapter (Issue #4508)
  insulin_initiation.py              basal_insulin_start_dose — weight-based starting basal insulin (Issues #3462, #3450)
  entry_dose.py                      resolve_entry_dose — the dose of a protocol drug entry, shared by the discharge prescription and the ketoacidosis transition (Issue #4186)
  step_down.py                       step_down_entry + link_step_down + step_down_days_left — the in-hospital oral step-down a `first_line` entry names, and its days left at discharge (Issue #4113); continue_parenteral_while_nil_by_mouth — the parenteral drug while the patient is nil by mouth (Issue #4466)
  culture_guided_discharge.py        is_supported + reported_isolates + parenteral_days_left — the discharge antibiotic against the stay's susceptibilities (Issue #5260; reference_data/culture_guided_discharge.yaml)
  antibiotic_step_down.py            meets_criteria + step_down_courses + step_down_orders + end_iv_course — the criteria-driven IV-to-oral antibiotic step-down (Issue #4112; reference_data/antibiotic_step_down.yaml)
  archetype_antibiotic_course.py     responding_courses + end_course + archetype_changes_course — the response-driven end of an IV antibiotic a course archetype started, and the guard that keeps the oral step-down off a day the archetype changes the antibiotic (Issues #4717, #4721; reference_data/archetype_antibiotic_course.yaml)
  dose_steps.py                      link_dose_steps + step_end_days + end_scheduled_steps — a drug given in steps over the stay (a `first_line` entry's `schedule`, course clock of ADR AD-73; the COPD exacerbation's bronchodilator step-down, Issue #4048)
  prn_bronchodilator.py              is_bronchodilator_due — the respiratory-distress trigger of an as-needed short-acting bronchodilator (Issue #4048)
  chemo_count_dose.py                the dose of a chemotherapy visit that follows that day's neutrophil and platelet counts (GemNabP; Issues #4665, #4689)
  source_control_course.py           the length of an operated stay's antibiotic course after the source control, with its oral step-down and discharge continuation (Issue #4718)
  dose_range.py                      resolve_dose_ranges / resolve_protocol_dose_ranges — a protocol dose range becomes one dose (Issue #3265)
  pediatric_dose.py                  pediatric_order_name / redose_order_for_child / pediatric_dose_text — weight-based doses for children (Issue #2857, #3004); child_dosing / dose_orders_for_child — the age and charted weight a minor's inpatient doses use (Issue #3999)
  route.py                           determine_route — the medication route heuristic (Issue #2295, #3999)
  maintenance_iv_fluid.py            stop of the admission maintenance IV-fluid order (Issue #3409, #3999)
  crystalloid_course.py              end of the AKI crystalloid fluid challenge (Issue #4876)
  volume_gated_orders.py             protocol drugs ordered only while the patient is fluid overloaded (Issue #4887)
  permissive_hypertension.py         permissive-hypertension order window and the antihypertensive hold (Issue #3557, #3999)
  label_dose.py                      within_label — per-country label dose limits (Issue #3012)
  dose_text.py                       StrengthVariant + parse_strength + rewrite_dose — the strength of a dose text by a named variant, the only strength patterns (Issue #4507); the route, phases and course length of a dose text, read by parse_dose_string and the FHIR MAR parser (Issue #4509)
  anticoagulant_reversal.py          anticoagulant_reversal_orders — the reversal of a held home anticoagulant at a bleed admission (Issue #4306)
  medication_course.py               medication_courses + running_order + has_placed_order — the course view of one encounter's orders (Issue #4187)
  audit.py                           AD-60 audit plug-in (per-module) — 7-check lift_firing_proof + basedon_coverage
  _lab_result_timing.py              STAT / routine / night-shift constants (Issue #637)
  _imaging_result_timing.py          scheduling + reporting delay constants (Issue #637)
  _order_placement_timing.py         placement offset constants (Issue #637)
  _state_delay_thresholds.py         hospital-state delay constants (Issue #637)
  reference_data/
    medication_supersede.yaml        class switches + PRN markers read by supersede.py (Issues #2615, #2983)
    insulin_initiation.yaml          starting basal-insulin units/kg (Issues #3462, #3450)
    dose_range_resolution.yaml       which end of a protocol dose range is stated, by unit (Issue #3265)
    pediatric_dosing.yaml            per-drug mg/kg, max mg, minimum age; per-fluid mL/kg, per-country overrides, Holliday-Segar bands, neonatal postnatal-age bands (Issue #2857, #2977, #3012, #3004, #3082, #3063)
    dose_rounding.yaml               the rounding step by dose band, read by dose_rounding.py (Issue #5344)
    label_dose_limits.yaml           per-country label dose, doses a day, daily max read by label_dose.py (Issue #3012)
    anticoagulant_reversal.yaml      reversal classes, PCC INR bands, andexanet regimens read by anticoagulant_reversal.py (Issue #4306)
    admission_order_sets.yaml        supportive order types that are ward care in the admission order set (Issue #3242)
    maintenance_iv_fluid.yaml        when the maintenance IV-fluid order is stopped, read by maintenance_iv_fluid.py (Issue #3409)
    crystalloid_course.yaml          how long the AKI crystalloid fluid challenge lasts and what ends it early, read by crystalloid_course.py (Issue #4876)
    volume_gated_orders.yaml         the gate names, the order hour and when the course ends, read by volume_gated_orders.py (Issue #4887)
    permissive_hypertension_hold.yaml  antihypertensives held during permissive hypertension while SBP is below the limit, read by permissive_hypertension.py (Issue #3557)
    calvert_dosing.yaml              Calvert formula constant and estimated-GFR cap read by absolute_dose.calvert_dose (Issue #4292)
    prn_bronchodilator_trigger.yaml  respiratory-distress trigger and minimum interval of an as-needed short-acting bronchodilator, read by prn_bronchodilator.py (Issue #4048)
  SPEC.md                            specification of the order module (as implemented)
```

The module has **no `enricher.py`** — order placement is called
imperatively by every encounter simulator, not through
`register_builtin_enrichers`. The exceptions are
`discontinue_flip.py` and `supersede.py` (see below).

## Enricher wiring

Order placement is not an enricher — it is called imperatively.
`discontinue_flip.enrich_discontinue_flip` IS registered in
[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) as
`discontinue_flip` (stage `POST_ENCOUNTER`, order `91`, always
enabled, no `ENRICHER_SEED_OFFSETS` entry because it draws no RNG),
and `supersede.enrich_supersede_orders` is registered as
`supersede_orders` (stage `POST_ENCOUNTER`, order `91` — sorted by
name after `discontinue_flip` — always enabled, RNG-free).
The `audit.py` module is registered with the audit framework
(`register_audit_module`) at import time under the name
`order_service_request`, as the third AD-60 per-module plug-in.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | Calls `place_admission_orders` (which classifies `supportive[]` via `classify_inpatient_supportive` internally) + `place_imaging_orders` + `enrich_medication_order`. |
| Emergency encounter | [`clinosim/simulator/emergency.py`](../../simulator/emergency.py) | `classify_encounter_treatment` for `treatment[]`, `enrich_medication_order`, the visit's RNG for ED labs, `pediatric_order_name` for children's treatment / discharge doses. |
| Outpatient encounter | [`clinosim/simulator/outpatient.py`](../../simulator/outpatient.py) | `enrich_medication_order` (incl. chemo `cycle_orders`); its labs draw from the visit's RNG. |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | `place_daily_lab_orders` + `place_imaging_orders`, plus `classify_encounter_treatment` / `classify_escalation_treatment` for treatment and escalation orders. |
| Unknown-condition walkthrough | [`clinosim/simulator/unknown_condition.py`](../../simulator/unknown_condition.py) | `calculate_result_time_from_state` for its lab results. |
| Lab pipeline | [`clinosim/simulator/lab_pipeline.py`](../../simulator/lab_pipeline.py) | Draws specimen, noise and technician from the stay's RNG through the observation engine, and `calculate_result_time_from_state` for result times. |
| F4 memo replay | [`clinosim/simulator/_dispatch.py`](../../simulator/_dispatch.py) | `replay_order_to_state` on the cache-hit path. |
| Medication pipeline | [`clinosim/simulator/medication_pipeline.py`](../../simulator/medication_pipeline.py) | Uses `enrich_medication_order` + `parse_dose_string` to build MedicationRequest/MedicationAdministration inputs. |
| FHIR ServiceRequest / DiagnosticReport builders | [`labs/service_request.py`](../output/fhir_r4/labs/service_request.py), [`labs/diagnostic_report.py`](../output/fhir_r4/labs/diagnostic_report.py) | Read `load_panel_definitions()` + each Order's `panel_key`; the SR builder owns the `SR_ID_PREFIX` / `PLACER_ORDER_NUMBER_SYSTEM` constants that `audit.py` cross-verifies. |

## Testing

```bash
pytest tests/unit -k "order or panel_grouping or treatment_classifier" -q
pytest tests/integration -k "order or lab_pipeline" -q
clinosim audit run -d <cohort_dir> --module order_service_request   # AD-60 axis run
```

The `audit run --module order_service_request` command exercises the seven
`lift_firing_proof` equality checks + the `basedon_coverage`
clinical-axis gate documented in the [`audit.py`](audit.py) module
docstring; a green audit run is the load-bearing verification for
this module.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
