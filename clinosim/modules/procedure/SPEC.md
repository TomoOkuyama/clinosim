# procedure — Surgical & Procedural Workflows

> The implemented API, files and consumers are in [`README.md`](README.md);
> this page specifies the behaviour. What was designed and not built is listed
> under "Not implemented" at the end.

## Purpose
Generate the procedure records of a stay: one surgical operation for a protocol that requires surgery, the bedside and interventional procedures a disease and severity call for, the endotracheal intubation when the airway threshold is crossed, and the post-operative physical therapy sessions.

## Inputs
- the patient (age, chronic conditions), the disease id, the encounter id and admission time, the severity and the country
- the disease protocol's `procedure` block (`type`, `typical_duration_minutes`, `estimated_blood_loss_ml`, `anesthesia`, `time_to_surgery`, `approach`, `implants`, `alternatives`, `by_diagnosis`; validated by `disease/protocol_blocks.py`)
- the procedure catalog (`clinosim.codes.procedures`, `codes/data/clinosim-procedure-catalog.yaml`) and `reference_data/procedure_rules.yaml`
- `locale/<cc>/care_practice.yaml` (`time_to_surgery_hours`, `rehab_session_minutes`)
- the stay's RNG, passed by the caller, and the performer ids (attending, surgeon, anesthesiologist, rehabilitation therapist) the simulator assigns

## Outputs
- `ProcedureRecord` and `RehabSession` (`clinosim/types/procedure.py`)
- for a surgery, the physiology deltas the caller applies (`state_impacts`)

## Dependencies
- `disease` (the protocol, the stroke lesion side), `imaging` (the operated side of hip, knee and wrist operations), `document` (disease exam text for the encounter conditions), `encounter` (condition ids), `clinosim.codes` (procedure catalog and SNOMED metadata), `locale` (care practice, code mapping)
- the callers are `simulator/inpatient.py` (surgery, bedside, rehabilitation), `simulator/emergency.py` (bedside) and `simulator/daily_loop.py` (intubation)

## Specification

### Surgery (`simulate_surgery`)
Called by `simulator/inpatient.py` when the protocol's `requires_surgery` holds for the stay's diagnosis (`surgery_for_diagnosis`; a protocol may name the operation, or none, per diagnosis in `procedure.by_diagnosis`); the number of operating rooms comes from the hospital operations configuration (`resource_capacity.operating_rooms`, default 2). The values are in `reference_data/procedure_parameters.yaml` (surgery, bedside procedures and rehabilitation; loaded by `_parameters.py`) unless a protocol key overrides them; the state-impact coefficients are in `_surgery_thresholds.py`.
- Time to surgery: one normal draw, the country default of `care_practice.yaml` (mean, SD and floor in hours: Japan 48, 24, 12; US 24, 12, 6) or the protocol's `procedure.time_to_surgery.<country>` (`mean_hours`, `sd_hours`; the floor drops to half the declared mean when that is lower).
- Duration: normal draw, the protocol's `typical_duration_minutes` or 90 min (SD 30), at least 30 min.
- Anesthesia: the protocol's `anesthesia` text (default "spinal or general"); when it allows spinal, spinal with probability 0.6, otherwise general.
- ASA class: 2 by default; 3 with two or more chronic conditions or age 80 or more; 4 with three or more chronic conditions and age 85 or more.
- Estimated blood loss: normal draw, the protocol's `estimated_blood_loss_ml` or 300 mL (SD 150), at least 50 mL.
- Intra-operative complications: excessive bleeding with probability 0.03 (blood loss doubled) and anesthesia hypotension with probability 0.01; the outcome is "success" with none and "partial" otherwise, and each complication has a SNOMED code (`codes/data/procedure-snomed-metadata.yaml`).
- Operation: the protocol's own `procedure` (merged with the diagnosis override of `by_diagnosis`), or one of its `alternatives` drawn by probability (hip fracture: ORIF or hemiarthroplasty, with the implant drawn when the alternative states a choice). Codes (K-code for Japan, CPT for the US), the surgical `approach`, `implants_used` (the protocol's list, else the catalog's), `specimens_sent` (catalog) and the operating room (`loc-or-N`, N drawn from the number of rooms) are recorded; side, access site and target vessel come from `details.procedure_details` (the stay's canonical side where one exists, e.g. the stroke lesion side or the imaged side, else one draw).
- State impacts: `anemia_level` +`EBL / 5000` when blood loss exceeds 200 mL, `volume_status` +0.10, `inflammation_level` +0.10, and `perfusion_status` -0.10 when blood loss exceeds 800 mL.
- Only surgery records blood loss and an ASA class; every other `ProcedureRecord` leaves them unset.

