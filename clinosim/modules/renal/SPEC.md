# renal — Renal Care Decisions

## Purpose
Decide what a patient's kidney function does to the care of an inpatient stay: the dose and interval of an intravenous antibiotic, the drugs held and the discharge delayed while acute kidney injury (AKI) lasts, and intermittent hemodialysis. The module owns these decisions and their reference data; `physiology` owns the renal state and `order` owns dose arithmetic (design `docs/superpowers/specs/2026-11-28-modular-hooks-design.md`, section 3.2).

## Inputs
- The stay's `OrderResult` list (creatinine, potassium, total CO2, lactate) and `VitalSignRecord` list (temperature).
- An `Order`, the patient (age, sex, weight charted on the encounter) and a `RenalDoseContext` (the results, the country and the patient's home creatinine, Issue #4179) for a dose decision.
- A `PhysiologicalState` for the dialysis session.

## Outputs
- A rewritten antibiotic `Order` (dose, unit, frequency, display name, intent note, `renal_crcl_ml_min`, `renal_dose_adjusted`).
- An `AkiCourse`, the AKI complication entries dated by the lab, and the booleans and day counts of the discharge gate.
- A session of hemodialysis (`start_session` sets `state.dialysis_clearance`; `decay_dialysis_clearance` lets it wear off).
- No random draw and nothing written to CIF directly.

## Dependencies
- `drug_safety.hyperkalemia` (the potassium treatment threshold) and `population.encounter_anthropometry` (the charted weight), both lazy.
- `codes.drugs`, `countries`, `datafiles`, `locale`, `types`, `fired_counters`.
- `procedure.engine` (the Procedure of a hemodialysis session).

## Confirmed Specifications

### Antibiotic renal dose bands (`renal_antibiotic_dose.py`)
- The creatinine clearance is the Cockcroft-Gault estimate of the age at admission, the weight charted on the encounter and the latest creatinine resulted by the time of the decision (else the stay's first); it is `None` for a minor or when no creatinine or weight gives one.
- A listed drug and country gets its band at the order's first dose, once per order (an order that already carries a recorded clearance is not decided again); a one-time dose, an oral order, an unlisted drug or country and a patient without a clearance are left as written. A band never makes an order more frequent than written.
- A band states a dose factor, an absolute daily dose or a dose in mg per administration, and an interval; `first_dose_unchanged` keeps the label's initial dose apart from the maintenance table. Every value and its label source are in `reference_data/renal_antibiotic_dosing.yaml`.
- A rule's `columns` are further columns of the same label table: an order written with exactly a column's `reference_dose_mg` takes that column's bands, any other order the rule's own (Issue #4063: US piperacillin / tazobactam 3.375 g beside 4.5 g). The column is chosen by the written dose only, not by the order's indication.
- The Cockcroft-Gault value is the one formula of `clearance.py` (`cockcroft_gault`, Issue #4136), called with the coefficients of `renal_antibiotic_dosing.yaml` and the guarded edge policy (`guard=True`: `None` for a weight or creatinine that is not positive, or an age at or above `age_base`).
- An antibiotic the daily loop places is decided when it is placed (`apply_renal_dose_at_placement`, Issue #4179): the same decision for its first dose, from the results of the stay so far, so the order states the regimen that is given before any step reads it. Every placement site decides this way (the admission orders, the complication antibiotic and the unknown-condition stay through `order.renal_placement.decide_renal_dose_at_placement`); the MAR decides no dose.
- At placement the decision reads only what is known then (Issue #4179): the latest creatinine resulted by the order's first dose, else `RenalDoseContext.home_creatinine` (the patient's chronic baseline creatinine, `physiology.engine.baseline_creatinine`); a creatinine resulted after the first dose is not read, and with neither the order stays as written. A drug whose label fixes the first dose (`first_dose_unchanged`) is decided at placement too; `apply_renal_dose_at_placement` returns whether it decided the order, and the caller records the written first dose on it (`Order.renal_first_dose`). `apply_renal_dose` (the latest result by the first dose, else the stay's first) remains for the orders written once the stay's results are known (the hospital-acquired infection antibiotics).
- A creatinine resulted after an order's first dose is reviewed (`review_renal_dose`, Issue #4316): the latest such result gives the clearance, and the order as written (`Order.renal_written_regimen`, recorded by the band when it rewrites an order) is decided for it by the same bands; a regimen that differs from the running order's (a band change in either direction, a recovered clearance giving the written regimen again) is returned for the order module to write as a stop marker and a replacement order (`order.renal_placement.renal_dose_changes`). A result that gives the same regimen changes nothing.

### Oral discharge bands (`renal_antibiotic_dose.py`, Issue #4176)
- A discharge prescription item of a drug listed under `discharge_oral` of `renal_antibiotic_dosing.yaml` (edoxaban US and JP, acamprosate US) is decided by `discharge_renal_dose` for the creatinine clearance at discharge, computed by `creatinine_clearance` (the latest creatinine resulted by the discharge time, the age at admission, the weight charted on the encounter, adults only), so the inpatient dose and the discharge item of one stay read one clearance.
- The band is the first whose `max_crcl` the rounded clearance does not exceed; it states `dose_mg` at the label's `interval_hours`. The lowest applicable dose wins: an item written at or below the band dose (a dose already lowered by another rule, such as the edoxaban weight reduction) or with another cadence keeps its dose, and so does a clearance above every band.
- `withhold_max_crcl`: at a rounded clearance up to it the label contraindicates the drug or does not recommend it; the item is left off the prescription and logged as a discharge hold. The bands and their label quotes are in the YAML; a drug whose label states no clearance (JP acamprosate) is not listed.
- A discharge rule may have no band, only `withhold_max_crcl` (Issue #4285): JP apixaban and warfarin, whose inserts contraindicate the drug below a clearance of 15 mL/min or in severe renal impairment and state no clearance dose; an antibiotic rule and any rule without `withhold_max_crcl` still states at least one band. The rule applies to every discharge item, a continued home medication included. US apixaban and warfarin are not listed (their labels state no renal withhold).
- The same bands decide the in-hospital order of a continued home medication of a listed drug (Issue #4319): `oral_renal_dose_at_placement` (called through `order.renal_placement.decide_home_medication_renal_dose`) applies the band function of `discharge_renal_dose` when the order is placed, for its first dose, from the creatinine resulted by then, else the patient's home creatinine (the creatinine choice of `apply_renal_dose_at_placement`). A band below the dose gives the band's dose; a clearance at or below `withhold_max_crcl` withholds the drug, which is not ordered and is logged with `oral_withhold_reason`. One band therefore gives a drug one renal dose in hospital and at discharge, and a new band for a home drug is a data change (an entry under `discharge_oral` with its label quoted). A banded drug has no action in `drug_safety`'s `renal_medication_rules.yaml` (one admission renal rule per drug).

### Cockcroft-Gault formula (`clearance.py`)
- `cockcroft_gault(age_years, weight_kg, creatinine_mg_dl, sex, *, age_base, denominator, female_factor, guard)` is `(age_base - age) x weight / (denominator x creatinine)`, times `female_factor` when the sex starts with "F" (any case), evaluated in that order so every caller's float result is unchanged by sharing it.
- The coefficients and the edge policy are the caller's: the antibiotic and anticoagulant dose (`renal_antibiotic_dose.creatinine_clearance`) passes `renal_antibiotic_dosing.yaml` `cockcroft_gault` with `guard=True`; the VTE prophylaxis (`prophylaxis/engine.py`) passes `prophylaxis_rules.yaml` `creatinine_clearance` with `guard=False` (no bound: it checks the weight and keeps only positive creatinine itself, and an age above the age term gives a negative value). The age, weight and creatinine each caller chooses stay the caller's; unifying them is a later behavior-changing step.

### VTE prophylaxis dose tiers (`dose_tiers.py`)
- `creatinine_series(record, unit)` lists the record's resulted creatinine values in `unit`, oldest first (a result without a time or a value, or in another unit, is left out). `dose_periods(series, *, start, end, crcl_of, crcl_below)` gives when each dose tier begins: the tier at `start` follows the latest result at or before it; the dose is reduced once, at the first later result with a clearance below `crcl_below`, and stays reduced. Pure, no RNG; the coefficients and the threshold are the caller's (`prophylaxis_rules.yaml`). Moved from `prophylaxis` unchanged (Issue #4200).

### AKI response (`aki_response.py`)
- The KDIGO 2012 definition (Recommendation 2.1.1) is applied to every creatinine result; the injury is sticky from the first result that meets it until a result falls by `recovery_fall_fraction` from the peak since the injury began.
- While the latest creatinine meets the definition, scheduled doses of the held drugs are held, and at discharge the same drugs are left off the prescription; metformin is also held while the lactate is at or above its hold threshold.
- The AKI complication is dated at the first creatinine that meets the definition, never earlier than the day the daily loop recorded, and is not recorded when no creatinine of the stay meets it.
- The discharge gate keeps the patient in hospital, within an extension cap, while AKI has not begun to recover, a fever persists, the potassium or total CO2 of kidney failure persists, or a hemodialysis session was recent; at the cap the stay ends in a facility. Values and sources: `reference_data/aki_response.yaml`.
- These findings are the last named discharge criterion of `clinical_course.discharge_criteria` (Issue #4142): `findings_unresolved_blocks_release` blocks an early release while they hold, and `findings_unresolved_keeps_at_ceiling` keeps the patient at the stay ceiling while `los_ceiling < target_los + discharge_extension_days(...)` (the fever cap while a fever persists, otherwise the kidney cap); the cap is read only while the findings are unresolved.

### Renal replacement (`renal_replacement.py`)
- A session is due on a hospital day when the day's potassium or total CO2 meets the indication, the kidney function has not recovered and the indication already held `medical_response_days` earlier. A session sets the effective clearance and the labs rebound as it wears off. Values and sources: `reference_data/renal_replacement.yaml`.
- The daily loop calls `renal_replacement_step` once per hospital day, after the hyperkalemia response and the AKI course of the day's results and before the lactate course; it returns the first indication day, the latest session day and the session's Procedure (or none), and the loop applies them to the stay. The session's state change happens inside the call (Issue #4140).

### Not in this module
The hold chain of the MAR and the renal drug list of the admission and discharge holds (`drug_safety/reference_data/renal_medication_rules.yaml`, moved to `drug_safety` in Issue #4207), the unification of the two callers' Cockcroft-Gault inputs and edge policies and the dosing at placement (later, separately proven steps of the design, sections 5.1 and 5.2).

The hold chain of the MAR and `reference_data/renal_medication_rules.yaml` (to `drug_safety`), the unification of the two callers' Cockcroft-Gault inputs and edge policies (later, separately proven steps of the design, sections 5.1 and 5.2); the dosing at placement is done (Issue #4179).
