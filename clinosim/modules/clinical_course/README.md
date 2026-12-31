# `clinosim.modules.clinical_course` — trajectory archetype + daily-directive engine

## Purpose

Owns the day-scale clinical trajectory: chooses one of the disease
YAML's `course_archetypes` (e.g. `smooth_recovery`,
`gradual_deterioration`, `sudden_deterioration`,
`treatment_resistant`) at admission time, evaluates the day-by-day
`StateChangeDirective` that
[`clinosim.modules.physiology`](../physiology/README.md) applies to
the state vector, evaluates complications with disease-scoped risk
conditions, and adjusts trajectory for diagnosis-effectiveness
feedback. Where `physiology` decides "what the state means right
now", `clinical_course` decides "how the state should move over
the next day".

## Scope

- **In scope**: `sample_archetype` (YAML archetype probabilities —
  or the built-in fallback table — + severity-tier multipliers +
  per-disease `archetype_modifiers` patient-risk adjustments,
  everything normalised through
  `normalize_probabilities(fallback="raise")`);
  `get_daily_directive` (trajectory interpolation with age-based
  speed / time stretch, treatment-sensitivity recovery scaling,
  immune-reactivity amplitude modulation and optional daily noise);
  `evaluate_complications` (per-complication onset window, parent
  cascade, per-day probability and `risk_factors` multipliers resolved
  by `_evaluate_risk_condition` against the vocabulary in
  `complication_risk_conditions.py` — age / sex / severity /
  immobility / state-variable thresholds / ICD aliases / stay-context
  conditions, Issue #2093); `compute_diagnosis_effectiveness` +
  `apply_diagnosis_modifier` (diagnosis-driven correction back into
  the trajectory); `natural_recovery_directive` (small baseline
  innate-recovery directive added to the archetype directive every
  day); load-time validators for the `course_archetypes`,
  `archetype_modifiers` and `complications[].risk_factors` sections
  of disease YAMLs; the **complication vocabulary** read by the
  simulator, document, output, observation and validator: the event schema
  (`complications.py`: `build_complication`, `complication_names`,
  `normalized_complications`, `normalize_complication`), the coded diagnosis
  of a complication (`complication_dx.py`) and the delirium derived from a
  persistent reduced level of consciousness (`delirium.py`; Issues #3991, #3519,
  #3673), and the display label of a complication token
  (`complication_labels.py`, Issue #3992); the sustained effects of a
  complication (`sustained_complication.py`) and the terminal course before an
  in-hospital death (`terminal_course.py`), moved from `clinosim/simulator/`
  (Issue #4188).
- **Out of scope**: state-vector semantics + coupling
  ([`clinosim.modules.physiology`](../physiology/README.md)); disease
  YAML schema itself
  ([`clinosim.modules.disease`](../disease/README.md)); encounter
  timeline ([`clinosim.modules.encounter`](../encounter/README.md));
  daily loop mechanics
  ([`clinosim.simulator.daily_loop`](../../simulator/daily_loop.py)).

## Public API

`__init__.py` is empty; consumers import from `engine.py` and from the
non-underscore submodules named below:

```python
from clinosim.modules.clinical_course.engine import (
    sample_archetype,                # (severity, profile, rng, protocol_archetypes=None, protocol_modifiers=None, patient=None) -> archetype_name
    get_daily_directive,             # (archetype_name, day, profile, protocol_archetypes=None, age=70, rng=None, time_scale=1.0) -> StateChangeDirective
    course_time_scale,               # (disease_id, severity) -> float — calibrated course speed (Issue #3931)
    evaluate_complications,          # (day, state, patient, complications, active_complications, rng, severity="moderate", context=None) -> list[dict]
    compute_diagnosis_effectiveness, # (working_diagnosis, ground_truth_disease, diagnosis_confidence, day, diagnostic_difficulty=0.3) -> float
    apply_diagnosis_modifier,        # (directive, effectiveness, current_volume=0.0, current_ph=0.0, current_glucose=0.0) -> StateChangeDirective — a toward-zero variable is judged by its own value (Issue #4545)
    natural_recovery_directive,      # (day, disease_id, severity, profile, treatment_effectiveness=1.0, time_scale=1.0, current_volume=0.0) -> StateChangeDirective — the volume term moves current_volume toward 0, not past it (Issue #4545)
    validate_complication_risk_factors,  # (disease_id, complications, *, source="") -> None — fail-loud vocabulary check naming file and key path
    is_supported_risk_condition,     # (condition) -> bool — a name that evaluates (not unknown, not planned)
    RISK_FACTOR_PREDICATES,          # PredicateRegistry — the risk-factor vocabulary in resolution order (Issue #4488)
    planned_risk_factor_report,      # () -> dict[str, int] — planned (always-False) names and their YAML entry counts
    validate_course_archetypes,      # (disease_id, course_archetypes) -> None — fail-loud check of the `course_archetypes[].trajectory[]` state-variable keys (called by the disease protocol at load)
    validate_archetype_modifiers,    # (disease_id, modifiers, archetype_names, *, source="") -> None — fail-loud check of a disease's `archetype_modifiers`, naming file and key path
    FALLBACK_PROBABILITIES,          # dict[str, float] — generic severity-archetype probabilities (reference_data/fallback_archetypes.yaml)
)
from clinosim.modules.clinical_course.complication_risk_conditions import (
    ComplicationContext,             # stay context (drugs / devices / procedures) for context risk factors
    DRUG_CLASSES,
)
from clinosim.modules.clinical_course.modifier_conditions import (
    SEVERITY_MODIFIER_PREDICATES,    # PredicateRegistry — the severity-modifier vocabulary (facts: a person record; Issue #4489)
    ARCHETYPE_MODIFIER_PREDICATES,   # PredicateRegistry — the archetype-modifier vocabulary (facts: ArchetypeFacts(profile, patient))
    PERSON_CONDITIONS,               # frozenset[str] — the patient-level names that evaluate on a person record
    evaluate_person_condition,       # (condition, person) -> bool — planned and unknown names are False
)
from clinosim.modules.clinical_course.complications import (
    SOURCES,                         # the accepted `source` values of a complication entry
    build_complication,              # (name, onset_day, onset_datetime, source) -> dict — the one constructor of an entry
    normalize_complication,          # (entry) -> dict — str or dict -> canonical entry
    normalized_complications,        # (entries) -> list[dict]
    complication_names,              # (entries) -> list[str] — the plain names
)
from clinosim.modules.clinical_course.complication_dx import (
    complication_diagnoses,          # (complications, stay_codes, chronic_codes=(), disease_id="") -> (entries, carried): dated `working_diagnoses` entries of the coded complications
    complication_diagnosis_code,     # (token, disease_id="", stay_codes=()) -> internal diagnosis code or ""
    complication_diagnosis_codes,    # () -> token -> code table
    diagnosis_category,              # (code) -> 3-character category
    non_diagnosis_tokens,            # () -> tokens that name no disease
    pending_tokens,                  # () -> tokens awaiting a code
    WORKING_DIAGNOSIS_SOURCE,        # provenance of a complication's working_diagnoses entry
    ComplicationDiagnosisCodes,      # model of reference_data/complication_diagnosis_codes.yaml
)
from clinosim.modules.clinical_course.complication_labels import (
    complication_label,              # (name, lang) -> str — display label of a complication token: requested language, then English, then the humanised token (Issue #3992)
)
from clinosim.modules.clinical_course.delirium import (
    derive_delirium,                 # (vitals, susceptibility, admission_datetime, existing=()) -> entry or None
    has_delirium,                    # (complication_names) -> bool
    delirium_code,                   # () -> ICD-10-CM / ICD-10 code of a delirium
    delirium_token_code,             # (token) -> code or ""
    load_delirium_rules,                  # () -> DeliriumRules (reference_data/delirium_derivation.yaml)
)
from clinosim.modules.clinical_course.complication_entry import (
    validate_complication_entries,   # (disease_id, entries, *, source="") -> None — fail-loud shape check of a protocol's complication blocks, entries untouched (Issue #4138)
    ComplicationEntry,               # model of one complication block (extra="forbid", strict; nested ComplicationRiskFactor / SustainedEffectSpec)
    SustainedEffectSpec,             # model of one `sustained_state` entry (read by sustained_complication.py)
)
from clinosim.modules.clinical_course.complication_actions import (  # moved from simulator/ (Issue #4145); RNG-free
    load_complication_action_rules,       # () -> ComplicationActionRules (reference_data/complication_actions.yaml)
    canonical_action,                # (action) -> the canonical spelling of a complication action
    antibiotic_actions_of, airway_actions_of, treatment_actions_of, stop_actions_of,  # (complication) -> executed action keys
    regimen_protocol_id,             # (action, complication_name) -> protocol id of the empirical regimen or None
    first_line_antibiotics,          # (first_line_block, country_key) -> antibiotic entries of a first line
    treatment_candidates,            # (action, country_key, severity=None, recurrence_risk=False) -> regimen entries
    treatment_severity, has_recurrence_risk, renal_decision, step_down_candidates, candidates_in,
    dose_reduction_rule, reduced_dose,  # label dose reductions (edoxaban, Issue #3896)
    with_reduced_dose,               # (entry, weight_kg: () -> float, active_drugs) -> entry with the reduced dose, no authored dose text (Issue #4252)
    is_therapeutic_anticoagulant_order, oral_switch_start, stop_parenteral_course_at,
    complication_discharge_specs, held_home_anticoagulants, complication_stopped_antibiotic_classes,  # discharge
    held_antithrombotics,            # (orders) -> anticoagulants / antiplatelets a bleed held and nothing restarted (Issue #4294)
    stop_action_of_marker,           # (order) -> the stop action whose marker it is, from `Order.stop_action`, or None (Issue #4337)
    discharge_held_antithrombotics,  # (orders) -> (drug, reason phrase) of the held antithrombotics whose hold is kept at discharge (Issue #4337)
    is_hold_marker,                  # (order) -> whether a stop marker holds its drug for a bleed: `complication_hold`, or an archetype stop naming such an action (Issue #4429)
    complication_held_classes,       # (marker) -> (held classes, spared classes) of a complication hold / stop marker (Issue #4385)
    has_complication_hold_on,            # (orders, order, bleed_hold=None) -> whether a complication hold / stop marker dated before a medication order holds its class (Issue #4385) or the stay's intracranial-bleed hold rules it out (Issue #4457)
    declares_withheld_anticoagulation, is_intracranial_hemorrhage, complication_note_entry,
    ComplicationActionRules, TreatmentAction, RecurrenceRisk,  # models of the YAML
    CountedCriteria, DoseReduction,  # a dose_reductions rule: the counted ("at least N of") criteria and the protocols it is limited to (Issue #4251)
    reduced_home_dose,               # (med, weight_kg, active_drugs, *, protocol, patient, admission_datetime, home_creatinine, results, at) -> the rule's dose of a continued home medication, or None (Issue #4303)
)
from clinosim.modules.clinical_course.discharge_criteria import (  # Issue #4142; RNG-free
    DISCHARGE_CRITERIA,              # tuple[DischargeCriterion, ...] — the named discharge criteria, in evaluation order
    DischargeCriterion,              # (name, blocks_release(inputs) -> bool, keeps_at_ceiling(inputs, los_ceiling) -> bool)
    DischargeInputs,                 # the values of one hospital day the criteria read, built once by the day loop
)
from clinosim.modules.clinical_course.complication_handlers import (  # Issue #4183
    COMPLICATION_ACTION_HANDLERS,    # tuple[ComplicationActionHandler, ...] — the complication action kinds, in run order
    run_complication_handlers,       # (event, ctx) -> None — run every handler that applies, in order (one call runs every kind since Issue #4185)
    complication_discharge_effects,  # (orders, patient, country, *, discharge_datetime, weight_kg, active_drugs) -> ComplicationDischargeEffects — the handlers' discharge consequences, combined in order (Issue #4201)
)
from clinosim.modules.clinical_course.complication_handlers.context import (
    ComplicationActionHandler,       # (kind, order, applies(entry) -> bool, run(event, ctx) -> None, discharge_effects=None; Issue #4201)
    ComplicationDischargeContribution,  # Protocol of a handler's discharge_effects (same arguments as complication_discharge_effects)
    ComplicationActionEvent,         # (entry, onset, day) — one triggered complication; entry is the protocol dict
    ComplicationActionContext,       # Protocol the simulator implements: orders, intubated, airway_escalation_allowed(), start_oxygen_support(kind, at), secure_airway(at), trigger_icu(day); since Issue #4182 also encounter_id, patient_id, country, attending_id, running(drug), running_medication_names(), gate_medication_orders(orders, at, accepted), chart(orders); since Issue #4184 also still_running(drug), dvt_prophylaxis_planned, protocol_drugs, log_safety_skip(entry); since Issue #4185 also patient, admission_datetime, lab_results, active_complications, principal_icd_code, encounter_weight_kg(), creatinine_clearance(at), gate_medication_orders_against(orders, at, active); since Issue #4179 also decide_doses_at_placement(orders); since Issue #4457 also bleed_hold, record_bleed_hold(stop_action, at)
    OXYGEN_SUPPORT_NIV,              # the start_oxygen_support kind of non-invasive ventilation
    TREATMENT_ORDER,                 # 20 — the order of the treatment / stop handler (Issue #4182; a handler since Issue #4185)
)
from clinosim.modules.clinical_course.complication_handlers.stop_orders import (  # Issue #4184; draws nothing
    complication_stop_orders,        # (ctx, day, complication, action, onset) -> list[Order] — the DISCONTINUE markers of a stop action (returned, not added)
    log_anticoagulation_withhold,    # (ctx, regimen_action, onset, reason_key, complication, blocker, stopped_on_day) -> None — the withheld anticoagulant in the safety-skip log
    localize_complication_name,      # (complication, lang) -> str — the complication's display name of an order intent or note
)
from clinosim.modules.clinical_course.sustained_complication import (  # moved from simulator/ (Issue #4188); RNG-free
    SustainedHold,                   # the amount of one state variable a complication holds (spec, reference, held, days)
    sustained_specs,                 # (complication) -> {variable: SustainedEffectSpec} of its `sustained_state`
    start_holds,                     # (complication, state) -> {variable: SustainedHold} at the onset; counts clinical_course.sustained.started
    inflammation_push_hold,          # (level) -> SustainedHold of the inflammation a complication adds (Issue #3838)
    advance_holds,                   # (state, holds) -> None — one day: move every hold to its target, drop released ones; counts clinical_course.sustained.advanced
)
from clinosim.modules.clinical_course.terminal_course import (  # moved from simulator/ (Issue #4188)
    terminal_state,                  # (state) -> the state at death (no axis better than the terminal bounds)
    apply_terminal_course,           # (vitals, state_history, patient, *, disease_id, death_time, rng, stay_oxygen=None) -> None — the final hours; the noise is drawn from the stay's `rng`
    drop_results_after_death,        # (orders, lab_results, death_time) -> None — no lab order or result after the death (Issue #3280)
    drop_orders_after_death,         # (orders, death_time) -> None — no order of any kind after the death (Issue #4039)
    drop_cultures_after_death,       # (orders, microbiology, death_time) -> None — no culture reported after the death, its order cancelled (Issue #4420)
)
from clinosim.modules.clinical_course.complication_monitoring import (  # Issue #4175; RNG-free
    record_complication_resolutions, # (occurred, entries, held, day) -> None — records resolution_day / duration_days of a declared course no longer held; counts clinical_course.complication.resolved
    complications_monitored_on,      # (entries, occurred, day) -> list[dict] — the entries whose monitoring_labs are drawn that morning; counts clinical_course.complication.monitored
)
```

`terminal_course` also gives the enrichers that run after a stay the death rule of reported results (Issue #4448): `record_death_time(record) -> datetime | None` (the `patient.death_datetime` of a deceased record) and `drop_reports_after_death(orders, reports, death_time, *, reported_at, order_id, counter) -> None` (a report timed after the death is removed and its order cancelled; draws nothing). The `hai` enricher applies it to its cultures and the `imaging` enricher to its reports.

### Adding a discharge criterion

The reasons that block an inpatient's early release or keep the patient at the stay ceiling are the entries of `DISCHARGE_CRITERIA` in `discharge_criteria.py`; the day loop releases a patient early only when no entry blocks release and the state-based gate (`_check_discharge_ready`) is met, and keeps the patient one more day at the ceiling when the gate's own state check (`extend_stay_for_symptoms`) or any entry keeps them. To add a reason, write its two functions in the module that owns it (`<reason>_blocks_release(...)` and `<reason>_keeps_at_ceiling(..., los_ceiling, ...)`, with narrow explicit arguments, side-effect free and drawing nothing), add one `DischargeCriterion(name, blocks_release, keeps_at_ceiling)` entry that reads its arguments from `DischargeInputs`, and, when the reason needs a value the loop does not pass yet, add a field to `DischargeInputs` and fill it where the loop builds it (`simulator/daily_loop.py`, with a `discharge.held.<name>` fired counter next to the value). The owner module must not import the simulator. Entries are evaluated in list order and the evaluation stops at the first that keeps the patient; a criterion whose keep check counts a fired counter (the findings cap) goes last so that counter is unchanged. Pin the new reason with a row of `tests/unit/simulator/test_discharge_decision_characterization.py` and unit tests of its functions.

### Adding a complication action kind

A complication that needs no new action kind (the block and the two table rows) is the recipe [`docs/recipes/complication.md`](../../../docs/recipes/complication.md).

For every complication triggered on an inpatient day, the day loop (`simulator/daily_loop.py::_apply_complications`) applies the state impact, the sustained holds, the complication record and the lowered consciousness, and then calls `run_complication_handlers`: every entry of `COMPLICATION_ACTION_HANDLERS` whose `applies(entry)` is true runs, in `order` (antibiotic 10, treatment or stop 20, non-invasive ventilation 30, airway 40, ICU transfer 50, AKI drug cancellation 60; every kind is an entry since Issue #4185). To add a kind, write one file in `complication_handlers/` with its `applies` and `run` and a `ComplicationActionHandler(kind, order, applies, run)`, and add it to the list at the `order` where it must run. A handler reads and changes the stay only through `ComplicationActionContext`; when it needs a capability the context does not have, add the method to the Protocol and implement it in the simulator's context (`daily_loop.py::_StayComplicationActions`). A handler never imports the simulator; a draw it needs is made on the stay's RNG through a method of the context (`chart` does the staff draw of its doses). Pin it with a unit test over a fake context (`tests/unit/modules/clinical_course/test_complication_handlers_4183.py`) and a corpus scenario that fires its counter.

When the kind's actions carry over to the discharge prescription (a drug continued, a class ruled out, a held home drug that needs a decision), give its handler a `discharge_effects` function (`ComplicationDischargeContribution`) that returns a `ComplicationDischargeEffects` (`clinosim/types/complication_discharge.py`) computed from the stay's orders. At discharge `simulator/inpatient.py::_finalize_discharge` calls `complication_discharge_effects`, which combines the contributions in `order`, and passes the value to `build_discharge_rx(complication_effects=)` unchanged (Issue #4201); the simulator is not edited. The treatment / stop handler (20) is the one contributor today.

## Determinism

- No sub-seed offset in `ENRICHER_SEED_OFFSETS`. All entry points
  are pure with respect to the `rng` argument the caller provides;
  the encounter simulator (`inpatient.py`) passes the stay's RNG.
- Archetype selection uses `rng.choice(names, p=weights)` with
  `normalize_probabilities(fallback="raise")` — a zero-sum weight
  vector raises rather than silently biasing the draw.
- Daily-directive interpolation is deterministic in
  `(archetype, day, age, profile)` when `rng` is `None`. When the
  caller passes `rng` (the daily loop always does), every trajectory
  variable draws proportional noise plus a ~10% "bump day"
  perturbation; iteration order over `TRAJECTORY_STATE_VARS` is
  load-bearing for RNG reproducibility.
- `evaluate_complications` draws one `rng.random()` per eligible
  (not yet active, in onset window, parent satisfied) complication.

## Dependencies

- `clinosim.modules._shared` — `normalize_probabilities`
  (with `fallback="raise"`), `get_attr_or_key` (`terminal_course.py`).
- `clinosim.modules.observation.hemolysis_redraw` — `is_hemolyzed` (`stay_risk_conditions.py`).
- `clinosim.modules.order.medication_course` — `medication_courses_in_time_order` (lazy import in `complication_actions.py`).
- `clinosim.modules.prophylaxis` — `is_prophylaxis_ended_by_anticoagulation` (lazy import in `complication_handlers/stop_orders.py`).
- `clinosim.modules.clinical_course._archetype_modifiers` —
  per-archetype / per-severity multiplier constants
  (Issue #637 refactor).
- `clinosim.modules.clinical_course._clinical_course_thresholds` —
  residual thresholds not covered by `_archetype_modifiers.py`
  (Issue #637 refactor).
- `clinosim.modules.clinical_course.complication_risk_conditions` —
  complication risk-factor vocabulary + `ComplicationContext`
  (Issue #2093).
- `clinosim.modules.physiology.engine` — `canonical_state_vars`.
- `clinosim.types.clinical` — `StateChangeDirective`.
- `clinosim.types.patient` — `PatientPhysiologicalProfile`.
- `clinosim.datafiles` — `load_data_yaml` (the two complication YAMLs).
- `clinosim.locale.loader` / `clinosim.locale.table` — `load_narrative_complications`, `LocalizedTable` (`complication_labels.py`, lazy import; the table `locale/shared/narrative_complications.yaml`).
- `clinosim.modules.disease.protocol` — `load_all_disease_protocols`
  (lazy import in `complication_dx._table()`, to check that a
  `protocol_codes` entry names a protocol that declares the token).
- `numpy` — `np.random.Generator`; `yaml`.
- `clinosim.modules.disease.reference_ids` — `disease_yaml_path` (lazy import in `complication_entry.validate_complication_entries`, to name the file of a rejected block).
- `clinosim.modules.clinical_course.complication_actions` (Issue #4145) — `clinosim.codes.drugs` (`drug_classes`, `drug_key`, `all_drug_ids`), `clinosim.codes.valuesets` (`has_condition`, lazy), `clinosim.fired_counters` (`count`), `clinosim.modules._shared` (`COMPLICATION_TREATMENT_ORDER_ID_MARKER`), `clinosim.modules.order.stop_marker` (`STOP_REASON_COMPLICATION_HOLD`, `STOP_REASON_COMPLICATION_STOP`, `is_complication_hold`, `is_stop_marker`, `stopped_drug`), `clinosim.modules.drug_safety` (`active_medications`, Issue #4191), `clinosim.modules.order.absolute_dose` (`is_continuous_infusion`, lazy), `clinosim.modules.disease.protocol` (`load_disease_protocol`, lazy), `clinosim.locale.i18n` (`t`, lazy), `clinosim.types.encounter` (`Order`), `clinosim.types.drug_safety` (`SafetySkipEntry`, `SafetyVerdict`, lazy).
- `clinosim.modules.clinical_course.discharge_criteria` (Issue #4142) — `clinosim.modules.critical_care.discharge_holds` (`ventilation_blocks_release`, `ventilation_keeps_at_ceiling`, `vasoactive_support_blocks_release`, `vasoactive_support_keeps_at_ceiling`), `clinosim.modules.observation.ventricular_rate` (`ventricular_rate_blocks_release`, `ventricular_rate_keeps_at_ceiling`), `clinosim.modules.renal.aki_response` (`AkiCourse`, `findings_unresolved_blocks_release`, `findings_unresolved_keeps_at_ceiling`), `clinosim.types.encounter` (`OrderResult`, `VitalSignRecord`).
- `clinosim.modules.clinical_course.complication_handlers.antibiotic` (Issue #4182) — `clinosim.modules.clinical_course.complication_actions` (`antibiotic_actions_of`, `load_complication_action_rules`, `first_line_antibiotics`, `regimen_protocol_id`), `clinosim.modules.clinical_course.complication_labels` (`complication_label`, lazy), `clinosim.modules.order.engine` (`protocol_medication_orders`, lazy), `clinosim.modules.order.stop_marker` (`is_stop_marker`), `clinosim.modules.disease.protocol` (`load_disease_protocol`, lazy), `clinosim.modules._shared` (`sanitize_id_token`), `clinosim.codes.drugs` (`protocol_drug_name`), `clinosim.locale.i18n` (`t`), `clinosim.fired_counters` (`count`), `clinosim.types.encounter` (`Order`).
- `clinosim.modules.clinical_course.complication_handlers.stop_orders` (Issue #4184) — `clinosim.modules.prophylaxis.engine` (`dvt_regimen`, lazy), `clinosim.modules.order.stop_marker` (`is_stop_marker`, `stop_marker_order`), `clinosim.modules.order.medication_course` (`running_order`, Issue #4180), `clinosim.modules.clinical_course.complication_actions` (`load_complication_action_rules`, `complication_note_entry`, `treatment_candidates`), `clinosim.modules.clinical_course.complication_labels` (`complication_label`, lazy), `clinosim.modules._shared` (`COMPLICATION_ANTICOAGULATION_WITHHELD_RULE`), `clinosim.codes.drugs` (`drug_classes`, `get_drug`, `protocol_drug_name`, `is_same_drug`), `clinosim.countries` (`country_code`), `clinosim.locale.free_text` (`localize_drug_name`), `clinosim.locale.i18n` (`t`), `clinosim.fired_counters` (`count`), `clinosim.types.encounter` (`Order`, `OrderType`), `clinosim.types.drug_safety` (`SafetySkipEntry`, the context).
- `clinosim.modules.clinical_course.complication_handlers.treatment` (Issue #4185) — `clinosim.modules.clinical_course.complication_actions` (`load_complication_action_rules`, `complication_note_entry`, `declares_withheld_anticoagulation`, `dose_reduction_rule`, `has_recurrence_risk`, `is_intracranial_hemorrhage`, `is_therapeutic_anticoagulant_order`, `oral_switch_start`, `reduced_dose`, `renal_decision`, `step_down_candidates`, `stop_actions_of`, `stop_parenteral_course_at`, `treatment_actions_of`, `treatment_candidates`, `treatment_severity`), `clinosim.modules.clinical_course.complication_handlers.stop_orders` (`complication_stop_orders`, `localize_complication_name`, `log_anticoagulation_withhold`), `clinosim.modules.order.engine` (`protocol_medication_orders`, lazy), `clinosim.modules.order.stop_marker` (`is_stop_marker`, `stopped_drug`), `clinosim.modules._shared` (`COMPLICATION_TREATMENT_ORDER_ID_MARKER`, `sanitize_id_token`), `clinosim.codes.drugs` (`drug_classes`, `protocol_drug_name`), `clinosim.locale.free_text` (`localize_drug_name`), `clinosim.locale.i18n` (`t`), `clinosim.fired_counters` (`count`), `clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`), `clinosim.types.patient` (`PatientProfile`, the context).
- `clinosim.modules.clinical_course.complication_handlers` (Issue #4183) — `clinosim.modules.critical_care.oxygen_course` (`load_oxygen_course_rules`, the NIV start action), `clinosim.modules.clinical_course.complication_actions` (`airway_actions_of`), `clinosim.codes.drugs` (`has_drug`), `clinosim.fired_counters` (`count`), `clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`).

- `clinosim.modules.clinical_course.complication_handlers.stop_orders` (Issue #4184) — `clinosim.modules.prophylaxis.engine` (`dvt_regimen`, lazy), `clinosim.modules.order.stop_marker` (`is_stop_marker`, `make_stop_marker`, `make_stop_order_id`), `clinosim.modules.clinical_course.complication_actions` (`load_complication_action_rules`, `complication_note_entry`, `treatment_candidates`), `clinosim.modules.clinical_course.complication_labels` (`complication_label`, lazy), `clinosim.modules._shared` (`COMPLICATION_ANTICOAGULATION_WITHHELD_RULE`), `clinosim.codes.drugs` (`drug_classes`, `get_drug`, `protocol_drug_name`, `is_same_drug`), `clinosim.countries` (`country_code`), `clinosim.locale.free_text` (`localize_drug_name`), `clinosim.locale.i18n` (`t`), `clinosim.fired_counters` (`count`), `clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`), `clinosim.types.drug_safety` (`SafetySkipEntry`, the context).
- `clinosim.modules.clinical_course.complication_handlers.treatment` (Issue #4185) — `clinosim.modules.clinical_course.complication_actions` (`load_complication_action_rules`, `complication_discharge_specs`, `complication_note_entry`, `complication_stopped_antibiotic_classes`, `held_home_anticoagulants` (the discharge effects, Issue #4201), `declares_withheld_anticoagulation`, `dose_reduction_rule`, `has_recurrence_risk`, `is_intracranial_hemorrhage`, `is_therapeutic_anticoagulant_order`, `oral_switch_start`, `reduced_dose`, `renal_decision`, `step_down_candidates`, `stop_actions_of`, `stop_parenteral_course_at`, `treatment_actions_of`, `treatment_candidates`, `treatment_severity`), `clinosim.modules.clinical_course.complication_handlers.stop_orders` (`complication_stop_orders`, `localize_complication_name`, `log_anticoagulation_withhold`), `clinosim.modules.order.engine` (`protocol_medication_orders`, lazy), `clinosim.modules.order.stop_marker` (`is_stop_marker`, `stopped_drug`), `clinosim.modules._shared` (`COMPLICATION_TREATMENT_ORDER_ID_MARKER`, `sanitize_id_token`), `clinosim.codes.drugs` (`drug_classes`, `protocol_drug_name`), `clinosim.locale.free_text` (`localize_drug_name`), `clinosim.locale.i18n` (`t`), `clinosim.fired_counters` (`count`), `clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`), `clinosim.types.patient` (`PatientProfile`, the context), `clinosim.types.complication_discharge` (`ComplicationDischargeEffects`, Issue #4201).
- `clinosim.modules.clinical_course.complication_handlers` (Issue #4183) — `clinosim.modules.critical_care.oxygen_course` (`load_oxygen_course_rules`, the NIV start action), `clinosim.modules.clinical_course.complication_actions` (`airway_actions_of`), `clinosim.codes.drugs` (`has_drug`), `clinosim.fired_counters` (`count`), `clinosim.types.encounter` (`Order`, `OrderStatus`, `OrderType`), `clinosim.types.complication_discharge` (`ComplicationDischargeEffects`, Issue #4201).
- `clinosim.modules.clinical_course.sustained_complication` and `clinosim.modules.clinical_course.terminal_course` (Issue #4188) — `clinosim.modules.clinical_course.complication_entry` (`SustainedEffectSpec`), `clinosim.modules.clinical_course.engine` (`load_treatment_response_rules`, lazy), `clinosim.modules.physiology.engine` (`apply_state_delta`, `derive_observed_vitals`), `clinosim.modules.critical_care.oxygen_course` (`OxygenCourse`, `load_oxygen_course_rules`, `round_oxygen_flow`), `clinosim.modules.critical_care.oxygen_therapy` (`o2_for`, `o2_target`, `spo2_on_oxygen`), `clinosim.modules.observation.avpu` (`avpu_from_state`), `clinosim.modules.observation.pediatric_ranges` (`age_in_completed_months`), `clinosim.modules.clinical_course._clinical_course_thresholds` (the seven `TERMINAL_*` constants), `clinosim.fired_counters` (`count`), `clinosim.types.clinical` (`PhysiologicalState`), `clinosim.types.encounter` (`Order`, `OrderResult`, `OrderStatus`, `OrderType`, `VitalSignRecord`), `clinosim.types.patient` (`PatientProfile`).
- `clinosim.modules.clinical_course.complication_monitoring` (Issue #4175) — `clinosim.fired_counters` (`count`).
- `clinosim.modules.clinical_course.complication_actions` (Issue #4251, the counted criteria of `dose_reductions`) — `clinosim.modules.renal.aki_response` (`load_aki_response_rules`, the creatinine lab name, lazy), `clinosim.modules.observation.pediatric_ranges` (`age_in_completed_months`, lazy), `clinosim.modules.disease.reference_ids` (`known_disease_ids`, lazy, to check a rule's `protocols`).
- `clinosim.modules.clinical_course.complication_actions` (Issue #4303, the dose of a continued home medication) — `clinosim.modules.order.engine` (`parse_dose_string`, lazy, to compare the rule's dose with the home dose).
- `clinosim.modules.clinical_course.complication_handlers.treatment` (Issue #4181) — also `clinosim.modules.drug_safety` (`active_medications`, the home medication names the gate counts as active).
- `clinosim.modules.clinical_course.terminal_course` (Issue #4420, `drop_cultures_after_death`) — `clinosim.modules.observation.microbiology` (`specimen_for_order`), `clinosim.types.microbiology` (`MicrobiologyResult`).

## Constants and configuration

- Reference YAML validated by model `_FallbackArchetypes` in
  `engine.py` (`_load_fallback_archetypes`); a malformed
  `fallback_archetypes.yaml` raises at load.
- **Fallback archetype table**
  ([`reference_data/fallback_archetypes.yaml`](reference_data/fallback_archetypes.yaml),
  loaded into `engine._FALLBACK_TRAJECTORIES` /
  `FALLBACK_PROBABILITIES`): six archetypes (`smooth_recovery` 0.55,
  `dip_then_recovery` 0.20, `plateau_then_recovery` 0.10,
  `treatment_resistant` 0.08, `gradual_deterioration` 0.05,
  `sudden_deterioration` 0.02) — the single source of truth for
  baseline probabilities and trajectories when a disease YAML omits
  `course_archetypes`. Severity multiplier logic
  sources baselines here, never re-typing them inline — this
  eliminates the drift risk when the fallback dict is re-tuned.
- **Archetype-shape modifiers** ([`_archetype_modifiers.py`](_archetype_modifiers.py),
  Issue #637):
  - `SEVERE_{GRADUAL,SUDDEN}_DETERIORATION_MULT`,
    `SEVERE_SMOOTH_RECOVERY_MULT`,
    `MILD_{SMOOTH_RECOVERY,GRADUAL_DETERIORATION,SUDDEN_DETERIORATION}_MULT`
    — severity-tier multipliers applied on top of the fallback
    baseline (or the YAML-provided baseline).
  - `AGE_SPEED_FACTOR_BANDS`, `AGE_SPEED_FACTORS` — age-banded
    recovery-speed factor.
  - `AGED_DETERIORATION_AMPLIFIER_BASE` — deterioration amplifier
    baseline for elderly patients.
  - `IMMUNE_REACTIVITY_SCALE` — inflammation amplitude divisor.
  - `TRAJECTORY_NOISE_PROP_SCALE`, `TRAJECTORY_NOISE_FLOOR` — daily
    noise.
- **Residual thresholds** ([`_clinical_course_thresholds.py`](_clinical_course_thresholds.py),
  Issue #637): `ARCHETYPE_PROBABILITY_DEFAULT` /
  `ARCHETYPE_WEIGHT_FLOOR` (default and floor for missing archetype
  probability), bump-day noise, complication defaults,
  diagnosis-effectiveness coefficients, natural-recovery / anemia /
  symptom-axis recovery rates; the seven `TERMINAL_*` constants of the terminal
  course (the terminal-state bounds and the final observation, Issue #2985,
  moved unchanged from `simulator/_daily_loop_thresholds.py`, Issue #4188).
- **Complication risk-factor vocabulary**
  ([`complication_risk_conditions.py`](complication_risk_conditions.py),
  Issue #2093): `PATIENT_CONDITIONS` (the internal value sets in `codes/data/valuesets.yaml`, shared with the severity modifiers), `STATE_ALIASES`,
  `SEVERITY_ALIASES`, `CONTEXT_RESOLVED` (resolved from
  `ComplicationContext`), `CONTEXT_CONDITIONS` (declared but evaluate
  False), `DRUG_CLASSES` (context drug class → catalog drug ids / classes,
  checked with `is_in_drug_class`; Issue #2372). The names are entries of a
  named-predicate registry ([`predicates.py`](predicates.py), Issue #4488):
  `build_risk_factor_registry` registers them in the resolution order and the
  engine holds it as `RISK_FACTOR_PREDICATES`; `CONTEXT_CONDITIONS` are its
  `planned` entries, counted by `planned_risk_factor_report`.
- **Severity- and archetype-modifier vocabularies**
  ([`modifier_conditions.py`](modifier_conditions.py), Issue #4489): the
  condition names of `severity.modifiers` and `archetype_modifiers` are the
  registries `SEVERITY_MODIFIER_PREDICATES` (the patient-level names, the
  patient value sets, the history names and the earlier-stay count of
  `archetype_history_conditions.yaml` (Issue #4676), and
  `RESERVED_INTRINSIC_CONDITIONS` as `planned`) and
  `ARCHETYPE_MODIFIER_PREDICATES` (the comparison on `age`,
  `immune_reactivity`, `treatment_sensitivity`, and the number of earlier
  stays `prior_dka_episodes`; the patient-level names; `anticoagulant_use`;
  the history names of `archetype_history_conditions.yaml`; no `planned` name).
  `clinosim.modules.disease.severity` evaluates its modifiers through this
  module; the risk-factor registry reuses `PERSON_CONDITIONS` and registers the
  same history names (Issue #4676), so a name means one thing in all three. The
  draws the history changes are centred on its measured share
  (`severity_modifier_expectation.yaml`, `risk_factor_expectation.yaml`,
  `archetype_modifier_prevalence.yaml`). The history that precedes the
  simulated window is written at admission by
  [`prior_history.py`](prior_history.py) (`seed_prior_history`, from
  `prior_history_prevalence.yaml`, Issue #4677). The severity of an onset is
  drawn before that, at population time, so a severity modifier on a seeded name
  would read the stays of the simulated window only; no severity modifier may
  name one (a test enforces it, Issue #4715). An entry of
  `prior_history_prevalence.yaml` writes one earlier stay, or `count` of them
  (the ketoacidosis history of three or more episodes), and applies to the
  `countries` it lists, or to every country when it lists none. A value of
  `archetype_modifier_prevalence.yaml` is one share for all countries, or one per
  country; a country that is not listed has share 0.
- **Condition names evaluated by other modules**
  ([`predicates.py`](predicates.py), Issue #4490): `NAMED_CONDITIONS` lists
  the device placement criteria (`devices.yaml`, evaluated by `device`) and
  the review-of-systems `contradicted_by` rules
  (`hpi_pertinent_negatives.yaml`, evaluated by `document`) with their owner,
  kind and file/key; their load checks read the names through
  `named_conditions`. The rules of every condition vocabulary are
  `docs/design-guides/condition-vocabulary-spec.md`.
- **Load-time validators** (`validate_course_archetypes`,
  `validate_archetype_modifiers`, `validate_complication_risk_factors`,
  called from `clinosim/modules/disease/protocol.py`) fail loud when a
  disease YAML uses an unknown trajectory state variable, references an
  unknown archetype name, ships a modifier with a malformed
  `condition` string, or uses an unknown complication risk factor —
  silent-no-op prevention.
- **Complication block shape** (`complication_entry.validate_complication_entries`,
  called from `clinosim/modules/disease/protocol.py` before the risk-factor
  check, Issue #4138): every block of a disease YAML's `complications:` list is
  checked by `ComplicationEntry` (unknown keys, wrong types and `null` values
  fail, naming the file, the block and the key path); the protocol keeps the
  blocks as written, so an absent key still means the engine fallback.

## Directory contents

```
clinosim/modules/clinical_course/
  __init__.py                        empty
  engine.py                          sample_archetype / get_daily_directive / evaluate_complications / diagnosis feedback
  _archetype_modifiers.py            severity + age multiplier constants (Issue #637)
  _clinical_course_thresholds.py     residual threshold constants (Issue #637)
  complication_risk_conditions.py   complication risk-factor vocabulary + ComplicationContext (Issue #2093)
  predicates.py                      named-predicate registry + comparison parser for condition vocabularies (Issue #4488); names evaluated by device / document (Issue #4490)
  stay_risk_conditions.py            complication risk-factor names the stay's own record decides (results so far, medications in effect) and their expected multipliers (Issue #4555)
  modifier_conditions.py             severity-modifier and archetype-modifier vocabularies on the registry (Issue #4489)
  decision_points.py                 the list of decision points (Issue #5361)
  risk_factors.py                    the uniform risk_factors list a decision point compiles and applies (Issue #5361)
  person_attributes.py               loader of the person-attribute declarations: condition names, levels for by tables, chronic code of a level (Issue #5362)
  complications.py       complication-event schema helpers (moved from simulator/, Issue #3991)
  complication_labels.py             complication_label: the display label of a complication token (Issue #3992)
  complication_entry.py              ComplicationEntry: the model of one complication block of a disease protocol (Issue #4138)
  delirium.py            delirium derived from persistent reduced AVPU in a patient with
                         high delirium_susceptibility: complication entry (onset,
                         duration, resolution) and ICD-10-CM / ICD-10 F05 as a
                         secondary diagnosis; no RNG (Issue #3519)
  complication_dx.py     in-hospital complications that name a diagnosis become dated
                         `working_diagnoses` entries (the complication's own onset,
                         skipping codes the stay already carries), emitted as secondary
                         encounter-diagnosis Conditions; a skipped complication is kept
                         on `clinical_diagnosis.carried_complications` with the code that
                         carries it (Issue #3905); table in
                         `reference_data/complication_diagnosis_codes.yaml`; no RNG
                         (Issue #3673). Every complication token a protocol can fire is
                         coded or a `non_diagnosis` event (guard test; `pending` is empty
                         and holds a new disease-like token until it is coded);
                         `distinct_code_categories` (E10, E11, E87, F10, K86, T79, T81)
                         key the first-onset rule on the full code (Issue #3872);
                         `protocol_codes` gives a token its own code in one protocol
                         (septic cardiomyopathy, burn wound infection, traumatic
                         rhabdomyolysis) and a diabetic stay's hypoglycemia the
                         E10.649 / E11.649 code of its diabetes type (Issue #3907)
  complication_actions.py  the antibiotic `actions` a disease YAML declares on a
                         complication: one canonical spelling, and the first-line
                         antibiotic of the protocol named for the complication,
                         ordered at onset through the drug-safety gate; no RNG
                         (Issue #3543); the airway action (`intubation` / `mechanical_ventilation`)
                         secures the airway at onset through the state-driven path (ventilator,
                         ICU, NPO diet, procedure) (Issue #3639); the respiratory failure / ARDS
                         diagnosis is dated by complication_dx.py (Issue #3673); the
                         anticoagulation actions (Issue #3864): `start_anticoagulation`
                         orders the first agent of the DVT protocol's first line that the
                         creatinine clearance (the entry's `renal_adjustment`) and the
                         drug-safety gate allow, replacing the planned VTE prophylaxis from
                         its time, heparin for a lead-in then the oral agent where the
                         block lists one, and the discharge prescription continues it;
                         `hold_anticoagulation` writes a stop marker per running
                         anticoagulant and for the planned prophylaxis (the doses after it
                         are cut after the stay by `order/supersede.py`); `IV_PPI` orders
                         the gastrointestinal-bleeding protocol's IV PPI for 3 days and its
                         oral PPI from then until 2 weeks after the onset (the rest
                         continues at discharge, Issue #3896); staff
                         draws are made on the stay's stream; C. difficile colitis
                         (Issue #3864): `start_oral_vancomycin` (authored in the reference data
                         by country, severity and recurrence risk, Issue #3896: Japan fidaxomicin
                         200 mg BID x10 days at age 65 or more, an immunosuppressed condition or a systemic immunosuppressive drug (Issue #3908), otherwise Japan metronidazole 500 mg TID x10 days
                         for a non-severe episode, oral vancomycin 125 mg QID x10 days when severe,
                         WBC >= 15,000/uL or creatinine > 1.5 mg/dL; US oral vancomycin) and `stop_offending_antibiotic` (stop markers for the
                         running antibiotics but nitroimidazoles; no other systemic antibiotic at
                         discharge, the rest of the course continues); moved from simulator/ (Issue #4145)
                         `hold_antithrombotics` (Issue #4295, an intracranial bleed): a stop marker per running anticoagulant and antiplatelet, whichever path started it, and the planned prophylaxis (Issue #4384)
  discharge_criteria.py  the named discharge criteria of an inpatient stay (DISCHARGE_CRITERIA,
                         DischargeCriterion, DischargeInputs); each function lives in its owner
                         module (critical_care, observation, renal); no RNG (Issue #4142)
  complication_handlers/ the complication action handler registry (Issue #4183): __init__.py
                         (COMPLICATION_ACTION_HANDLERS, run_complication_handlers), context.py
                         (ComplicationActionHandler, ComplicationActionEvent, the
                         ComplicationActionContext Protocol) and one
                         file per kind: antibiotic.py (10, Issue #4182), niv.py (30),
                         airway.py (40), icu_transfer.py (50), aki_drug_cancellation.py (60);
                         the antibiotic charts its doses (the staff draw is on the stay's stream);
                         stop_orders.py: the stop markers and the anticoagulation withhold
                         of the treatment / stop step (20), no draw (Issue #4184);
                         treatment.py: handler 20, the stop actions, the treatment orders
                         and the withhold, charted on the stay's stream (Issue #4185)
  sustained_complication.py          a complication's `sustained_state` and inflammation push held while the cause lasts; no RNG (Issues #3827, #3838, #4188)
  terminal_course.py                 the final hours before an in-hospital death and no order or result after it (Issues #2985, #3280, #4039, #4188)
  complication_monitoring.py         when a complication's monitoring_labs are drawn (while active) and its recorded resolution; no RNG (Issue #4175)
  reference_data/
    fallback_archetypes.yaml         six built-in archetypes (trajectory + probability)
    condition_thresholds.yaml        cut-offs and drug classes behind the condition names of disease files (modifier_conditions.py)
    person_attributes/<id>.yaml      one declaration per attribute of a person (smoking_status, alcohol_use, bmi, occupation, marital_status); docs/design-guides/person-attributes-spec.md
    stay_risk_factors.yaml           the lab and medication conditions that name a complication risk factor decided from the stay's record (stay_risk_conditions.py)
    treatment_response.yaml          when a deteriorating course turns: response delay and
                                     minimum inflammation fall (Issue #3838)
    course_time_scale.yaml           course speed per disease and severity, calibrated to the
                                     time to clinical stability (Issue #3931)
    delirium_derivation.yaml         susceptibility cut, episode rule and code of a derived delirium (delirium.py)
    complication_diagnosis_codes.yaml  complication token -> diagnosis code of the stay (complication_dx.py)
    complication_actions.yaml        what the `actions` a complication declares do: canonical keys, regimens, stop and withhold rules (complication_actions.py)
  SPEC.md                            extended design reference (not runtime)
```

The module has **no `enricher.py`, no `audit.py`** — per-disease
archetype data lives in the disease YAML
(`clinosim/modules/disease/reference_data/`).

## Enricher wiring

Not applicable — this module is invoked imperatively by the
encounter simulator, not through `register_builtin_enrichers`. It
has no seed offset in `ENRICHER_SEED_OFFSETS`.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | Calls `sample_archetype` at admission, writes the result to `encounter.clinical_course_archetype`. |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | Calls `get_daily_directive` → `compute_diagnosis_effectiveness` / `apply_diagnosis_modifier` → `natural_recovery_directive` per admission day and feeds the summed directive into `physiology.update`; calls `evaluate_complications` with a `ComplicationContext`. |
| Discharge decision | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) (`_run_daily_loop`) | Builds `DischargeInputs` once per hospital day and evaluates `any(blocks_release)` / `any(keeps_at_ceiling)` over `DISCHARGE_CRITERIA` (Issue #4142). |
| Complication actions | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) (`_apply_complications`) | Runs `run_complication_handlers` for every triggered complication over `_StayComplicationActions`, its `ComplicationActionContext` (Issue #4183). |
| Sustained holds and terminal course | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) (`_advance_state`, `_apply_complications`, `_record_terminal_course`, `_drop_orders_after_death`) | Starts and advances the sustained holds of a stay; at a death drawn today, applies the terminal course and drops the orders and results after the death (Issue #4188). |
| Complication monitoring | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) (`_place_complication_monitoring_orders`) | Each morning from day 1, records the resolution of a declared course no longer held and orders the `monitoring_labs` of every complication `complications_monitored_on` returns (Issue #4175). |
| Disease-protocol integration | [`clinosim/modules/disease/protocol.py`](../disease/protocol.py) | Load-time runs `validate_archetype_modifiers`, `validate_course_archetypes` and `validate_complication_risk_factors` on every disease YAML. |
| Complication block shape | [`clinosim/modules/disease/protocol.py`](../disease/protocol.py) | Load-time runs `validate_complication_entries` on every disease YAML (Issue #4138). |

## Testing

```bash
pytest tests/unit -k "clinical_course or diagnosis_feedback" -q
```

Individual files:

- [`tests/unit/modules/clinical_course/test_clinical_course.py`](../../../tests/unit/modules/clinical_course/test_clinical_course.py)
  — `sample_archetype` distribution + `get_daily_directive`
  determinism.
- [`tests/unit/modules/clinical_course/test_diagnosis_feedback.py`](../../../tests/unit/modules/clinical_course/test_diagnosis_feedback.py)
  — `compute_diagnosis_effectiveness` +
  `apply_diagnosis_modifier` correction.
- [`tests/unit/modules/clinical_course/`](../../../tests/unit/modules/clinical_course/)
  — module-scoped unit tests (`archetype_modifiers`).
- [`tests/unit/modules/clinical_course/test_complication_risk_factors.py`](../../../tests/unit/modules/clinical_course/test_complication_risk_factors.py),
  [`tests/unit/modules/clinical_course/test_context_risk_factors.py`](../../../tests/unit/modules/clinical_course/test_context_risk_factors.py)
  — risk-factor vocabulary / context resolution (Issue #2093).
- [`tests/unit/modules/clinical_course/test_symptom_recovery_effectiveness.py`](../../../tests/unit/modules/clinical_course/test_symptom_recovery_effectiveness.py)
  — `natural_recovery_directive` symptom-axis scaling (Issue #2097).
- [`tests/unit/modules/clinical_course/test_complication_entry_model_4138.py`](../../../tests/unit/modules/clinical_course/test_complication_entry_model_4138.py)
  — complication block model; the loaded lists serialize as written (Issue #4138).
- [`tests/unit/modules/clinical_course/test_complication_handlers_4183.py`](../../../tests/unit/modules/clinical_course/test_complication_handlers_4183.py)
  — the registered kinds and orders, no handler imports the simulator, each handler over a fake context (Issue #4183).
- [`tests/unit/modules/clinical_course/test_complication_antibiotic_handler_4182.py`](../../../tests/unit/modules/clinical_course/test_complication_antibiotic_handler_4182.py)
  — the antibiotic handler over a fake context: the regimen ordered, the allergy alternative, a running drug, no regimen (Issue #4182).
- [`tests/unit/modules/clinical_course/test_complication_stop_orders_4184.py`](../../../tests/unit/modules/clinical_course/test_complication_stop_orders_4184.py)
  — the stop markers and the anticoagulation withhold over a fake context: marker ids, names, times and intents (the `_no_replacement` intent), the planned prophylaxis, a drug already stopped, the log entries and the counters (Issue #4184).
- [`tests/unit/modules/clinical_course/test_complication_treatment_handler_4185.py`](../../../tests/unit/modules/clinical_course/test_complication_treatment_handler_4185.py)
  — the treatment / stop handler over a fake context: blocked by a bleed, an anticoagulant already running, an entry the clearance avoids, the lead-in and the step-down, the NSAID switch, the intracranial-hemorrhage withhold, the conditional weight read (Issue #4185).
- [`tests/unit/modules/clinical_course/test_complication_monitoring_4175.py`](../../../tests/unit/modules/clinical_course/test_complication_monitoring_4175.py)
  — the monitoring days of a complication (from the day after onset, through a recorded resolution or to discharge) and the resolution of a declared course (Issue #4175).
- [`tests/unit/modules/clinical_course/test_reports_after_death_4448.py`](../../../tests/unit/modules/clinical_course/test_reports_after_death_4448.py) — no HAI culture and no imaging report after the death: the report due after it is removed and its order cancelled, a report before it and a survivor's are kept (Issue #4448).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
