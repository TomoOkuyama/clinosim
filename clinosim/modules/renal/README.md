# `clinosim.modules.renal` — renal care decisions (antibiotic renal dose bands, AKI response, renal replacement)

## Purpose

Owns the care decisions the kidney function drives during an inpatient
stay: the renal dose bands of the intravenous antibiotics, the response to
acute kidney injury (AKI) and intermittent hemodialysis. One place to read
and change for a renal-dosing or nephrology expert. `physiology` keeps the
renal *state* (`renal_function`, `dialysis_clearance`) and `order` keeps
dose arithmetic; this module decides what a creatinine clearance or a
creatinine course does to orders, held drugs, discharge and dialysis (Issue
#3994, design `docs/superpowers/specs/2026-11-28-modular-hooks-design.md`
section 3.2). Everything here is RNG-free.

## Scope

- **In scope**:
  - `clearance.py` — the one Cockcroft-Gault formula (`cockcroft_gault`,
    Issue #4136): every caller passes its own coefficients and edge policy
    (`guard`), so the antibiotic and anticoagulant dose and the VTE
    prophylaxis dose share the arithmetic without changing a value.
  - `dose_tiers.py` — the clearance-based dose tiers of the VTE prophylaxis
    (`creatinine_series`, `dose_periods`, Issue #4200): pure functions over
    the record's creatinine results; the coefficients and the CrCl threshold
    stay in `prophylaxis/reference_data/prophylaxis_rules.yaml` and are passed in.
  - `renal_antibiotic_dose.py` — the Cockcroft-Gault creatinine clearance of
    a patient at a time (`creatinine_clearance`, shared with the
    anticoagulant start of a complication) and the renal dose band of an
    antibiotic order, decided once per order at its first dose
    (`apply_renal_dose`, `keeps_first_dose`); bands in
    `reference_data/renal_antibiotic_dosing.yaml` (a drug is listed for a
    country only where that country's label states clearance bands).
  - `aki_response.py` — the KDIGO 2012 AKI definition applied to the stay's
    creatinine (`aki_course`), the AKI onset dated by the lab
    (`date_aki_complications`), the drugs held while AKI is active
    (`holds_for_aki`) and while lactate is high (`holds_for_lactate`,
    `lactate_course`), the discharge gate and its extension
    (`has_unresolved_discharge_findings`, `discharge_extension_days`) and the
    same checks over recorded CIF records for the narrative
    (`*_from_records`); rules in `reference_data/aki_response.yaml`.
  - `renal_replacement.py` — intermittent hemodialysis for AKI whose
    potassium or total CO2 persists after the medical response
    (`is_renal_replacement_due`, `start_session`, `decay_dialysis_clearance`);
    rules in `reference_data/renal_replacement.yaml`.
- **Out of scope**: the renal state and its coupling
  ([`physiology`](../physiology/README.md)); dose arithmetic of orders
  ([`order`](../order/README.md)); the MAR hold chain and the admission
  renal holds, whose drug list (`renal_medication_rules.yaml`) and readers
  are [`drug_safety`](../drug_safety/README.md)'s (Issue #4207); the
  hyperkalemia response ([`drug_safety`](../drug_safety/README.md)); the
  inputs the VTE prophylaxis passes to `cockcroft_gault` (its age, weight,
  creatinine series and dose periods stay in
  [`prophylaxis`](../prophylaxis/README.md)). The
  hold functions `holds_for_aki` and `holds_for_lactate` and `lactate_course`
  stay in `aki_response.py` until their own moves.

## Public API

`__init__.py` is empty; consumers import the non-underscore submodules:

```python
from clinosim.modules.renal.clearance import (
    cockcroft_gault,               # (age_years, weight_kg, creatinine_mg_dl, sex, *, age_base, denominator, female_factor, guard) -> mL/min or None
)
from clinosim.modules.renal.dose_tiers import (
    creatinine_series,             # (record, unit) -> [(datetime, mg/dL)], oldest first
    dose_periods,                  # (series, *, start, end, crcl_of, crcl_below) -> [(from, reduced)]
)
from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalDoseContext,              # (results, country, home_creatinine=None) — the stay's results, the country and the home creatinine a dose decision reads
    RenalAntibioticDosing,         # model of reference_data/renal_antibiotic_dosing.yaml
    creatinine_clearance,          # (patient, encounter_id, admission_datetime, at, context) -> mL/min or None
    estimated_gfr_at,              # (patient, at, context) -> mL/min/1.73 m2 or None — the eGFR of the creatinine creatinine_clearance reads (Issue #4548)
    estimated_gfr_of_creatinine,   # (patient, at, creatinine, country) -> mL/min/1.73 m2 or None — the country equation at the age in completed years (Issue #4548)
    keeps_first_dose,              # (order, country) -> bool — the label fixes the first dose apart from the band
    apply_renal_dose,              # (order, patient, admission_datetime, at, context) -> None — rewrites the order in place
    OralBandDecision,            # (withhold, dose, adjusted) — the renal decision on a discharge item (Issue #4176)
    has_oral_band,            # (drug_id, country) -> bool — the drug has an oral discharge band
    has_renal_review_rule,         # (order, country) -> bool — the daily renal review reads the order: an antibiotic rule, or an oral order of a drug with an oral band (Issue #4422)
    oral_band_decision,          # (drug_id, country, dose, per_day, crcl, *, vte=False) -> OralBandDecision or None
    treats_venous_thromboembolism, # (patient, disease_id="") -> bool — the anticoagulant treats venous thromboembolism, so vte_withhold_max_crcl applies (Issue #4285)
    OralRenalDose,                 # (decision, crcl) — the oral band decision on a home drug's admission order (Issue #4319)
    oral_renal_dose_at_placement,  # (drug_id, dose, per_day, patient, encounter_id, admission_datetime, first_dose_at, context, disease_id="") -> OralRenalDose or None — the discharge item's band, decided when the order is placed
    oral_withhold_reason,          # () -> str — the reason logged when the band withholds a home drug at admission
    apply_renal_dose_at_placement, # (order, patient, admission_datetime, first_dose_at, context) -> bool — the decision when an order is placed, from the creatinine resulted by its first dose, else the home creatinine (Issue #4179)
    has_renal_dose_rule,           # (order, country) -> bool — the drug has a renal dose rule in that country
    RenalDoseReview,               # (result_datetime, crcl, regimen) — a later creatinine that changes an order's regimen (Issue #4316)
    review_renal_dose,             # (order, patient, admission_datetime, context, *, decided_at, disease_id="") -> RenalDoseReview or None — the review of a running order from the latest creatinine resulted after decided_at, from its written regimen (Issue #4316); an oral band order from the latest creatinine of the stay, withhold included (Issue #4422)
    written_renal_regimen,         # (order) -> dict — the regimen fields of an order as written, before a band rewrites them (Order.renal_written_regimen)
)
from clinosim.modules.renal.aki_response import (
    AkiResponseRules, LactateHoldRules,   # models of reference_data/aki_response.yaml
    load_aki_response_rules,            # () -> AkiResponseRules (cached)
    AkiCourse,                     # per-result AKI course: .is_active, .is_active_at(at), .is_worsening
    aki_course,                    # (results) -> AkiCourse — KDIGO 2012 over the creatinine results
    date_aki_complications,        # (complications, results, admission_datetime) -> complications with AKI dated by the lab
    holds_for_aki,                 # (drug) -> bool
    AkiHoldResume, aki_hold_resume_when,  # the restart rule of a drug the AKI course held at discharge (Issue #4350)
    stay_baseline_creatinine,      # (results) -> float | None — the stay's lowest creatinine
    is_renal_recovered,               # (creatinine, baseline) -> bool — below ratio x baseline: the AKI definition no longer met
    LactateCourse, lactate_course, holds_for_lactate,
    fever_persists,                # (vitals) -> bool
    has_unresolved_metabolic_findings, # (results) -> bool — potassium / total CO2 of kidney failure
    has_unresolved_discharge_findings, # (course, vitals, results=(), dialysis_recent=False) -> bool
    discharge_extension_days,      # (course, vitals, results=(), dialysis_recent=False) -> int
    findings_unresolved_blocks_release,   # (unresolved) -> bool — discharge criterion (Issue #4142)
    findings_unresolved_keeps_at_ceiling, # (unresolved, los_ceiling, target_los, course, vitals, results=(), dialysis_recent=False) -> bool — kept up to target_los + discharge_extension_days
    is_aki_active_from_records,       # (records) -> bool — over OrderResult objects or their JSON dicts
    fever_persists_from_records,
    has_unresolved_discharge_findings_from_records,
    has_unresolved_metabolic_findings_from_records,
)
from clinosim.modules.renal.renal_replacement import (
    RenalReplacementRules,         # model of reference_data/renal_replacement.yaml
    load_renal_replacement_rules,       # () -> RenalReplacementRules (cached)
    is_indication_present,            # (results) -> bool
    is_renal_replacement_due,         # (day_results, state, *, day, first_indication_day) -> bool
    start_session,                 # (state) -> None — sets state.dialysis_clearance
    decay_dialysis_clearance,      # (state) -> None — the effect of the last session wears off
    RenalReplacementStep,          # (first_indication_day, last_session_day, procedure) — what the day's response changed
    renal_replacement_step,        # (aki, day_results, state, *, day, first_indication_day, last_session_day, patient_id, encounter_id, country, day_start, performer_id) -> RenalReplacementStep
)
```

`renal_replacement_step` is the inpatient day's renal replacement response
(Issue #4140): `_run_daily_loop` calls it after the hyperkalemia response and
the AKI course and before the lactate course, and applies the returned
indication day, session day and procedure to the stay; a due session also
sets `state.dialysis_clearance` (`start_session`) at that point of the day.

## Determinism

Not applicable — the module draws no random number: every function is a
pure function of the stay's results, the order or the state. It registers no
seed offset.

## Dependencies

- `clinosim.codes.drugs` — `drug_ref`, `all_drug_ids`, `drug_classes`,
  `drug_key`.
- `clinosim.countries` — `country_code`.
- `clinosim.datafiles` — `load_data_yaml`, `load_validated_yaml`.
- `clinosim.fired_counters` — `count` (the refactoring-proof counters).
- `clinosim.modules.observation.engine` — `canonical_lab_name` (`dose_tiers.py`, the creatinine results of a record).
- `clinosim.locale.i18n` — `t` (the dose-adjustment intent note);
  `clinosim.locale.loader` — `load_medication_hold_reasons` (the hold reason
  of the rules models).
- `clinosim.types.clinical` — `PhysiologicalState`;
  `clinosim.types.encounter` — `Order`, `OrderResult`, `VitalSignRecord`.
- `clinosim.modules.drug_safety.hyperkalemia` — `load_hyperkalemia_rules` (lazy
  import: the potassium treatment threshold of the dialysis indication and
  of the unresolved-findings gate).
- `clinosim.modules.population.encounter_anthropometry` —
  `encounter_weight_kg` (lazy import: the weight charted on the encounter
  for the clearance and a per-kg dose).
- `pydantic` — the rules models (`extra="forbid"`, frozen).
- `clinosim.modules.procedure.engine` — `build_dialysis_session_procedure`
  (the Procedure of a hemodialysis session, Issue #4140);
  `clinosim.types.procedure` — `ProcedureRecord`.
- `clinosim.modules.order.dose_text` — `parse_strength`, `rewrite_dose`, `StrengthVariant` (`renal_antibiotic_dose.py`, the written strength a renal band reads and rewrites, Issue #4507).
- `clinosim.modules.physiology.egfr` — `estimated_gfr` (lazy import: the eGFR of a creatinine for a drug label stated in eGFR, `renal_antibiotic_dose.estimated_gfr_of_creatinine`, Issue #4548); `clinosim.age_bands` — `age_in_years`.

## Constants and configuration

All values are in `reference_data/`; each file is validated at load by its
Pydantic model.

- [`reference_data/renal_antibiotic_dosing.yaml`](reference_data/renal_antibiotic_dosing.yaml)
  — the Cockcroft-Gault parameters and, per drug and country, the clearance
  bands (dose factor, absolute daily dose or dose in mg per administration, and
  interval) of the labels that were read (Issues #3638, #3961, #3971); a
  further column of the same table for another written dose is a `columns`
  entry (Issue #4063); `oral_bands` holds the oral bands of discharge
  prescription items in the same schema, with `withhold_max_crcl` for the
  clearance at which the label rules the drug out (Issue #4176).
- [`reference_data/aki_response.yaml`](reference_data/aki_response.yaml) — the
  AKI definition (absolute rise, ratio, recovery fall), the drugs held during
  AKI, the lactate hold, the fever and the extension caps of the discharge gate
  (Issues #3281, #3538, #3539, #3637, #3642, #3830).
- [`reference_data/renal_replacement.yaml`](reference_data/renal_replacement.yaml)
  — the hemodialysis indication, the session effect and its rebound (Issue
  #3830, KDIGO 2012 5.1.1).

## Directory contents

```
clinosim/modules/renal/
  __init__.py                    empty (import the submodules)
  clearance.py                   the one Cockcroft-Gault formula (coefficients and edge policy from the caller)
  dose_tiers.py                  creatinine series and dose tiers of the VTE prophylaxis (Issue #4200)
  renal_antibiotic_dose.py       Cockcroft-Gault clearance and the antibiotic renal dose bands
  aki_response.py                KDIGO AKI course, held drugs, AKI dating, discharge gate, lactate course
  renal_replacement.py           intermittent hemodialysis indication, session and wearing off
  reference_data/
    renal_antibiotic_dosing.yaml  antibiotic renal dose bands per drug and country
    aki_response.yaml             AKI definition, drugs held, lactate hold, discharge gate
    renal_replacement.yaml        hemodialysis indication, session effect and rebound
  SPEC.md                        design reference (not runtime)
```

## Enricher wiring

Not applicable — the module is called imperatively by the simulator, not
registered with `register_builtin_enrichers`.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Inpatient daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | `aki_course` after the day's results, the dialysis session and its wearing off, the discharge gate and extension, `creatinine_clearance` for the anticoagulant a complication starts. |
| MAR generator | [`clinosim/modules/order/mar.py`](../order/mar.py) | The AKI and lactate holds of scheduled doses (the renal dose is decided at placement, Issue #4179). |
| Discharge prescription | [`clinosim/simulator/discharge_rx.py`](../../simulator/discharge_rx.py) | Drugs held at discharge while AKI is active or lactate is high; `creatinine_clearance` at discharge and `oral_band_decision` for the items of a drug with an oral discharge band (Issue #4176). |
| Unknown-condition path | [`clinosim/simulator/unknown_condition.py`](../../simulator/unknown_condition.py) | Builds a `RenalDoseContext` (with the home creatinine) to decide its supportive orders at placement (Issue #4179). |
| Antibiotic enricher (hospital-acquired infections) | [`clinosim/modules/antibiotic/enricher.py`](../antibiotic/enricher.py) | `apply_renal_dose` and `keeps_first_dose` when an empirical or narrowed HAI order is written (Issue #4019). |
| VTE prophylaxis | [`clinosim/modules/prophylaxis/engine.py`](../prophylaxis/engine.py) | `cockcroft_gault` (unguarded) for the enoxaparin renal dose (Issue #4136); `creatinine_series` and `dose_periods` for its dose tiers (Issue #4200). |
| Narrative | [`clinosim/modules/document/narrative/`](../document/narrative/README.md) | `*_from_records` gates of the discharge instructions and the nursing discharge line. |
| Discharge criteria | [`clinical_course/discharge_criteria.py`](../clinical_course/discharge_criteria.py) | The unresolved-findings entry of `DISCHARGE_CRITERIA` (`findings_unresolved_blocks_release`, `findings_unresolved_keeps_at_ceiling`, Issue #4142). |
| Daily-loop placement | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | `has_renal_dose_rule` and `apply_renal_dose_at_placement` when the daily loop places an antibiotic (`_decide_dose_at_placement`, Issue #4179). |
| Placement of every order | [`clinosim/modules/order/renal_placement.py`](../order/renal_placement.py) | `has_renal_dose_rule`, `apply_renal_dose_at_placement` and `keeps_first_dose` for every placed order (`decide_renal_dose_at_placement`, Issue #4179). |
| Renal dose review | [`clinosim/modules/order/renal_placement.py`](../order/renal_placement.py) | `review_renal_dose` for each running order once a later creatinine is resulted (`renal_dose_changes`, called by `simulator/daily_loop.py::_review_renal_doses`, Issue #4316). |

## Testing

```bash
pytest tests/unit/modules/renal -q
```

The tests of the module are in
[`tests/unit/modules/renal/`](../../../tests/unit/modules/renal/); the command
that runs every test of a module is in
[`tests/README.md`](../../../tests/README.md#run-the-tests-of-one-module).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