### Bedside and interventional procedures (`generate_bedside_procedures`)
The rules of `reference_data/procedure_rules.yaml` (`bedside_rules`, matched by disease id; `isolated_rules` for pacemaker, craniotomy, ileus tube and bowel resection, drawn in a second loop; the stent or bypass of an acute MI is chosen by `revascularization.yaml`, not here) give each candidate procedure a base probability; the highest across matching rules is used, multiplied by the severity (severe 1.3, moderate 1.0, mild 0.5, capped at 1) and drawn once. A procedure that fires is placed `max(0.5, Exp(mean 6))` hours after admission with a normal duration (catalog `duration_minutes`, default 30 min, SD 10, at least 10); its codes, names and anesthesia come from the catalog, its performer is the encounter's attending, and a procedure with no code for the country is still recorded except an isolated intervention, which is not dispatched without a code.

### Intubation (`build_intubation_procedure`)
Built by the daily loop when the airway threshold is crossed: CPT 31500 / K-code J044, sedation, the catalog's mean duration, no RNG draw.

### Rehabilitation (`generate_rehab_sessions`)
For a surgical stay: one PT session a day from post-operative day 1 up to the stay's target length of stay, the first day always held and each later day skipped with probability 0.1. Session length is `rehab_session_minutes` of the country (Japan 40 min, US 30), at 10:00. The activities (three of the phase's list) follow the phase: early up to day 3 (bed exercises, sitting up, standing with assist), mid up to day 14 (walker ambulation, stair practice, transfer training), late after that (independent ambulation, ADL practice, stair climbing). Pain is a normal draw (mean `4 - 0.1 x day`, SD 1.5) clipped to 0-10 and participation is "fair" above 6; a session is refused with probability 0.05 (then progress is "unable_to_assess"); otherwise progress is "improved" after day 3 and "stable" before. `therapist_id` is the roster physical therapist of the stay (`staff.assign_rehab_therapist`), given by the caller. `RehabSession` has `session_id`, `therapy_type`, `therapist_id`, `session_datetime`, `duration_minutes`, `day_post_op`, `activities`, `patient_participation`, `pain_score` and `functional_progress`.

### Records of the operation
- Site details (Issue #3549): side of a paired-site operation (craniotomy,
  arthroplasty, fracture fixation), arterial access site and target vessel of
  a PCI, insertion vein (and side) of a central line, recorded on the procedure
  record and stated in the operative / procedure note
- The operative or procedure note lists the implants (or "none" when the list is empty), the specimens and the aftercare plan of the catalog entry's `aftercare` category.

## Not implemented
The original design described more than the code does: a workflow state machine from order through pre-operative assessment, consent, scheduling, anesthesia, PACU and ward transfer, with the `AnesthesiaRecord`, `PreOpAssessment`, `PostOpOrder` and `ProcedureComplication` outputs and an `execute_procedure` entry driven by the order module; post-operative complication sampling (surgical site infection, DVT or PE, nausea, urinary retention, delirium, wound dehiscence) as part of the procedure module; the intra-operative effects as `InterventionEffect` objects (transfusion at an estimated blood loss over 800 mL, intra-operative fluid); the ASA class distribution of the whole population; the consent, surgeon-hierarchy and anesthesia-staffing differences between Japan and the US; OR scheduling, PACU queues and emergency bumping of elective cases; OT and ST sessions and rehabilitation hospitals; and FIM scoring with the hip-fracture FIM trajectory. Post-operative complications of a stay arise from the clinical-course complication blocks of the disease protocol (see the [clinical_course SPEC](../clinical_course/SPEC.md)).
