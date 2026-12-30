# `clinosim.modules.drug_safety`

Class-based contraindication gate + alternative-drug substitution.

## 1. Purpose

Prevents contraindicated medication co-prescriptions from appearing in
generated CIF/FHIR records, matching how a real EHR CPOE
(Computerized Physician Order Entry) system suppresses them at
order-entry time. Where the pre-fix cohort emits ~150 contraindicated
pairs per 10 000 US patients (warfarin+aspirin, warfarin+NSAID,
β-blocker + non-DHP CCB, ACEi/ARB + K supplement), the gate reduces
that count to zero via a class-based rule engine invoked from the
simulator's order-entry paths (admission / daily-loop / ED / discharge
Rx / prophylaxis) and the `patient` activator. Three companion gates
cover drug-vs-disease-state (`check_candidate_against_disease_state`),
drug-vs-age/sex (`check_demographic_gate`) and drug-vs-recorded-allergy
(`check_candidate_against_allergies`, Issue #2924) contraindications.

## 2. Scope

**In scope**:
- Rule engine: class × class contraindication lookup with severity-graded
  verdicts (allowed / minor / moderate / major / contraindicated).
- Drug-class × chronic-disease-state rules (`disease_contraindications.yaml`,
  Issue #1392 / #1350, staged `stage_in` predicate Issue #1769).
- Demographic (age / sex) gate (`demographic_gates.yaml`, Issues
  #1316 / #1328) with ICD-prefix `exception_indications` bypass.
- Drug-class × recorded-allergy rules (`allergy_contraindications.yaml`,
  Issue #2924): each medication allergen of
  `modules/allergy/reference_data/allergens.yaml` maps to the classes it
  rules out (block) or flags (caution), with cross-reactivity per current
  evidence.
- Drug-class × pregnancy rules (`pregnancy_contraindications.yaml`,
  Issue #5083; `check_candidate_against_pregnancy`, `pregnancy_skip_verdict`):
  NSAIDs from 20 completed weeks of pregnancy (US FDA drug safety
  communication, 15 October 2020; antiplatelet aspirin is excepted), ACE
  inhibitors / ARBs and warfarin at every week. The weeks come from the
  patient's pregnancy period (`gestational_weeks`, counted from its last
  menstrual period at the order time). Applied at the ED order and take-home
  gate, the inpatient / discharge order gate, the discharge prescription, the
  outpatient renewal and the restart of a held drug; an NSAID is replaced by
  acetaminophen (`pain_management` pool) on the take-home script, in
  hospital orders and at discharge.
- Inpatient hyperkalemia response (`hyperkalemia.py`,
  `hyperkalemia_response.yaml`, Issue #2981): a resulted, non-hemolyzed
  potassium (a hemolyzed `H*` / `L*` specimen is repeated instead and never
  acted on, Issue #3452) >= 6.0 mmol/L holds every ACE inhibitor, ARB and potassium-sparing
  diuretic dose scheduled from that result to discharge, and digoxin while
  the latest potassium stays >= 6.0 mmol/L (MAR status `held`, reason
  `K <value> mmol/L`, shown as `Held: ...` / `休薬: ...` in the progress-note
  plan: an ACE inhibitor, ARB or potassium-sparing diuretic dose states the
  potassium that started the hold, Issue #4764; a digoxin dose the latest
  potassium before it, Issue #3232) and
  places the country's treatment order set (calcium gluconate, regular
  insulin, 50% dextrose 50 mL, a potassium binder) as one-time doses on the first day a result reaches the
  threshold; while it stays there on consecutive days only the binder is
  ordered again.
  A potassium supplement (`potassium_chloride`, class `potassium_supplement`)
  is held by its own, lower rule (`potassium_supplement_hold`, Issue #4758):
  a dose is held while the latest non-hemolyzed potassium resulted before it
  is at or above 5.0 mmol/L (ADA / EASD / JBDS / AACE / DTS consensus 2024:
  replacement "should be started after serum levels fall below 5.0 mmol/l")
  and until a first potassium has resulted (reason `K <value> mmol/L`, or
  `awaiting_result_reason`), and is given again once the potassium falls
  below the level. The stay's hold state (`PotassiumHold`, `since` `None`
  until a potassium reaches 6.0) exists from the stay's first response so
  this rule sees every potassium result, not only a high one.
  A potassium drawn later in a hospital day is resulted with the next day's
  results, after that day's doses were charted; once it is in the hold's
  history, `hold_supplement_doses_after_late_results` judges the given
  supplement doses scheduled after it again and holds them with the same
  reason (Issue #4783, counter `mar_hold.potassium.late_result`).
  Called by the inpatient daily loop; no RNG.
  Outpatient (Issues #4759, #4873): a visit's renewal prescription leaves out
  the `hold_classes` drugs while the potassium it reads is at or above the same
  6.0 mmol/L threshold (`holds_outpatient_renewal`); such a visit also orders a
  potassium recheck (`is_potassium_recheck_due`), and the renewal carries the
  drugs again once the result is below the threshold. The drugs stay the
  patient's current medications. No RNG of its own.
  Which potassium each path reads (one rule: the latest non-hemolyzed
  potassium resulted at or before the moment the order or prescription is
  written):
  - inpatient MAR: each scheduled dose reads the latest potassium of the stay
    resulted before it (`PotassiumHold.history`); the `hold_classes` hold
    starts from the first result at or above the threshold and lasts the stay.
  - discharge prescription: reads the stay's last potassium at discharge
    (`note_discharge_potassium`), and leaves the `hold_classes` drugs off when
    it is at or above the threshold (counter `discharge.hold.potassium`, a
    logged hold with the reason `K <value> mmol/L`). The same call notes that
    potassium on the patient's visit ledger.
  - co-trimoxazole (Issue #5262): a drug of `potassium_raising_hold.classes`
    (class `trimethoprim`; the trimethoprim blocks the epithelial sodium channel
    and raises potassium) is left off a discharge prescription or an
    outpatient renewal while the same potassium is at or above the lower
    `potassium_raising_hold.hold_at_or_above_mmol_l` (5.5 mmol/L, clinosim's
    choice; the US label names no value). The discharge hold reuses the
    counter `discharge.hold.potassium`; `holds_outpatient_renewal` carries both
    rules. The inpatient MAR does not hold it.
  - outpatient renewal: reads the visit's own potassium first (`potassium_at`);
    the prescription is written when that result is in, not at the arrival. Without
    an own result it reads the visit ledger (`OutpatientVisitLedger.last_potassium`),
    which holds the last potassium of an earlier visit or of the last admission
    (noted at discharge).
- MAR dose holds (`mar_holds.py`, Issue #4135): `mar_hold_reason(drug,
  scheduled, holds, flags=None)` answers whether a scheduled dose is held,
  with five checks in a fixed order (vasoactive infusion, sodium, potassium,
  AKI, lactate); each applying check counts `mar_hold.<kind>` and the last one
  gives the reason. `MarHolds` (infusions, the vasoactive rule, the
  potassium hold, the AKI course, the lactate course, the sodium course) is built once per
  `generate_mar` call; `mar_hold_flags(drug, holds)` (which checks can hold
  the drug) is evaluated once per order. The vasoactive rule is owned here
  (`vasoactive_hold.py`, Issue #4209: `vasoactive_infusions`,
  `vasoactive_hold_reason`, `is_vasoactive_infusion`, `load_vasoactive_hold_rules`;
  YAML `reference_data/vasoactive_hold.yaml`, model `VasoactiveHoldRules`) and
  the caller passes it in (`MarHolds.vasoactive_rule`). No RNG.
- Label daily maximum (`daily_maximum.py`, Issue #4907): `limit_to_daily_maximum(mars, until)` keeps the given doses of a drug within the label's maximum over any rolling window (acetaminophen 4000 mg in 24 hours, every order, route and product, a combination counted by its acetaminophen content; `reference_data/label_daily_maximum.yaml`). A dose over the maximum is delayed until the earliest dose of the window has left it (at most `max_delay_minutes`, never past the discharge), else held with the reason "Label daily maximum dose reached". Called when the stay's record is assembled (`simulator/inpatient.py`). No RNG.
- Alternative substitution: revives Issue #437 dead-data `alternative_*`
  blocks in disease YAML + new `modules/drug_safety/reference_data/drug_substitution.yaml`
  generic pool.
- CIF trace via `PatientProfile.safety_skip_log` (per-patient list of
  `SafetySkipEntry` records).
- Narrative surfacing (all 4 layers): NarrativeContext + template
  fallback + production LLM prompt + reserved-prompt sync notes.
- MedicationRequest.note passthrough for moderate DDI cautions.
- AD-60-style audit function (post-hoc missed-gate detector,
  stand-alone; not registered with the audit registry).

**Out of scope (not implemented)**:
- `DetectedIssue` FHIR resource emission (real CPOE has no chart trace
  for blocked orders; DetectedIssue is a pharmacist-review artifact).
- `allow_if_indication` whitelist (post-PCI+AF, mechanical valve
  exceptions).
- `antibiotic` module integration (narrow-ladder path).
- Chronic-med substitution (activator emits skip-only).
- LLM production evaluation (H100 clinician-eye review).

## 3. Public API

```python
from clinosim.modules import drug_safety

# Pair check — order-independent, RNG-neutral
verdict = drug_safety.check_pair("Warfarin", "Aspirin")
# → SafetyVerdict(severity="contraindicated", rule_id="vka-plus-antiplatelet", ...)

# Multi-active check — used by caller loops
verdicts = drug_safety.check_candidate_against_active(
    "Ibuprofen", ["Warfarin", "Amlodipine"],
)  # → [SafetyVerdict(...)] (one per non-allowed pair)

# Alternative pick — disease_ctx first, shared pool second
alt = drug_safety.suggest_alternative(
    "Ibuprofen", "pain_management",
    active_meds=["Warfarin"], disease_ctx=protocol, country="us",
    allergen_codes=codes,  # an alternative the patient is allergic to is skipped
)  # → AlternativeDrug(drug="Acetaminophen", ...)

# The names a candidate is checked against: home medications (empty names
# dropped, `exclude` rejects), then the running names (Issue #4191)
active = drug_safety.active_medications(patient, ["Heparin"])

# Aspirin beside a DOAC without a P2Y12 inhibitor (discharge prescription and
# yearly home medications)
drug_safety.aspirin_beside_doac("Aspirin", ["Apixaban"])  # → SafetyVerdict(rule_id="doac-plus-aspirin", ...)

# Drug-vs-chronic-disease-state — entries are ICD strings or (code, stage) tuples
verdicts = drug_safety.check_candidate_against_disease_state(
    "Ibuprofen", ["I50.9"],
)  # → [SafetyVerdict(rule_id="nsaid-in-heart-failure", ...)]

# Drug-vs-recorded-allergy — entries are the allergen codes of the
# patient's active allergy records (NKA, resolved and refuted left out)
codes = drug_safety.allergy_entries(patient.allergies)   # → ["764146007"]
verdicts = drug_safety.check_candidate_against_allergies("Amoxicillin", codes)
# → [SafetyVerdict(rule_id="penicillin-allergy-penicillins", severity="contraindicated", ...)]
drug_safety.allergy_skip_verdict("Ibuprofen", patient.allergies)  # blocking verdict or None
drug_safety.conflict_display(verdict)  # → ("Penicillin allergy", "ペニシリンアレルギー")
# a drug-condition verdict names the rule's condition (Issue #3283)
drug_safety.conflict_display(hf_verdict)  # → ("heart failure", "心不全")
# The in-stay gate: a new order of a drug already given is a dose / rate
# change of it, not checked against it (Issue #3283); off by default.
# The ED treatment gate uses it too (Issue #3310): the aspirin load of suspected
# ACS beside daily aspirin is a re-dose; take-home scripts keep it off.
drug_safety.check_candidate_against_active("Heparin increase_rate_by_20%", ["Heparin"], same_drug_reorder=True)  # → []

# Demographic (age / sex) gate
dv = drug_safety.check_demographic_gate(
    "Aspirin 325mg", patient_age=8, patient_sex="M", indication_codes=None,
)  # → DemographicVerdict(severity="contraindicated", rule_id="aspirin-pediatric-reyes", ...)

# Rule ids the discharge prescription reconciles (contraindications.yaml)
drug_safety.discharge_reconciliation_rules()  # → frozenset[str]
# Reconciled rules whose sides differ keep one class (Issue #3923): {"anticoagulant-plus-nsaid": "anticoagulant"}
drug_safety.discharge_reconciliation_keeps()  # → dict[str, str]
# Does the candidate lose / win a reconciled verdict (same-class duplicate, or the non-kept side)?
drug_safety.reconciliation_drops_candidate(verdict, "Celecoxib")  # → True
drug_safety.reconciliation_keeps_candidate(verdict, "Enoxaparin")  # → True
# Reconciled rules that keep the agent the patient takes (Issue #4284): {"doac-plus-doac"}
drug_safety.discharge_reconciliation_keeps_taken()  # → frozenset[str]
drug_safety.reconciliation_keeps_taken(verdict)  # → True for a doac-plus-doac verdict
# The side every path keeps (rule `keeps`, Issue #4249) and the running drugs that leave
# when a drug of that side starts during the stay (the day loop stops them)
drug_safety.rule_keeps()  # → {"anticoagulant-plus-nsaid": "anticoagulant", "doac-plus-aspirin": "anticoagulant.doac"}
drug_safety.drugs_yielding_to("Heparin 80U/kg IV bolus", ["Loxoprofen", "Acetaminophen"])  # → [("Loxoprofen", verdict)]
drug_safety.yield_stop_intent("anticoagulant-plus-nsaid")  # → order_intent phrase key of the stop marker
drug_safety.yield_stop_entry(verdict, encounter_id=..., stopped="Loxoprofen", kept="Heparin", at=..., hospital_day=3)  # → SafetySkipEntry (switch)

# Utility
drug_safety.resolve_classes("warfarin")   # → ["anticoagulant.vka", "anticoagulant"]
drug_safety.canonical_name("ワルファリン")  # → "Warfarin"
drug_safety.japanese_display("Aspirin")   # → "アスピリン"
```

The full `__all__`: functions `check_pair`,
`check_candidate_against_active`,
`check_candidate_against_disease_state`, `check_demographic_gate`,
`check_candidate_against_allergies`, `allergy_entries`,
`allergy_skip_verdict`, `conflict_display`, `condition_entries`,
`suggest_alternative` (never a drug of `active_meds`, Issue #4249),
`discharge_reconciliation_rules`, `discharge_reconciliation_keeps`,
`reconciliation_drops_candidate`, `reconciliation_keeps_candidate`,
`discharge_reconciliation_keeps_taken`, `reconciliation_keeps_taken` (Issue #4284),
`rule_keeps`, `drugs_yielding_to`, `yield_stop_intent`,
`yield_stop_entry` (Issue #4249),
`resolve_classes`, `canonical_name`, `japanese_display`,
`rule_kind` (allergy / disease / interaction kind of a verdict's
`rule_id`), the ACS antithrombotic-plan helpers `acs_plan_action`,
`acs_plan_verdict`, `acs_plan_p2y12_alternative`,
`acs_plan_p2y12_names`, the discharge limit of the antithrombotic triple
therapy `limit_triple_antithrombotic` (`engine.py`, Issue #4004; called
by the discharge prescription and by the activation of chronic
medications); types
`SafetyVerdict`, `SafetySkipEntry`, `Severity`, `SEVERITY_RANK`
(re-exported from `clinosim.types.drug_safety` via `verdict.py`),
`AlternativeDrug` (`engine.py`) and `DemographicVerdict`
(`demographic.py`).

The MAR hold checks are imported from their submodule
(`from clinosim.modules.drug_safety.mar_holds import MarHolds,
mar_hold_flags, mar_hold_reason`; also `MarHoldFlags`), not re-exported;
likewise `from clinosim.modules.drug_safety.vasoactive_hold import
is_vasoactive_infusion, vasoactive_hold_reason, vasoactive_infusions`.
The admission renal holds and the vital-sign dose holds (Issue #4207) are
imported the same way: `from clinosim.modules.drug_safety.admission_holds
import load_renal_medication_rules, renal_admission_hold_reason, has_renal_list_hold,
renal_hold_limit` (also `RenalMedicationRules`, `RenalMeasure`), `from
clinosim.modules.drug_safety.vital_holds import apply_vital_holds,
apply_arrival_vital_holds, doses_to_judge, latest_vitals_at, mar_vital_hold_reason,
load_low_pressure_hold_rules` (also `LowPressureHoldRules`), and `from
clinosim.modules.drug_safety.hold_conditions import hold_conditions` (the
`hold_conditions` entries of `locale/shared/chronic_medications.yaml`).
The simulator applies the renal holds to the home medications at admission
(`medication_pipeline._generate_home_medication_orders`; the same drug list is
the discharge prescription's renal hold list, `discharge_rx.renal_hold_drugs`),
and both inpatient loops call `apply_vital_holds` once the day's vital signs
are recorded, over `doses_to_judge` (the doses since the day before, because the
midnight round may be charted before midnight). The triage enricher calls `apply_arrival_vital_holds` when it adds
the emergency-department arrival vital signs, which the loop does not have, so
the doses given before the first ward reading are judged on them (Issue #5323).
Two more places judge doses because they write vital signs or doses outside that
pass (Issue #5334): the daily loop calls `apply_vital_holds` again after the
terminal course has rewritten the last hours before a death, and an emergency
department visit that is not admitted (`simulator/emergency.py::_simulate_ed_visit`)
calls it on its own one-time doses.
Whether a listed drug is held for renal function at admission,
at discharge and at the outpatient visit that re-evaluates a renal hold is
`has_renal_list_hold(drug, country, value_of) -> bool` (Issues #4394, #4548): the
caller passes `value_of(measure)`, the patient's eGFR (`"egfr"`,
`renal.renal_antibiotic_dose.estimated_gfr_of_creatinine` /
`estimated_gfr_at`) or Cockcroft-Gault clearance (`"crcl"`,
`clearance_of_creatinine` / `creatinine_clearance`) of the creatinine of its
decision (the usual creatinine at admission, the latest resulted at
discharge, the visit's at the visit); the drug is held at a rounded value at
or below the label's limit in the measure the label states
(`withhold_max_egfr`, `withhold_max_crcl`, or `severe_renal_impairment` for a
label that names no value), not held without a value
(`drug_safety.renal_hold.no_value`) or without a limit.
`renal_hold_limit(drug, country)` gives that measure and limit. No CKD
diagnosis code and no unitless renal state is an input.
The submodule `hyperkalemia.py` is imported directly. Its inpatient day
response (Issue #4140) is
`respond_to_hyperkalemia(results, day_results, *, hold, last_day, day,
patient_id, encounter_id, country, ordered_by, parse_dose=None) ->
HyperkalemiaResponse` (`hold`, `last_day`, `orders`): `_run_daily_loop`
calls it first after the day's results (before the AKI course, renal
replacement and the lactate course) and applies the returned hold, last
day and orders to the stay. The returned hold is never `None` (its `since`
is `None` until a potassium reaches the treatment threshold, Issue #4758),
and `holds_potassium_supplement(drug)` tells whether a drug is a potassium
supplement the rule holds.

## 4. Determinism

- **Verdicts are pure YAML lookups** — no RNG consumption, no
  transcendental math, no libm calls.
- **Substitution picks the first conflict-free alternative in YAML
  order** — deterministic across seeds. Reorder the YAML to change
  substitution selection.
- **RNG shape shift**: a skipped candidate does not consume the RNG
  its normal MR emit would have; a substitute emits at a different
  site. This is a documented cohort-scale change (RNG streams of the
  affected patients shift). Version bump = MINOR.
- **Cross-platform bit-reproducibility**: safe under the
  `_DeterministicRngProxy` regime — only dict lookups + string
  comparisons.

## 5. Dependencies

- `clinosim.codes.drugs` — drug catalog (`drug_classes`,
  `drug_display`, `identify_drug`, `resolve_drug`; `_models.py` also
  checks classes / drug ids against `all_drug_ids` / `get_drug`).
- `clinosim.modules._shared` — `sanitize_id_token` (`hyperkalemia.py`).
- `clinosim.modules.order` — `dose_text.StrengthVariant` / `dose_text.parse_strength` (`daily_maximum.py`); `absolute_dose.is_continuous_infusion` (`vasoactive_hold.py`, lazy import).
- `clinosim.datafiles` — `load_validated_yaml` (every reference YAML is
  loaded through a Pydantic model in `_models.py`).
- `clinosim.locale.localized` — `language_slot`.
- `clinosim.fired_counters` — `count` (the refactoring-proof counter of
  the hyperkalemia order set).
- `clinosim.types.drug_safety` — `SafetyVerdict`, `SafetySkipEntry`,
  `Severity`, `SEVERITY_RANK`, `EventType` (re-exported by
  `verdict.py`).
- `clinosim.modules.disease.protocol` (lazy import for
  `alternatives_by_indication` — only when disease_ctx is passed).
- Third-party: `pydantic` (YAML schema validation).
- `clinosim.modules.allergy` — `load_allergens` (lazy, in-function import).
- `clinosim.modules.observation` — `is_hemolyzed`.
- `clinosim.modules.order` — `is_stop_marker`.
- `clinosim.modules.renal.aki_response` — `AkiCourse`, `LactateCourse`,
  `load_aki_response_rules`, `holds_for_aki`, `holds_for_lactate` (lazy and
  `TYPE_CHECKING` imports in `mar_holds.py`; `renal` imports
  `load_hyperkalemia_rules` lazily, so neither side imports the other at import
  time).
- `clinosim.fired_counters` — `count` (the `mar_hold.<kind>` counters).
- `clinosim.modules.order.permissive_hypertension` — `permissive_hold_reason`,
  `permissive_windows` (the permissive-hypertension dose hold of
  `vital_holds.apply_vital_holds`).
- `clinosim.locale.loader` — `load_chronic_medications` (the
  `hold_conditions` read by `hold_conditions.py`); `clinosim.codes.drugs` —
  `is_same_drug`, `drug_key`; `clinosim.types.encounter` —
  `MedicationAdministration`, `Order`, `VitalSignRecord`; `clinosim.fired_counters` —
  `drug_safety.vital_hold.applied` (Issue #4207).
- No other `clinosim.modules.*` is imported.

## 6. Constants and configuration

Ten YAML files plus the drug catalog:

- Drug classes and aliases: the drug catalog
  (`clinosim/codes/data/drugs.yaml`, read through `clinosim.codes.drugs`).
- `reference_data/contraindications.yaml` — class × class rules
  (22 rules: VKA+antiplatelet, DOAC+P2Y12, anticoagulant+NSAID (heparin
  with antiplatelet aspirin exempt, Issue #3003; aspirin with any
  anticoagulant exempt, Issue #3234), DOAC+aspirin, heparin+heparin,
  BB+non-DHP CCB, BB+BB, P2Y12+P2Y12, statin+statin, DOAC+VKA, ACEi+ARB,
  ACEi/ARB+K, ACEi/ARB+K-sparing, statin+strong CYP3A4 inhibitor,
  allopurinol+thiopurine, SSRI+MAOI, SSRI+SNRI, NSAID stacking,
  lithium+diuretic, lithium+ACEi/ARB, lithium+NSAID), plus the
  `discharge_reconciliation_rules` list and the
  `triple_therapy_after_acs` antithrombotic plan. The antiplatelet +
  oral-anticoagulant rules have no substitute (Issue #3234); the plan is
  applied at discharge (`limit_triple_antithrombotic`) and, for a protocol
  with `acs_antithrombotic_plan` (acute MI), to the in-stay orders
  (`acs_plan_action`: aspirin / clopidogrel kept with the plan's caution,
  another P2Y12 inhibitor switched to clopidogrel).
  Issue #4284 adds DOAC+DOAC, reconciled at discharge and listed in
  `discharge_reconciliation_keeps_taken` (the agent the patient takes stays).
- `reference_data/disease_contraindications.yaml` — drug class ×
  chronic-disease rules (8 rules: NSAID and non-DHP CCB in heart failure, NSAID in cirrhosis /
  CKD stage 4-5 by ICD prefix / CKD stage 4-5 by stage, metformin in
  CKD stage 3b-5, sulfonamide and nitrofurantoin in G6PD deficiency).
  The NSAID rules of heart failure and CKD stage 4-5 exclude antiplatelet
  aspirin (`exclude_classes`, Issue #3234). Each rule names its
  condition (`condition`, Issue #3283), which the skip record and the
  notes give as the reason.
  Applied when chronic medications are sampled and, since Issue #2855,
  on every new order (`apply_drug_safety_gate_to_orders`) and every ED
  order or take-home prescription.
- `reference_data/pregnancy_contraindications.yaml` — drug class ×
  pregnancy rules (3 rules: NSAID from week 20, ACEi / ARB and warfarin
  in every week; Issue #5083).
- `reference_data/label_daily_maximum.yaml` — the label's maximum of an
  ingredient in any 24 hours (acetaminophen 4000 mg; `daily_maximum.py`,
  Issue #4907).
- `reference_data/demographic_gates.yaml` — age / sex rules (3 rules:
  aspirin pediatric (Reye's), nitroglycerin adult-only, tamsulosin
  adult male).
- `reference_data/allergy_contraindications.yaml` — drug class ×
  recorded-allergy rules (7 rules, Issue #2924). Penicillin allergy
  blocks every penicillin (aminopenicillins included) and only cautions
  cephalosporins; carbapenems carry no rule (AAAAI/ACAAI drug allergy
  practice parameter 2022). Aspirin allergy blocks non-selective and
  preferential COX-2 NSAIDs (substitute: `pain_management`) and aspirin
  itself (no analgesic substitute), and cautions selective COX-2
  inhibitors (EAACI/ENDA NSAID hypersensitivity classification).
  Sulfonamide allergy blocks sulfonamide antibiotics and only cautions
  thiazide / loop diuretics and celecoxib (Strom, NEJM 2003).
- `modules/drug_safety/reference_data/drug_substitution.yaml` — generic indication →
  alternative pool keyed by catalog `drug_id` (pain_management →
  acetaminophen, never for an antiplatelet (`not_for_classes`, Issue
  #3234); hypertension_or_rate_control → amlodipine / candesartan).
- `reference_data/hyperkalemia_response.yaml` — the potassium treatment
  threshold (6.0 mmol/L; KDIGO 2024 CKD, 2022 AHA/ACC/HFSA heart failure
  and UK Kidney Association 2020 acute hyperkalaemia guidelines), the
  held classes (`acei`, `arb`, `diuretic.k_sparing`), the potassium
  supplement hold level (5.0 mmol/L, Issue #4758) and the US / JP
  treatment order sets (Issue #2981). The order-timing offset lives in
  `_hyperkalemia_thresholds.py`.
- `reference_data/vasoactive_hold.yaml` — the `trigger_classes` (vasopressor /
  inotrope) whose continuous infusion starts the dose hold, the
  `held_classes` held while one runs, and the `reason` (a key of
  `locale/shared/medication_hold_reasons.yaml`), validated by
  `VasoactiveHoldRules` in `vasoactive_hold.py` (Issue #3233, #4209).
- `reference_data/low_sodium_hold.yaml` — the sodium lab, the level
  `hold_below_mmol_l` and the drug `classes` (thiazides) whose doses are held
  while the latest sodium resulted before the dose is below the level, with
  the sodium as the reason ("Na 127 mmol/L"); validated by `LowSodiumHoldFile`
  in `sodium_hold.py` (Issue #5346). The labels give no value, so the level is
  a modelling choice recorded in the file. `sodium_hold.py` also re-judges the
  given doses after a sodium that resulted late (`hold_doses_after_late_sodium`,
  counter `mar_hold.sodium.late_result`). The discharge prescription and the
  outpatient renewal do not read the sodium.
- `reference_data/low_pressure_hold.yaml` — the `held_classes` whose doses are
  held while the latest systolic pressure is below `systolic_below`, validated
  by `LowPressureHoldRules` in `vital_holds.py` (Issue #5323). A limit of one
  drug alone stays in `hold_conditions` and is read first.
- `reference_data/renal_medication_rules.yaml` — the list of renally relevant
  drugs (`renal_drugs`: NSAIDs, metformin, alendronate, perindopril,
  enoxaparin; a drug with a label rule below, and no category: Issue #4623), and the `admission_hold_reason` logged for a held drug (a key of
  `locale/shared/medication_hold_reasons.yaml`); per country, the label's
  eGFR limit of a drug (`withhold_max_egfr`, Issue #4548), its clearance
  limit (`withhold_max_crcl`) and the drugs whose label names no value but
  rules them out in severe renal impairment with the clearance read as severe
  (`severe_renal_impairment`, Issue #4548), each with its source quoted
  (Issue #4394). Validated by
  `RenalMedicationRules` in `admission_holds.py` (Issues #2296, #2956, #3641;
  moved from the simulator in Issue #4207).
- Not a file of this module: the `hold_conditions` of
  `locale/shared/chronic_medications.yaml` (the vital-sign hold parameters
  SBP < 90 and HR < 50, and the metformin renal threshold), read by
  `hold_conditions.py`; the table stays in the locale because it is the
  chronic regimen, not only its holds.

Each file is validated at load by an `extra="forbid"` Pydantic model
in `_models.py` (`ContraindicationsFile`,
`DiseaseContraindicationsFile`, `DemographicGatesFile`,
`DrugSubstitutionFile`, `AllergyContraindicationsFile`,
`HyperkalemiaResponseFile`); drug classes /
drug ids are checked against the catalog, rule ids must be unique, the
reconciliation list must name existing rules, and an allergy rule's
`allergen_code` must be a medication allergen of `allergens.yaml`.

Also lifts the Issue #437 dead-data `alternative_*` blocks in 15
disease YAMLs via `_indication_tag` markers.

## 7. Directory contents

```
clinosim/modules/drug_safety/
├── __init__.py            # public API re-export
├── verdict.py             # SafetyVerdict + SafetySkipEntry + Severity + SEVERITY_RANK
├── classifier.py          # drug-name → class[] resolver
├── active_medications.py  # active_medications: the gate's active-name list (Issue #4191)
├── engine.py              # check_pair / check_candidate_against_active / check_candidate_against_disease_state / check_candidate_against_allergies / suggest_alternative / discharge_reconciliation_rules
├── demographic.py         # check_demographic_gate + DemographicVerdict
├── hyperkalemia.py        # potassium hold + hyperkalemia order set (Issue #2981)
├── mar_holds.py           # MAR dose holds: MarHolds + mar_hold_reason (Issue #4135)
├── sodium_hold.py         # low-sodium thiazide hold: SodiumCourse, sodium_course, holds_for_low_sodium (Issue #5346)
├── daily_maximum.py       # label daily maximum over rolling 24 h: limit_to_daily_maximum (Issue #4907)
├── vasoactive_hold.py     # vasoactive dose hold: rules model, infusions, reason (Issue #4209)
├── hold_conditions.py     # reader of the hold_conditions of chronic_medications.yaml (Issue #4207)
├── admission_holds.py     # admission renal holds: RenalMedicationRules, load_renal_medication_rules, metformin threshold (Issue #4207)
├── vital_holds.py         # vital-sign dose holds: apply_vital_holds, apply_arrival_vital_holds, latest_vitals_at, mar_vital_hold_reason, LowPressureHoldRules (Issue #4207, #5323)
├── _hyperkalemia_thresholds.py  # order-timing offset
├── _models.py             # Pydantic models of the six reference YAMLs
├── audit.py               # audit_drug_safety(patients) → list[AuditFinding]
├── reference_data/
│   ├── contraindications.yaml
│   ├── disease_contraindications.yaml
│   ├── demographic_gates.yaml
│   ├── allergy_contraindications.yaml
│   ├── drug_substitution.yaml
│   ├── hyperkalemia_response.yaml
│   ├── vasoactive_hold.yaml
│   ├── low_pressure_hold.yaml
│   ├── low_sodium_hold.yaml
│   ├── renal_medication_rules.yaml
│   ├── README.md          # YAML schemas
│   └── README.ja.md
├── README.md              # this file
└── README.ja.md
```

## 8. Enricher wiring

**None** — this is a library, not an enricher. Invoked synchronously by:

- `clinosim.simulator.medication_pipeline.apply_drug_safety_gate_to_orders`
  — DDI + disease-state + allergy gate + substitution; called on the
  merged admission orders from `simulator/inpatient.py` (via the
  `apply_drug_safety_gate_to_admission_orders` wrapper) and on newly
  placed daily-loop orders from `simulator/daily_loop.py`. Its
  `is_allergy_blocked` / `log_allergy_skip` helpers gate prescriptions that
  have no alternative to offer (outpatient renewal, the postpartum
  take-home bundle and C-section analgesic in `simulator/perinatal.py`).
- `clinosim.modules.patient.activator.derive_home_medications`
  — chronic-med selection loop (DDI + disease-state + allergy gates);
  skip-only, no substitution. The activator also stops a carried-over
  home medication the person is now allergic to.
  A pair rule's kept side (`drugs_yielding_to`) takes an earlier-derived
  drug of the other side off the list (Issue #4258).
- `clinosim.simulator.emergency` — ED order dispatch and take-home
  prescriptions (`check_demographic_gate` +
  `check_candidate_against_active` + disease-state + allergy rules).
- `clinosim.simulator.discharge_rx` — `check_pair` against active meds;
  allergy check (with substitution) on protocol and continued items.
- `clinosim.modules.prophylaxis.engine` — VTE prophylaxis candidate
  vs active meds.
- `clinosim.modules.longitudinal.engine` — reconciles carried-over
  home meds (`discharge_reconciliation_rules` +
  `check_candidate_against_active`) and skips additions a recorded
  allergy rules out.
- `clinosim.simulator.outpatient` and
  `clinosim.modules.order.discontinue_flip` — import the verdict types
  to record safety-skip entries.

## 9. Output surfaces

- **FHIR MedicationRequest.note[]**: moderate DDI cautions attached
  with `authorReference.display` = the localized `order_intent.interaction_check_author` ("Prescription safety check", Issue #3025). Empty
  otherwise. NO DetectedIssue resource emitted.
- **CIF `PatientProfile.safety_skip_log`**: internal / audit trace.
  Never emitted to FHIR structured resources — matches real EHR where
  a rejected CPOE order leaves no chart artifact.
- **Narrative (Layer 2)**:
  `clinosim/modules/document/narrative/_template_helpers.py::_render_safety_skips_line`
  appends deterministic bullet text to A&P / Plan section.
- **Narrative (Layer 3)**: `narrative_seed_bundle.yaml` (since v14)
  carries a `considered_but_not_prescribed` context key (built by
  `document/narrative/_extra_context_builder.py::_build_extra_context`)
  with a REQUIRED INCLUSION rule.
- **Narrative (Layer 4)**: 6 reserved individual prompts carry a sync
  note for future promotion.

## 10. Testing

- `tests/unit/modules/drug_safety/test_verdict.py` — SafetyVerdict + severity
  ranking + default_action mapping (8 tests).
- `tests/unit/modules/drug_safety/test_classifier.py` — alias / case / JA /
  dose-suffix / class taxonomy (13 tests).
- `tests/unit/modules/drug_safety/test_ssri_snri_serotonin_gate.py` —
  SSRI+SNRI / SSRI+MAOI serotonin gate (28 tests).
- `tests/unit/modules/drug_safety/test_engine_check_pair.py` — rule hits +
  order-independence + RNG-neutrality gate (13 tests).
- `tests/unit/modules/drug_safety/test_engine_suggest_alternative.py` — shared
  pool + disease_ctx branch + JP country (10 tests).
- `tests/unit/modules/drug_safety/test_cif_field_flow.py` — dataclass fields
  + narrative context filter (5 tests).
- `tests/unit/modules/drug_safety/test_audit.py` — AD-60 audit plug-in (5
  tests).
- `tests/unit/modules/drug_safety/test_active_medications_4191.py` —
  `active_medications` returns the lists the gate sites built inline.
- `tests/integration/test_drug_safety_order_hook.py` — order module
  gate + substitution (6 tests).
- `tests/integration/test_drug_safety_patient_hook.py` — activator
  gate skip-only (3 tests).
- `tests/integration/test_drug_safety_gate_post_admission.py` —
  daily-loop order gate (5 tests).
- `tests/integration/test_drug_safety_fhir_emit.py` — MR.note
  passthrough (3 tests).
- `tests/integration/test_narrative_avoidance_template.py` — Layer 2
  renderer (5 tests).
- `tests/integration/test_narrative_avoidance_consistency.py` —
  CIF↔narrative name traceability (2 tests).
- `tests/integration/test_llm_prompt_seed_bundle.py` — Layer 3 prompt
  version + rule + `_build_extra_context` (13 tests).
- Disease-state / demographic gates and caller wiring:
  `tests/unit/modules/drug_safety/test_drug_safety_disease_state_1350.py`,
  `tests/unit/drug_safety/test_metformin_ckd_contraindication_1769.py`,
  `tests/unit/modules/drug_safety/test_demographic_gate.py`,
  `tests/unit/modules/drug_safety/test_ed_order_drug_safety_1347.py`,
  `tests/unit/simulator/test_discharge_rx_drug_safety_1334.py`.
- Allergy gate: `tests/unit/modules/drug_safety/test_allergy_gate_2924.py`
  (rules, NKA / unrelated allergies, order / ED / discharge / activator
  wiring, YAML model).
- MAR dose holds: `tests/unit/modules/drug_safety/test_mar_hold_reason_4135.py`
  (every combination of the four hold sources, through `generate_mar` and
  directly) and `tests/unit/simulator/test_mar_hold_both_loops_4135.py`
  (both inpatient loops chart through `generate_mar` and
  `apply_vital_holds`).
- Low-sodium thiazide hold: `tests/unit/modules/drug_safety/test_low_sodium_thiazide_hold_5346.py`
  (held below the level with the sodium as the reason, given at or above it and
  again once the sodium has risen, other drugs untouched, a late result).
- Admission renal and vital-sign holds:
  `tests/unit/modules/drug_safety/test_hold_sources_owned_4207.py` (the renal
  YAML and the readers are this module's, the simulator defines none),
  `tests/unit/modules/drug_safety/test_hold_rules_one_source_2296.py`,
  `tests/unit/modules/drug_safety/test_has_drug_logic_2377.py`; the both-loops guard checks that
  both loops import `apply_vital_holds` from `vital_holds`.
- Active-medication list at the core gate sites:
  `tests/unit/simulator/test_core_active_medications_4181.py` (the day loop,
  admission gate, discharge prescription, complication discharge effects and
  complication treatment build no home-name list inline; the helper returns the
  list each built).

Cohort verification runs through `scripts/verify_medical_stats.py`
which reports `contraindicated_pair_count` (target: 0).

## 11. Ownership

- 2026-09-03 — initial implementation.
