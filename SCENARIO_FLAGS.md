# Scenario & Medication Flags

clinosim's `physiology.derive_lab_values()` accepts boolean flags that
lift specific lab values at derive time. This document is the single
source of truth for **all current flags**, the **helper architecture**
that wires them, and the **5-step process** for adding new ones.

## What are these?

Disease YAMLs declare **scenario flags** (`causes_X`); patient context
provides **medication flags** (`on_X`). All flags follow the BNP-pattern
surgical principle (AD-57): **no `PhysiologicalState` mutation,
formula-only override**. This keeps state immutable and prevents the
master-RNG-cascade defect documented in spec
`docs/history/specs-archive/2026-06-22-aki-dka-surgical-calibration-design.md`.

## All current flags

| Flag | Type | Set in | Read in | Effect on lab values |
|---|---|---|---|---|
| `myocardial_injury` (alias: `causes_myocardial_injury` on disease YAML) | scenario | `acute_mi.yaml` | `physiology.engine.derive_lab_values` | Troponin_I → ACS-grade (~10-100 ng/mL); CK_MB also elevates |
| `causes_vte` | scenario | `pulmonary_embolism.yaml`, `deep_vein_thrombosis.yaml`, `cerebral_infarction.yaml` (embolic) | `derive_lab_values` | D_dimer → VTE-positive (clamp 0.15-20 μg/mL FEU; PE/DVT/CI admit p50 ≥ 4) |
| `on_warfarin` | medication | `PatientProfile.current_medications` (chronic AF/post-VTE) **OR** in-hospital warfarin order from the day after its order day, while its effect share is above 0 (`observation.engine.medication_effect_share`, Issue #4274) | `derive_lab_values` | PT_INR → therapeutic 2.5 + half-gain comorbidity perturbation, scaled by `warfarin_effect` from the off-warfarin value (linear rise over the 4-day onset after a start, linear fall over the 5-day washout after a stop; Issues #4178, #4274); PT also (PT = 12 × PT_INR) |
| `warfarin_effect` | medication (float, 0.0-1.0) | `medication_flags_from_context`: `observation.engine.medication_effect_share("warfarin", ...)`, the share of warfarin's effect on the day (rising over the onset after a start, 1.0 at steady state, falling over the washout after a stop, 0.0 off warfarin; Issues #4178, #4274) | `derive_lab_values` (`_add_pt_inr`) | Scales the `on_warfarin` PT_INR rise (see that row) |
| `ldl_reduction` | medication (float, 0.0-1.0) | `medication_flags_from_context`: the fraction of the untreated LDL the patient's statin removes at its intensity plus the further fraction an active ezetimibe removes (`statin_response.ldl_reduction`; 0.0 without either; Issues #2917, #2947) | `derive_lab_values` (`lipid_panel`) | LDL lowered by that fraction, total cholesterol by the same amount |
| `marrow_suppression` | call-site input (a `MarrowSuppression` or `None`; not a helper flag, see "Call-site inputs" below) | `simulator/outpatient.py::_visit_true_labs`, from `simulator/outpatient_oncology.py::visit_marrow_suppression` for an outpatient chemotherapy cycle visit (Issue #4687) | `derive_lab_values` (`_add_differential_counts`) | Neutrophils, the other white cells and platelets lowered by the cycle day's effect on the blood count |
| `hai_inflammation_lift` | post-encounter (NOT a daily-loop flag) | `extensions["hai"]` populated by `hai` POST_ENCOUNTER enricher (Phase 3a) — CDC severity proxy from `modules/hai/reference_data/hai_lab_lift.yaml` (currently clabsi/vap 0.40, cauti 0.20) × ramp factor (`min(1.0, days_since_onset / ramp_peak_days)`, `ramp_peak_days` = 1 in the same yaml) | `derive_lab_values` (kwarg) | `effective_infl = min(1.0, infl + lift)` routed only into CRP + WBC formulas. **Phase 3a NEVER calls `derive_lab_values` with this kwarg via the daily-loop merge**; instead `modules/hai/lab_lift.apply_hai_lab_lift` runs after the daily loop and applies a closed-form forward delta directly to existing obs.value (preserving noise + circadian). The kwarg exists so `_hai_lift_delta` can mirror the formula exactly. |

## Helper architecture

Two sibling helpers in `clinosim/modules/physiology/engine.py`:

```python
def scenario_flags_from_protocol(protocol) -> dict[str, bool]:
    """Read all scenario flags from a disease YAML protocol.

    Currently returns {"myocardial_injury": bool, "causes_vte": bool}.
    Extend the dict for future scenario flags."""
    ...

def medication_flags_from_context(patient, medication_orders=None,
                                  admission_date=None, current_day=None) -> dict[str, bool | float]:
    """Read all medication flags from patient + encounter context.

    Currently returns {"on_warfarin": bool, "warfarin_effect": float,
    "ldl_reduction": float}.
    DOAC (apixaban/rivaroxaban/edoxaban/dabigatran) intentionally NOT
    detected — INR is not clinically monitored for DOAC; modeling DOAC
    INR lift would be clinically misleading.
    Extend the dict for future medication couplings."""
    ...
```

The earlier `hai_flags_from_record` helper was removed in the post-PR-90 xhigh review pass (commit `4dd36a55`): it was dead code (no production callers, only its own unit test) and the duplicated event-walk logic + module-boundary violation it carried were never going to pay off. The forward-delta path (below) is the canonical Phase 3a integration point.

**Call sites merge dicts** (Phase 2b 4-site pattern, unchanged by Phase 3a):

```python
flags = {
    **scenario_flags_from_protocol(protocol),
    **medication_flags_from_context(patient, all_med_orders, admission_date, day),
}
# modules/observation/true_labs.py::patient_true_labs → derive_lab_values(state, ..., **flags)
true_labs = patient_true_labs(state, patient, at, flags)
```

`patient_true_labs` also supplies the inputs that are not flags: `hba1c_latent` and `ldl_latent` (the patient's latent values at the sampling time, `hba1c_latent_at` / `ldl_latent_at` of `physiology.engine`) and, when the caller has it, `sao2_pct`. A call site does not pass them.

**Phase 3a forward-delta path** (separate from the call-site merge):

```python
# In simulator/inpatient.py after the daily loop:
record = CIFPatientRecord(...)
run_stage(POST_ENCOUNTER, EnricherContext(config, master_seed, records=[record]))
apply_hai_lab_lift(record=record, encounter=encounter,
                   state_history=state_history, admission_time=admission_time,
                   country=config.country)
```

`apply_hai_lab_lift` internally calls the closed-form `_hai_lift_delta` (NOT `derive_lab_values`) so the 30+ analyte pipeline isn't re-run for every (HAI event × obs) pair. Phase 3b/c should reuse the same forward-delta pattern — antibiotic_flags_from_record etc. should be built only if the Phase 3b coupling genuinely needs daily-loop visibility, not preemptively.

**5 lab call sites** (all using this pattern; the original Phase 2b set was 4, the monitoring enricher was added later). Each passes its merged `flags` to `modules/observation/true_labs.py::patient_true_labs`, the single `derive_lab_values` call (Issue #2521):

| Site | File | Purpose | medication context |
|---|---|---|---|
| Daily inpatient lab loop | `simulator/daily_loop.py::_run_daily_loop` (plus a second call for the 1-day-lagged CRP state) | daily inpatient labs | full (orders + day) |
| unknown-condition site | `simulator/unknown_condition.py` | unknown-condition encounter labs | chronic-only (`scenario_flags_from_protocol(None)`) |
| ED visit | `simulator/emergency.py` | ED visit labs | chronic-only |
| Outpatient followup | `simulator/outpatient.py` | chronic-disease followup labs | chronic-only (`scenario_flags_from_protocol(None)`) |
| Medication monitoring | `modules/monitoring/enricher.py` | chronic-med → monitoring labs (POST_RECORDS 65) | chronic-only (`scenario_flags_from_protocol(None)`) |

## Adding a new flag (5-step)

1. **Identify type**:
   - Disease-driven (e.g. `causes_dehydration`) → **scenario flag** → extend `scenario_flags_from_protocol`
   - Medication-driven (e.g. `on_steroid`) → **medication flag** → extend `medication_flags_from_context`
2. **Set the flag at its source**:
   - Scenario: add `causes_X: true` to relevant disease YAMLs
   - Medication: add detection rule to the helper (string match on `current_medications` and/or `medication_orders`)
3. **Extend the helper's return dict** to include the new key
4. **Add `<flag_name>: bool = False` kwarg** to `derive_lab_values`
5. **Implement formula change** in `derive_lab_values` (BNP-pattern surgical: no state mutation, formula-only)

**NEVER** add `flag=value` directly at a call site — J5 prevention (see
[AGENTS.md](AGENTS.md) "Module independence and extension points (AD-55 / AD-56 / AD-58)"). The helper is the
single edit point so adding a new flag automatically reaches all 5 sites
through the `**flags` splat.

**Call-site inputs.** The rule above is about flags that more than one call site needs: they come from the helpers so that every site gets the same value. A value that belongs to one kind of visit and is computed by one producer for one call site is a call-site input instead, not a flag. It is added to the flags dict at that site, after the two helpers, and it has a row in the table above naming its producer and its site. `marrow_suppression` (Issue #4687) is the one such input: `simulator/outpatient.py::_visit_true_labs` adds the chemotherapy effect of an outpatient cycle visit, computed by `simulator/outpatient_oncology.py::visit_marrow_suppression` from the visit spec; the other four sites have no chemotherapy cycle and pass none. A value that a second call site would need is a flag and goes through a helper.

## DOAC exclusion (Phase 2b clinical decision)

For PT_INR, DOAC drugs (apixaban / rivaroxaban / edoxaban / dabigatran)
are intentionally **NOT detected** by `medication_flags_from_context`.
Clinical practice does not monitor INR for DOAC; modeling DOAC INR lift
would be clinically misleading and contradict the project's "the true
goal is FHIR/JP Core compliance + clinical coherence" principle. See
PR #82 (Phase 2b) for the full rationale.

## Related

- [docs/architecture/architecture-notes.md](docs/architecture/architecture-notes.md) (the ADR index) AD-57 (BNP-pattern surgical) / AD-59 (per-order sub-rng; superseded by AD-74) / AD-56 (enricher registry)
- [AGENTS.md](AGENTS.md) "Module independence and extension points (AD-55 / AD-56 / AD-58)"
- [docs/CONTRIBUTING-modules.md](docs/CONTRIBUTING-modules.md) "PR verification guide" + "Sub-seed derivation rules"
- [clinosim/modules/physiology/README.md](clinosim/modules/physiology/README.md) — helper API reference
- spec / plan: `docs/history/specs-archive/2026-06-24-phase2a-vte-d-dimer-design.md` (causes_vte) + `docs/history/specs-archive/2026-06-24-phase2b-on-anticoagulation-design.md` (on_warfarin)
