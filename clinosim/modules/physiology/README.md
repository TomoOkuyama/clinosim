# `clinosim.modules.physiology` — physiology-state engine + lab / vital derivation

## Purpose

Owns clinosim's hidden physiological state model — the axes that
downstream lab values, vital signs, and medication responses derive
from. Given a patient's `PatientPhysiologicalProfile` +
`ChronicCondition` list, `initialize_state` builds a
`PhysiologicalState`; `apply_state_delta` +
`apply_coupling_rules` advance it; `derive_lab_values` +
`derive_vital_signs` + `derive_observed_vitals` project it into
concrete lab / vital measurements at a moment in time. This is the
"realism core" — every clinical value seen outside is a projection
of this state.

Where [`clinical_course`](../clinical_course/README.md) decides
"how the state should move on the next day", `physiology` defines
"what the state means for this patient's labs and vitals right now"
and applies day-scale deltas requested by clinical_course.

## Scope

- **In scope**: `PhysiologicalState` initialisation from patient
  reserves + chronic conditions with per-condition severity-scaled
  coupling (CKD, HF, cirrhosis, atrial fib, asthma, COPD, IHD, …),
  in-place state update via `apply_state_delta` +
  `apply_coupling_rules`, `apply_disease_onset` shift on a new
  admission, HbA1c resolution (`hba1c_latent_at` reads the
  longitudinal latent; `hba1c_from_glycemic_control` is the
  protocol-override / fallback path), the two flag-derivation helpers
  `scenario_flags_from_protocol(protocol)` and
  `medication_flags_from_context(patient, medication_orders,
  admission_date, current_day)` — the canonical single edit points
  for scenario / medication-driven lab lifts (AD-57 sibling J5
  pattern), `derive_lab_values(**flags, …)` covering 44 analytes,
  `derive_vital_signs` (deterministic baseline + physiology delta),
  `derive_observed_vitals` (the same vitals plus measurement noise; the temperature diurnal term is in `derive_vital_signs`),
  `canonical_state_vars()` for cross-module reflection, and the
  lipid panel (`lipid_panel` / `patient_lipid_panel`) with the statin /
  ezetimibe LDL reduction from `statin_response.py`, and the eGFR
  equation `egfr.estimated_gfr(creatinine, age, sex, height_cm, country)`
  (Issue #3019; `locale/<cc>/egfr_equation.yaml`: JP JSN / Uemura 2014,
  US CKD-EPI 2021 / bedside Schwartz, none below the youngest age an
  equation covers). `observation.true_labs.relate_egfr_to_creatinine`
  reports every eGFR (every encounter path and the chronic-medication
  monitoring enricher) as this equation on the creatinine drawn with it.
- **Out of scope**: temporal trajectory selection
  ([`clinical_course`](../clinical_course/README.md)); the observed
  values as they land in CIF ([`observation`](../observation/README.md));
  disease definitions ([`disease`](../disease/README.md)); ordering
  rules ([`order`](../order/README.md)); FHIR emission
  ([`output`](../output/README.md)).

## Public API

`__init__.py` is empty; consumers import directly from
`clinosim.modules.physiology.engine`:

