# Narrative, simulator and population layout

Three large modules are split into focused files: the template narrative generator, the simulator engine and the population engine. Each keeps a thin facade file (`template_generator.py`, `engine.py`) that the rest of the code imports from. This page is the map a contributor needs to find where a specific behavior lives.

Sibling Japanese doc: [`post-c-refactor-split.ja.md`](post-c-refactor-split.ja.md).

## 1. Layout at a glance

| Area | Facade | Where the code lives |
|---|---|---|
| Template narrative | `clinosim/modules/document/narrative/template_generator.py` | one function per section in `renderers/section_builders/` (section 2) |
| Simulator | `clinosim/simulator/engine.py` | `_setup.py`, `_dispatch.py` and `phases/` (section 3) |
| Population | `clinosim/modules/population/engine.py` | `_chronic.py`, `_demographics.py`, `person_identity.py`, `_pregnancy.py`, `_chemo.py` (section 4) |

## 2. Narrative template generator (12 section builders + 4 shared helpers)

**Facade**: `clinosim/modules/document/narrative/template_generator.py`. The section builders register themselves in a section registry (see *Pattern* below). The facade keeps thin `_`-prefixed delegator methods for several shared helpers (`TemplateNarrativeGenerator()._compose_<name>()`, `_resolve_*`, `_ed_*`).

### Section builders — `renderers/section_builders/`

Twelve files; each defines free functions `(generator, ctx) -> (text, facts)`
registered with the `@section("<name>")` decorator from
`section_builders/_registry.py`.

| File | Covers |
|---|---|
| `assessment_and_plan.py` | A&P sections across doc types |
| `care_plans.py` | ACP + NCP + RP (31 methods) |
| `chief_complaint.py` | CC resolver + emit |
| `discharge_summary.py` | DS section cluster |
| `ed_note.py` | ED note section cluster |
| `hpi.py` | HPI composition + `_build_hpi_core` |
| `jp_clins.py` | JP-CLINS 3 Composition profiles |
| `mortality.py` | DC + DDS mortality narrative |
| `nursing.py` | Nursing shift / assessment / discharge |
| `op_pn_notes.py` | Operative + Procedure note cluster (17 methods) |
| `outpatient_soap.py` | Outpatient SOAP (4 builders + 10 composers; biggest file at 1116 LOC) |
| `patient_history.py` | PMH / medications / allergies / FH / SH |

### Shared helpers — `renderers/`

Four shared modules that back the section builders.
Their module-level functions use public names (no leading `_`);
`template_generator.py` keeps `_`-prefixed delegator methods for most of
them.

| File | Content |
|---|---|
| `_resolvers.py` | `resolve_physical_exam`, `resolve_daily_trajectory`, `resolve_daily_trajectory_with_source`, `generic_trajectory`, `resolve_discharge_instructions` |
| `_composers.py` | `compose_progress_subjective_from_state`, `compose_progress_assessment_from_state`, `compose_progress_plan_from_state`, `select_stable_progress_phrase`, `compose_today_vitals_line`, `compose_pe_vitals_line`, `apply_cc_pe_consistency`, `compose_vital_signs_line` |
| `_ed_helpers.py` | `get_ed_note_template`, `ed_disposition_reason`, `ed_triage_level` |
| `_shared_helpers.py` | `pydantic_day_findings_to_dict`, `format_physical_exam`, `primary_surgical_procedure`, `resolve_procedure_display` |

Renderers that are not sections also live under `renderers/`: `ed_triage_note.py`, `nursing_shift_note.py`,
`progress_note.py`, `composition_sections.py`.

### Pattern

```python
# renderers/section_builders/hpi.py
from clinosim.modules.document.narrative.renderers.section_builders._registry import section


@section("hpi")
def build_hpi(generator, ctx):
    ...
    return text, facts
```

`renderers/composition_sections.py` looks each section name of the
document spec up in the registry (`document_section_builders()` first, for
a builder registered with `@section(name, document_type=...)`, then
`section_builders()`) and calls the builder with the generator and context.
An unregistered section gets the generic fallback phrase. Adding a section
is one decorated function; nothing is added to `template_generator.py`.

Direct free-function imports also work:

```python
from clinosim.modules.document.narrative.renderers.section_builders.hpi import (
    build_hpi,
)
```

**When fixing a narrative bug**: find the `@section("<name>")` function for the section in `renderers/section_builders/<file>.py` — that is the real body.

## 3. Simulator engine (setup + dispatch + phases)

**Facade**: `clinosim/simulator/engine.py`. `run_beta` and `run_forced` are the top-level entries.

### Extracted modules