```python
from clinosim.modules.physiology.engine import (
    # State
    initialize_state,                 # (profile, conditions, patient_id="") -> PhysiologicalState
    apply_state_delta,                # (state, var, delta) -> None (in place)
    apply_disease_onset,              # (state, severity, initial_impact, acid_base_type="metabolic") -> PhysiologicalState
    apply_coupling_rules,             # (state) -> None (in place)
    update,                           # (state, directive: StateChangeDirective, time_step: timedelta) -> PhysiologicalState
    state_at,                         # (pre, post, fraction) -> PhysiologicalState — the state at a share of a step, every variable linear between pre and post (Issue #4546)
    state_during_stay,                # (day_states, admission_datetime, when) -> PhysiologicalState — the state at a time of a stay from the states at the edges of its hospital days (Issue #4546)
    lab_state_lag,                    # (lab_name) -> timedelta — how long before its draw a result reads the state (CRP 24 h, others none; Issue #4546)
    canonical_state_vars,             # () -> frozenset[str]
    hba1c_from_glycemic_control,      # (glycemic_control) -> float (HbA1c %)
    glycemic_control_from_hba1c,      # (hba1c) -> float — the inverse, clamped to 0-1; a diabetic's baseline glucose reads it at the HbA1c latent (Issue #4547)
    hba1c_latent_at,                  # (patient, when) -> float | None (longitudinal HbA1c latent)
    clamp,                            # (value, lo, hi) -> float
    room_air_saturation,              # (state, baseline_spo2, *, pulmonary_inflammation=True) -> float
    po2_from_saturation,              # (saturation_pct) -> float

    # Flag helpers (AD-57 canonical single edit points)
    scenario_flags_from_protocol,     # (protocol) -> {"causes_X": bool, ...}
    medication_flags_from_context,    # (patient, medication_orders, admission_date, current_day) -> {"on_warfarin": bool, "warfarin_effect": float, "ldl_reduction": float}; warfarin_effect: share of the effect on the day, rising over the onset after a start and falling over the washout after a stop (Issues #4178, #4274)

    # Derivations
    derive_lab_values,                # (state, sex, age, has_diabetes=False, rng=None, hour=6, **flags,
                                      #  hba1c_latent=None, ldl_reduction=0.0, ldl_latent=None) -> dict[analyte, float]
    lipid_panel,                      # (sex, has_diabetes, has_dyslipidemia, ldl_reduction=0.0, ldl_latent=None) -> {"TC", "HDL", "TG", "LDL"}
    patient_lipid_panel,              # (patient, when=None) -> lipid_panel(...) from home medications and the LDL latent (health checkup)
    ldl_latent_at,                    # (patient, when) -> float | None (longitudinal untreated LDL latent, Issue #4550)
    baseline_creatinine,              # (patient) -> float | None — the home creatinine: the true creatinine of the chronic baseline state (Issue #4179)
    chronic_creatinine,               # (profile, conditions, sex, age) -> float — the same creatinine from a profile and a problem list; the CKD stage reserve solves for the reserve with it (Issue #5347)
    derive_vital_signs,               # (state, baseline: BaselineVitals, timestamp, *, age_months=None, pulmonary_inflammation=True, ventricular_rate=None) -> dict[str, float]
    derive_observed_vitals,           # (state, baseline: BaselineVitals, timestamp, rng, *, age_months=None, pulmonary_inflammation=True, ventricular_rate=None) -> dict[str, float]
    # Protocol-load YAML validation (called by the disease protocol)
    validate_initial_state_impact,    # (disease_id, initial_state_impact) -> None — fail-loud check of a disease's `initial_state_impact` state-variable keys
    validate_complications_state_impact,  # (disease_id, complications) -> None — same check for each `complications[].state_impact`
)
```

## Determinism

- No sub-seed offset in `ENRICHER_SEED_OFFSETS`. Physiology functions
  are pure with respect to the `rng` the caller passes in; the
  encounter simulators (`daily_loop.py`, `inpatient.py`,
  `outpatient.py`, `emergency.py`, `unknown_condition.py`,
  `vitals_pipeline.py`) and the `monitoring` enricher each derive
  per-encounter / per-order sub-RNGs before calling.
- **`PhysiologicalState` is mutated in place** by
  `apply_state_delta`, `apply_coupling_rules`, `apply_disease_onset`
  and `update` (the latter two also return the same instance) — it is
  NOT immutable. Determinism comes from the deterministic caller +
  deterministic `rng`, not from returning fresh instances.