| File | Content |
|---|---|
| `clinosim/simulator/_setup.py` | 11 symbols — `_load_health_screening_visit_reason`, `_HEALTH_SCREENING_VISIT_REASON`, `_HEALTH_SCREENING_VISIT_REASON_FALLBACK`, `_pediatric_visit_reason`, `_parse_time_range_bound`, `_TimeRangeBounds`, `_activate_cached_person`, `_derive_time_range_bounds`, `_load_hospital_ops`, `_resolve_pop_size`, `_load_prev_admission_cache` |
| `clinosim/simulator/_dispatch.py` | Hospital-event dispatcher + overlap handling — `_find_active_inpatient_record`, `_find_overlapping_inpatient_record`, `_verify_no_actual_overlap`, `_handle_overlap_via_merge`, `_merge_disease_into_active_encounter`, `_replay_cached_admission_queue`, `_DispatchState`, `_dispatch_hospital_events` |
| `clinosim/simulator/phases/_healthcare_calendar.py` | `calendar_events_for_year`, `newborn_calendar_events`, `dispatch_calendar_event` |
| `clinosim/simulator/phases/_post_discharge.py` | `schedule_post_discharge`, `dispatch_post_discharge` |
| `clinosim/simulator/phases/_readmission.py` | `schedule_readmission`, `dispatch_readmission` |
| `clinosim/simulator/phases/_ed_slot.py` | `EDSlotSampler`, `dispatch_ed_slot` |
| `clinosim/simulator/phases/_forward_loop.py` | `ForwardContext`, `EventQueue`, `run_forward_loop` |
| `clinosim/simulator/phases/_preoperative.py` | `preoperative_visit_day`, `booked_visit_day`, `hold_preoperative_visit`, `resulted_before_admission` |
| `clinosim/simulator/phases/_wound_followup.py` | `WoundFollowup`, `schedule_wound_followup`, `dispatch_wound_followup` |

The phases do not run after the main loop. Each one
exposes a *schedule* step and a *dispatch* step, and `run_forward_loop`
advances all of them month by month through one date-ordered event queue
(year boundary → monthly life events → ED slots → dispatch). A delivery
therefore registers a newborn before that newborn's own calendar and life
events are generated, and a death recorded in any phase gates every later
event of that person.

## 4. Population engine (5 clusters)

**Facade**: `clinosim/modules/population/engine.py`.

### Extracted modules

| File | Content |
|---|---|
| `clinosim/modules/population/_chronic.py` | `ChronicConditionSpec`, `_bmi_category_probabilities`, `_smoking_status_probabilities`, `_expected_lifestyle_multiplier`, `_expected_comorbidity_multiplier`, `_target_prev_at_age_legacy`, `_parse_chronic_prevalence` |
| `clinosim/modules/population/_demographics.py` | `_load_demographics`, `_parse_age_distribution`, `_disease_monthly_rate_from_locale`, `_sample_age_band`, `_sex_ratio_male_probability`, `_care_seeking_threshold_mean`, `_derive_race`, `_derive_ethnicity`, `_derive_rh_factor`, `_sample_blood_type` |
| `clinosim/modules/population/person_identity.py` | `load_name_data`, `_sample_surname`, `sample_given_name`, `_sample_occupation`, `_generate_household_address`, `generate_phone` |
| `clinosim/modules/population/_pregnancy.py` | `_PREGNANCY_ELIGIBLE_MIN_AGE`, `_PREGNANCY_ELIGIBLE_MAX_AGE`, `_PERINATAL_STAGE_COUNTERS`, `_annual_conception_rate`, `_perinatal_stage_incr`, `_pregnancy_lifecycle_events` |
| `clinosim/modules/population/_chemo.py` | `sample_active_chemo_regimen` (public helper), `_chemo_cycle_events` |

### Lazy local imports

`_chemo.py` and `_pregnancy.py` import `clinosim.locale.loader`, `clinosim.seeding` and `clinosim.simulator.perinatal` locally, inside the functions. This keeps `python -c "import clinosim.modules.population"` cheap and avoids an import cycle through the facade.

## 5. Re-export pattern

A facade re-exports the symbols of its extracted modules in one shape:

```python
# engine.py (facade)
from clinosim.modules.population._chemo import (
    sample_active_chemo_regimen as sample_active_chemo_regimen,
    _chemo_cycle_events as _chemo_cycle_events,
)
```

The `as <name>` form is **required** — `ruff --select F401` would
otherwise flag these as unused imports. The `as` export makes the
re-export visible to type-checkers and keeps the F401 gate clean.

External callers:

```python
# Works (import through the facade)
from clinosim.modules.population.engine import sample_active_chemo_regimen

# Also works (direct import of the authoritative source)
from clinosim.modules.population._chemo import sample_active_chemo_regimen
```

## 6. Where to look next

- [`module-architecture.md`](module-architecture.md) — top-level package tree.
- Each extracted module's own file-level docstring — carries its invariants (for example cross-year state) and other per-cluster design notes.