- **Lactate follows the acute perfusion deficit (Issue #3962)**:
  `initialize_state` records the patient's chronic perfusion in
  `PhysiologicalState.perfusion_baseline`; `Lactate` is derived from the
  drop of `perfusion_status` below that baseline (as a fraction of it), so
  a stable chronic patient keeps the baseline lactate, it rises with an
  acute deficit, returns when the deficit resolves, and reaches
  `LACTATE_BASELINE_MMOL_L + LACTATE_PERFUSION_SCALE` at zero perfusion.
  A state built without `initialize_state` keeps the default baseline 1.0
  (the previous `1 - perfusion_status` derivation). A `perfusion_status`
  delta authored by a disease onset, course trajectory or complication is
  an acute deficit kept in `perfusion_acute_offset`: `apply_coupling_rules`
  adds it on top of the cardiac / volume perfusion instead of overwriting
  it, positive (recovery) deltas shrink it toward zero, and `update`
  shrinks it by the fraction the inflammation level falls, so the deficit
  resolves with the infection. `perfusion_relative_to_baseline` gives the
  perfusion as a drop below the chronic baseline; the daily loop's shock
  check (`critical_care.escalation.is_in_shock`) uses it.
- **Readers of `perfusion_status` (Issues #4539, #4540, #4541)**: every
  reader belongs to one class of the SPEC table "Readers of
  `perfusion_status`" (guard test
  `tests/unit/modules/physiology/test_perfusion_readers_4539.py`). Acute
  readers (AVPU, vitals round tier, discharge gates, the device `hypoxia`
  indication, HR / SBP / DBP, the ADL acuity) read
  `perfusion_acute_reading`: the perfusion plus the shortfall of the
  baseline below `perfusion_healthy_reference`, the chronic perfusion of a
  patient of the same age without chronic cardiac disease (from
  `PatientPhysiologicalProfile.cardiac_reserve_expected`). The lactic-acid
  term of the pH coupling reads `lactate_perfusion_deficit`, the deficit
  the lactate reads, and is a level: a floor on `ph_status` instead of a
  load added at every call (renal acid retention still accumulates).
- **Potassium shift axis (Issue #4783)**: `potassium_status` carries the
  acute potassium shift the renal and pH terms do not (insulin deficiency
  moves K out of the cells at the onset of diabetic ketoacidosis; insulin,
  volume expansion and acidosis correction take it back and below within
  48 h, a 1-2 mmol/L fall per the ADA/EASD 2024 consensus). The disease YAML
  authors the onset value and the trajectory; K adds
  `potassium_status * POTASSIUM_STATUS_SCALE`; 0 changes nothing.
- **Chronic baseline plus acute offset (Issue #4542)**: `initialize_state`
  records the chronic renal function in `PhysiologicalState.renal_baseline`;
  `renal_function` stays the value readers see and its distance from the
  baseline is the acute offset. `apply_state_delta` stops a recovery delta
  at the baseline (less the pre-renal loss the perfusion coupling restores
  itself) and applies a deterioration in full, so a recovered CKD patient
  ends at the home creatinine (`baseline_creatinine`), not below it.
  `anemia_level` and `sodium_status` follow the same rule (Issue #4543;
  `anemia_baseline`, `sodium_baseline`): the natural and the coupling anemia
  recovery stop at the chronic anemia of CKD, and a chronic hyponatremia is
  not corrected in the stay. `hepatic_function` (no measured crossing) and
  `cardiac_function` (held heart-failure stays at the Japanese discharge
  perfusion criterion; see the SPEC) keep no baseline yet. The
  axes are listed in `CHRONIC_BASELINE_AXES`; their readers and classes are
  in the SPEC table "Axes with a chronic baseline" (guard test
  `tests/unit/modules/physiology/test_chronic_baseline_readers_4542.py`).
- **Discharge state carried into later encounters (Issue #4544)**:
  `discharge_carry.py` records the acute offsets of these axes at a live
  discharge (`discharge_state`) and adds them, halved every
  `half_life_days` since the discharge and capped at the largest offset
  one stay added, to the chronic state every later encounter starts from
  (`carry_discharge_state`; `reference_data/discharge_carry.yaml`). It
  replaces the fixed readmission inflammation floor and renal ceiling.
- **Dehydration sodium is a level (Issue #4545)**: the coupling that
  concentrates sodium in dehydration (`volume_status` below
  `HYPERNATREMIA_THRESHOLD`) holds its shift in
  `PhysiologicalState.dehydration_sodium_shift` and follows the current
  deficit, like the pre-renal loss; it is no longer added again at every
  call, and it goes as the patient is rehydrated.
- `derive_lab_values` draws nothing; the lab noise on its values is
  drawn by the lab pipeline from the stay's RNG.

## Dependencies

- `clinosim.modules.physiology._coupling_coefficients` — every
  per-chronic-condition coupling coefficient
  (`CKD_RENAL_COUPLING`, `HF_CARDIAC_COUPLING`,
  `CIRRHOSIS_HEPATIC_COUPLING`, `IHD_CARDIAC_COUPLING`, …).
- `clinosim.modules.physiology._lab_derivation_thresholds` — every
  scalar constant that shapes `derive_lab_values` for the 44
  analytes (baselines and coupling scales).
- `clinosim.modules.physiology._state_coupling_thresholds` — the
  coupling-rule constants applied by `apply_coupling_rules`.
- `clinosim.modules.physiology._vital_signs_thresholds` — vital-sign
  baseline coupling + noise SD constants.
- `clinosim.modules.physiology.dehydration_thresholds` — the
  `volume_status` thresholds that gate dehydration-driven BUN /
  hypernatremia lifts (Issue #561 canonical anchor).
- `reference_data/chronic_glycemic_thresholds.yaml` (HbA1c / glucose /
  acid-base scalars) and `reference_data/state_variable_ranges.yaml`
  (per-state-variable min / max), each loaded once via `@cache`.
- `clinosim.modules.physiology.statin_response` — LDL reduction of the
  patient's statin (by intensity) and ezetimibe, from
  `reference_data/statin_ldl_response.yaml` (validated by
  `StatinLdlResponse`); uses `clinosim.codes.drugs` and
  `clinosim.determinism`.
- `clinosim.modules.observation.engine` — `medication_name`,
  `medications_in_effect` (medication flag detection),
  `medication_effect_share` (warfarin effect on the day: onset after a start, washout after a stop; Issues #4178, #4274);
  `clinosim.modules.observation.pediatric_ranges` — pediatric lab /
  vital scaling (lazy import).
- `clinosim.codes.drugs` (`is_same_drug`), `clinosim.codes.valuesets`
  (`concept_group`, `has_condition`).
- `clinosim.modules.longitudinal.engine` — `state_at` (lazy, inside
  `hba1c_latent_at`).
- `clinosim.types.clinical` — `PhysiologicalState`,
  `StateChangeDirective`.
- `clinosim.types.patient` — `PatientPhysiologicalProfile`,
  `ChronicCondition`, `BaselineVitals`.
- `numpy` — `np.random.Generator`, `math` for exponential /
  logarithmic couplings.
- `clinosim.modules.observation` — also `carry_vital_centile`, `pediatric_lab_center`, `pediatric_vital_max` (lazy, in-function import).
- `clinosim.modules.order.dose_text` — `parse_strength`, `StrengthVariant` (`statin_response.py`, the milligram strength of a statin dose, Issue #4507).

## Constants and configuration

- **Coupling coefficients** ([`_coupling_coefficients.py`](_coupling_coefficients.py),
  Issue #637): every chronic-condition → state axis multiplier
  used by `initialize_state`. Named per (condition, axis) with
  citation (e.g. `CKD_RENAL_COUPLING`, `HF_SEVERE_VOLUME_COUPLING`,
  `CIRRHOSIS_COAGULATION_COUPLING`, `AFIB_CARDIAC_COUPLING`, plus
  `*_SEVERE_THRESHOLD` splits that fire only when
  `severity_score` crosses the threshold).
- **Lab-derivation formulae** ([`_lab_derivation_thresholds.py`](_lab_derivation_thresholds.py),
  ~1200 LOC): baseline, coupling-scale and clamp constants for every analyte in `derive_lab_values`
  (albumin, ALT, AST, aPTT, BNP, BUN, creatinine, Hb, HbA1c, INR,
  K, lactate, LDL, Na, PT, PLT, WBC, …).
- **State-coupling rule constants** ([`_state_coupling_thresholds.py`](_state_coupling_thresholds.py))
  — the constants `apply_coupling_rules` consumes (e.g. state-to-state
  clamps and shifts that keep the 19-variable canonical state clinically
  coherent when one axis moves).
- **Vital-signs formulae** ([`_vital_signs_thresholds.py`](_vital_signs_thresholds.py))
  — coupling + noise constants for `derive_vital_signs` /
  `derive_observed_vitals` (HR, SBP, DBP, RR, SpO₂, temperature).
- **Symptom axes** (`sympathetic_activation`, `pain_level`,
  `oxygenation_impairment`, `consciousness_impairment`; Issue #2052):
  vital couplings and AVPU / pain-score scales in
  [`_vital_signs_thresholds.py`](_vital_signs_thresholds.py), the OA pain
  baseline in [`_coupling_coefficients.py`](_coupling_coefficients.py),
  blood-gas constants (`LAB_REFERENCE_SAO2_PCT`,
  `PCO2_HYPOXIC_HYPERVENTILATION_MMHG`) in
  [`_lab_derivation_thresholds.py`](_lab_derivation_thresholds.py). Daily
  recovery, chronic floor, discharge / oxygen / escalation rules are
  summarised in [`SPEC.md`](SPEC.md) under "Symptom axes".
- **Dehydration thresholds** ([`dehydration_thresholds.py`](dehydration_thresholds.py),
  Issue #561): the canonical `volume_status` cutoffs that gate
  dehydration → BUN / hypernatremia derivation across the module.
- **YAML data** ([`reference_data/`](reference_data/)):
  `chronic_glycemic_thresholds.yaml` (HbA1c / glucose / acid-base
  scalars) and `state_variable_ranges.yaml` (min / max range per
  delta-driven state variable; unlisted variables default to
  `(0.0, 1.0)`), and `statin_ldl_response.yaml` (LDL reduction per
  statin intensity plus the ezetimibe add-on, read by
  `statin_response.py`).
- Validators `validate_complications_state_impact` +
  `validate_initial_state_impact` (in `engine.py`, called from
  `disease/protocol.py` at protocol load) catch YAML entries that
  reference non-canonical state variables.

## Directory contents

```
clinosim/modules/physiology/
  __init__.py                        empty
  engine.py                          initialize_state / apply_* / derive_* / flag helpers
  _coupling_coefficients.py          per-chronic-condition coupling (Issue #637)
  _lab_derivation_thresholds.py      analyte-formula constants (Issue #637)
  _state_coupling_thresholds.py      apply_coupling_rules constants (Issue #637)
  _vital_signs_thresholds.py         derive_vital_signs constants (Issue #637)
  dehydration_thresholds.py          canonical volume_status cutoffs (Issue #561)
  statin_response.py                 statin / ezetimibe LDL reduction (Issues #2917, #2947)
  egfr.py                            estimated_gfr — eGFR from serum creatinine, age, sex (and height for children) by the country's equation (Issue #3019)
  ckd_anemia.py                      load_ckd_anemia_rules: the anemia lift of a CKD stage and the hemoglobin target of a person on maintenance dialysis (Issues #4670, #4674)
  chronic_bnp.py                     chronic_bnp_level: the stable BNP of a person with chronic heart failure, by NYHA class (Issue #5327)
  chemo_myelosuppression.py          marrow-suppression factors of a chemotherapy cycle day from a per-course patient sensitivity (Issue #4687)
  neutrophil_count.py                neutrophil_fraction: the neutrophil share of the white-cell count, for the absolute neutrophil count (Issue #4688)
  reference_data/
    chronic_glycemic_thresholds.yaml HbA1c / glucose / acid-base scalars
    state_variable_ranges.yaml       per-state-variable min / max ranges
    statin_ldl_response.yaml         LDL reduction by statin intensity + add-on (StatinLdlResponse)
    ckd_anemia.yaml                  anemia lift by CKD stage and by maintenance dialysis (ckd_anemia.py)
    chronic_heart_failure_bnp.yaml   stable BNP by NYHA class (chronic_bnp.py)
    chemo_myelosuppression.yaml      depth of marrow suppression by cycle day and the distribution of patient sensitivity (chemo_myelosuppression.py)
    neutrophil_fraction.yaml         baseline neutrophil share of the white-cell count and its rise with inflammation (neutrophil_count.py)
  SPEC.md                            what the engine does: state variables, couplings, derivations, reader tables
```

The module has **no `enricher.py` and no `audit.py`** — physiology
is called directly by every encounter simulator and no
`ModuleAuditSpec` is registered.

## Enricher wiring

Not applicable — this module is invoked directly by every encounter
simulator, not through `register_builtin_enrichers`. It has no seed
offset in `ENRICHER_SEED_OFFSETS`.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Inpatient encounter | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | Calls `initialize_state`, `apply_disease_onset`, `apply_state_delta` at admission. |
| Emergency + outpatient | [`clinosim/simulator/{emergency,outpatient,unknown_condition}.py`](../../simulator/) | `initialize_state`, flag helpers, `derive_lab_values` (+ `hba1c_latent_at`); ED / outpatient also `derive_observed_vitals` and `apply_disease_onset`. |
| Daily loop | [`clinosim/simulator/daily_loop.py`](../../simulator/daily_loop.py) | Advances state per admission day via `update` (which runs `apply_coupling_rules`) + `apply_state_delta`; derives daily labs with the flag helpers + `derive_lab_values` from the state at the draw time, and vital signs from the state at each reading's time (`state_during_stay`, `lab_state_lag`; Issue #4546). |
| Vitals pipeline | [`clinosim/simulator/vitals_pipeline.py`](../../simulator/vitals_pipeline.py) | Emits vitals via `derive_observed_vitals`; reads the pain constant from `_vital_signs_thresholds.py` (the AVPU constants are read by `observation/avpu.py`). |
| Medication pipeline | [`clinosim/simulator/medication_pipeline.py`](../../simulator/medication_pipeline.py) | `baseline_creatinine`: the usual creatinine of the renal holds and renal doses of the home medications at admission. No drug decision reads `renal_function` or `renal_reserve` (Issue #4548). |
| Monitoring enricher | [`clinosim/modules/monitoring/enricher.py`](../monitoring/enricher.py) | Flag helpers + `derive_lab_values` for chronic-med monitoring labs. |
| Health checkup | [`clinosim/modules/health_checkup/engine.py`](../health_checkup/engine.py) | `hba1c_latent_at`, `hba1c_from_glycemic_control`, `HBA1C_NONDM_BASE`; `patient_lipid_panel` for the checkup LDL. |
| HAI lab lift | [`clinosim/modules/hai/lab_lift.py`](../hai/lab_lift.py) | Re-uses the `WBC_*` constants from `_lab_derivation_thresholds.py`. |
| Clinical course | [`clinosim/modules/clinical_course/engine.py`](../clinical_course/engine.py) | `canonical_state_vars`. |
| Renal dose at placement | [`clinosim/simulator/{daily_loop,unknown_condition}.py`](../../simulator/) | `baseline_creatinine`, the home creatinine an antibiotic's renal dose is decided on when no creatinine of the stay has been resulted by its first dose (Issue #4179). |
| Discharge rx | [`clinosim/simulator/discharge_rx.py`](../../simulator/discharge_rx.py) | None for the renal holds: they read the discharge creatinine through the `renal` module (Issue #4548). |
| Disease protocol integration | [`clinosim/modules/disease/protocol.py`](../disease/protocol.py) | Calls the `_validate_*_state_impact` validators at load. |
| Renal drug holds | [`clinosim/modules/renal/renal_antibiotic_dose.py`](../renal/renal_antibiotic_dose.py) | `egfr.estimated_gfr`: the eGFR of a creatinine for a drug label stated in eGFR (`estimated_gfr_of_creatinine`, Issue #4548). |
| Restart of a drug held for acute kidney injury | [`clinosim/simulator/helpers.py`](../../simulator/helpers.py) | `baseline_creatinine`, the baseline a home medication held at discharge for acute kidney injury restarts against at a visit (`_note_baseline_creatinine`, Issue #4433). |

## Testing

```bash
pytest tests/unit -k "physiology or i10_stage_physiology" -q
```

Individual files:

- [`tests/unit/modules/physiology/test_physiology.py`](../../../tests/unit/modules/physiology/test_physiology.py)
  — state initialisation + derivation invariants.
- [`tests/unit/modules/patient/test_i10_stage_physiology.py`](../../../tests/unit/modules/patient/test_i10_stage_physiology.py)
  — I10 (hypertension) stage → physiology coupling regression.

Coverage gap: the 44 analyte derivations in `derive_lab_values` are
covered end-to-end via integration tests rather than per-analyte
unit tests today. When adding a new analyte, extend
`test_physiology.py` with a focused check that the analyte's
baseline / coupling / clamp constants fire the expected direction
(a lift-firing-proof analogue of the audit-module pattern).

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
