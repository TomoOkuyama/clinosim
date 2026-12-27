"""Simulator engine — run_beta, run_forced, run_alpha entry points."""

from __future__ import annotations

import calendar
import dataclasses
from collections.abc import Callable, Collection
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from clinosim import __version__ as _clinosim_version
from clinosim import determinism, fired_counters
from clinosim import log as sim_log
from clinosim.countries import country_slot, lang_for
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_demographics
from clinosim.modules.clinical_course.complications import build_complication
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.healthcare_system.loader import load_healthcare_config
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.population.engine import (
    LifeEvent,
    PersonRecord,
    generate_population,
)
from clinosim.modules.population.vital_status import death_counts_by_place, sync_profile_death_dates
from clinosim.modules.staff.engine import generate_roster
from clinosim.seeding import PHASE_ROSTER, derive_phase_rng
from clinosim.simulator._dispatch import (
    _dispatch_hospital_events as _dispatch_hospital_events,
)
from clinosim.simulator._dispatch import (
    _DispatchState as _DispatchState,
)
from clinosim.simulator._dispatch import (
    _find_active_inpatient_record as _find_active_inpatient_record,
)
from clinosim.simulator._dispatch import (
    _find_overlapping_inpatient_record as _find_overlapping_inpatient_record,
)
from clinosim.simulator._dispatch import (
    _handle_overlap_via_merge as _handle_overlap_via_merge,
)
from clinosim.simulator._dispatch import (
    _merge_disease_into_active_encounter as _merge_disease_into_active_encounter,
)
from clinosim.simulator._dispatch import (
    _replay_cached_admission_queue as _replay_cached_admission_queue,
)
from clinosim.simulator._dispatch import (
    _verify_no_actual_overlap as _verify_no_actual_overlap,
)
from clinosim.simulator._forced_scenario_thresholds import (
    FORCED_SCENARIO_AGE_MAX_EXCLUSIVE,
    FORCED_SCENARIO_AGE_MIN,
    FORCED_SCENARIO_DEFAULT_AGE,
    FORCED_SCENARIO_DEFAULT_SEVERITY,
    FORCED_SCENARIO_DEFAULT_SEX,
    FORCED_SCENARIO_EVENT_DATE,
    FORCED_SCENARIO_REFERENCE_YEAR,
    FORCED_SCENARIO_SEVERITY_FRACTION_FALLBACK,
    FORCED_SCENARIO_SEVERITY_FRACTIONS,
)
from clinosim.simulator._setup import (
    _HEALTH_SCREENING_VISIT_REASON as _HEALTH_SCREENING_VISIT_REASON,
)
from clinosim.simulator._setup import (
    _HEALTH_SCREENING_VISIT_REASON_FALLBACK as _HEALTH_SCREENING_VISIT_REASON_FALLBACK,
)
from clinosim.simulator._setup import (
    _activate_cached_person as _activate_cached_person,
)
from clinosim.simulator._setup import (
    _derive_time_range_bounds as _derive_time_range_bounds,
)
from clinosim.simulator._setup import (
    _load_hospital_ops as _load_hospital_ops,
)
from clinosim.simulator._setup import (
    _load_prev_admission_cache as _load_prev_admission_cache,
)
from clinosim.simulator._setup import (
    _parse_time_range_bound as _parse_time_range_bound,
)
from clinosim.simulator._setup import (
    _pediatric_visit_reason as _pediatric_visit_reason,
)
from clinosim.simulator._setup import (
    _resolve_pop_size as _resolve_pop_size,
)
from clinosim.simulator._setup import (
    _TimeRangeBounds as _TimeRangeBounds,
)
from clinosim.simulator.antithrombotic_plan import without_home_anticoagulants
from clinosim.simulator.chronic_reconcile import reconcile_chronic_onsets
from clinosim.simulator.encounter_setup import snapshot_end_of_day
from clinosim.simulator.enrichers import (
    POST_POPULATION,
    POST_RECORDS,
    register_builtin_enrichers,
    run_stage,
)
from clinosim.simulator.forced_complications import forced_complication_protocol
from clinosim.simulator.helpers import load_all_disease_protocols
from clinosim.simulator.inpatient import _simulate_patient
from clinosim.simulator.phases._forward_loop import ForwardContext, run_forward_loop
from clinosim.simulator.record_collect import collect_record
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.config import ForcedScenario, SimulatorConfig
from clinosim.types.enricher import EnricherContext
from clinosim.types.output import CIFDataset, CIFMetadata, CIFPatientRecord, distinct_patient_count
from clinosim.types.patient import PatientProfile
from clinosim.types.staff import StaffRoster

# F1: `generate_healthcare_calendar` emits several distinct
# screening kinds under the same `event_type == "health_screening"` (see the
# ev_key comment in the P4 calendar loop below). Each needs its own visit
# reason text so two screenings landing on the same calendar date don't
# collapse into indistinguishable encounters.
# Visit-reason display per screening sub-kind — authoritative yaml at
# `clinosim/locale/shared/health_screening_visit_reason.yaml`
# (hardcoded-review Phase A7). Loader-backed module-level aliases so
# every call site and the pin test (tests/unit/simulator/
# test_chief_complaint_localization.py) stays unchanged.
# ============================================================
# Main entry point
# ============================================================


@dataclasses.dataclass
class ForwardResult:
    """What the forward loop leaves behind for :func:`finish_run`."""

    config: SimulatorConfig
    ctx: ForwardContext
    window: tuple[date, date]
    # None when the run names no snapshot date: it has no end-date view, so no death is hidden.
    vital_as_of: date | None
    hospital_scale: str
    hospital_ops: dict[str, Any]
    roster: StaffRoster
    # Of a restored run only: the names of the shared objects and the digest of the directory it was loaded from,
    # which a save of the changed units needs (``state/store.py``), and the patients the resumed loop touched.
    state_names: dict[tuple, Any] = dataclasses.field(default_factory=dict)
    state_source: str | None = None
    touched: set[str] | None = None
    units: Any = None  # ``state.store.StateUnits``: the units of the patients, read on demand


@dataclasses.dataclass
class _ConfigSetup:
    """The objects a run derives from its configuration alone (no random draw from the master stream)."""

    healthcare: Any
    protocols: dict[str, Any]
    demo: dict[str, Any]
    hospital_ops: dict[str, Any]
    hospital_scale: str
    inpatient_departments: Any
    roster: StaffRoster
    pop_size: int
    beds: int
    bounds: _TimeRangeBounds
    window: tuple[date, date]
    stop_day: date
    # None when the run names no snapshot date: it has no end-date view, so no death is hidden.
    vital_as_of: date | None


def _setup_from_config(config: SimulatorConfig, hospital_config_path: str | None) -> _ConfigSetup:
    """Build everything that follows from ``config`` and the hospital configuration file.

    Used by :func:`simulate_forward` and by the restore of a saved state, so both start from the same objects. The
    roster comes from its own phase stream, so building it consumes nothing from the run's master stream.
    """
    healthcare = load_healthcare_config(config.country)
    protocols = load_all_disease_protocols()
    demo = load_demographics(config.country)
    hospital_ops = _load_hospital_ops(hospital_config_path)

    # Staff roster scaled to hospital config (ward-aware, dept-aware).
    # The roster is generated from its own stream (a phase RNG keyed "roster").
    roster_rng = derive_phase_rng(config.random_seed, PHASE_ROSTER, "roster")
    # Issue #2128: the hospital config names its own scale.
    hospital_scale = str(hospital_ops.get("hospital_scale") or config.hospital_scale)
    from clinosim.simulator.hospital_ops import inpatient_departments

    departments = inpatient_departments(hospital_ops)
    roster = generate_roster(hospital_scale, config.country, roster_rng, hospital_config=hospital_ops)
    pop_size = _resolve_pop_size(hospital_ops, config)
    beds = hospital_ops.get("resource_capacity", {}).get("inpatient_beds", 50)

    # Resolve month-loop bounds + snapshot cap.
    # See _derive_time_range_bounds / _TimeRangeBounds for the F1 raw-vs-
    # capped end rationale and the Issue #1039 start_dt_lb filter.
    bounds = _derive_time_range_bounds(config)
    # Simulation window as dates (Issue #2167: the annual mortality draw
    # covers only the part of each year inside it). A month-precision end
    # bound ("YYYY-MM") covers the whole month.
    raw_end = _parse_time_range_bound(config.time_range[1]).date()
    if len(str(config.time_range[1])) == 7:
        raw_end = date(raw_end.year, raw_end.month, calendar.monthrange(raw_end.year, raw_end.month)[1])
    stop_day = bounds.snapshot_dt.date() if bounds.snapshot_dt else raw_end
    return _ConfigSetup(
        healthcare=healthcare,
        protocols=protocols,
        demo=demo,
        hospital_ops=hospital_ops,
        hospital_scale=hospital_scale,
        inpatient_departments=departments,
        roster=roster,
        pop_size=pop_size,
        beds=beds,
        bounds=bounds,
        window=(bounds.start_dt_lb.date(), raw_end),
        stop_day=stop_day,
        vital_as_of=stop_day if bounds.snapshot_dt else None,
    )


def run_beta(
    config: SimulatorConfig | None = None,
    hospital_config_path: str | None = None,
    cache_dir: Path | str | None = None,
    *,
    on_forward_done: Callable[[ForwardResult], None] | None = None,
) -> CIFDataset:
    """Run population-driven simulation (forward loop, then the finishing steps).

    See :func:`simulate_forward` for the arguments. ``on_forward_done`` is called with the forward result after the
    forward loop and before the finishing steps, so it sees the state the loop left at the end date (the finishing
    steps rewrite the records in place).
    """
    forward = simulate_forward(config, hospital_config_path, cache_dir)
    if on_forward_done is not None:
        on_forward_done(forward)
    return finish_run(forward)


def _months_between(first: tuple[int, int], last: tuple[int, int]) -> list[tuple[int, int]]:
    """The (year, month) pairs from ``first`` through ``last``, both included."""
    months: list[tuple[int, int]] = []
    year, month = first
    while (year, month) <= last:
        months.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def resume_forward(forward: ForwardResult, resume_from: date) -> None:
    """Continue a restored run's forward loop from ``resume_from`` through the configuration's end.

    The restore has set the perinatal tracker, so it is not reset here; the fired counters start afresh as in
    :func:`simulate_forward`.
    """
    # A fresh process has not registered them (the first run did that in its own process); without them the loop
    # and the finishing steps run no device, nursing, immunization or family-history enricher.
    register_builtin_enrichers()
    fired_counters.reset()
    bounds = _derive_time_range_bounds(forward.config)
    months = _months_between((resume_from.year, resume_from.month), (bounds.end_y, bounds.end_m))
    sim_log.info("engine", "forward_loop_resume", months=len(months), resume_from=resume_from.isoformat())
    run_forward_loop(forward.ctx, months, resume_from=resume_from)
    print(
        f"  Forward loop done: {len(forward.ctx.patient_records)} records, "
        f"{forward.ctx.n_hospital_events} hospital events "
        f"(peak concurrent: {forward.ctx.dispatch_state.concurrent_patients})",
        flush=True,
    )


def run_resume(
    state_dir: Path,
    end: date,
    *,
    hospital_config_path: str | None = None,
    on_forward_done: Callable[[ForwardResult], None] | None = None,
    select_patients: Callable[[ForwardResult], Collection[str] | None] | None = None,
    on_demand: bool = False,
) -> CIFDataset:
    """Restore a saved state, continue it from the day after its saved end to ``end``, and finish the run.

    ``on_forward_done`` is called after the forward loop and before the finishing steps, as in :func:`run_beta`.
    ``forward.touched`` then names the patients the resumed loop changed. ``select_patients`` is called after
    ``on_forward_done`` and returns the patients to finish (``None``, and the default: everyone).

    With ``on_demand`` only the units of the patients the run works with are read, and ``select_patients`` must name the
    patients to finish. Raises :class:`ValueError` when ``end`` is not after the saved end.
    """
    from clinosim.simulator.state.affected import person_digests, touched_patients
    from clinosim.simulator.state.checkpoint import read_checkpoint
    from clinosim.simulator.state.engine_state import restore_forward_result

    saved_end = date.fromisoformat(read_checkpoint(state_dir).end)
    if end <= saved_end:
        raise ValueError(f"end {end} is not after the saved end {saved_end}")
    forward = restore_forward_result(state_dir, hospital_config_path=hospital_config_path, end=end, on_demand=on_demand)
    before = person_digests(forward.ctx.population)
    resume_forward(forward, saved_end + timedelta(days=1))
    forward.touched = touched_patients(before, forward.ctx, forward.units)
    if on_forward_done is not None:
        on_forward_done(forward)
    patients = select_patients(forward) if select_patients is not None else None
    if on_demand:
        if patients is None:
            raise ValueError("a run that reads units on demand needs the patients to finish")
        for patient_id in sorted(patients):
            forward.units.load(patient_id)
    forward.units.order()
    return finish_run(forward, patients)


def simulate_forward(
    config: SimulatorConfig | None = None,
    hospital_config_path: str | None = None,
    cache_dir: Path | str | None = None,
) -> ForwardResult:
    """Run everything up to and including the forward loop.

    Args:
        hospital_config_path: Path to hospital operations YAML.
            If None, uses default config/hospital_operations.yaml.
        cache_dir: Optional previous-snapshot output directory (F4, session
            49). If it holds a valid ``_cache_manifest.json`` matching this
            config's seed/config_hash/country, patients whose every
            encounter was already discharged by the cache's cursor date are
            loaded from the previous CIF instead of re-simulated. Any other
            patient (new events, still-open encounters) is simulated as
            normal. ``None`` (default) disables memoization entirely —
            existing callers are unaffected.
    """
    if config is None:
        config = SimulatorConfig()

    # Issue #1736 — the newborn baseline-screen dedup tracker (hearing +
    # metabolic once-per-newborn Procedures) is module-level state in
    # ``clinosim.modules.newborn.engine``; clear it at the top of every
    # ``run_beta`` call so a second ``simulate()`` within the same Python
    # process starts from a clean slate.
    from clinosim.modules.newborn import reset_perinatal_baseline_tracker as _reset_perinatal

    _reset_perinatal()
    # Issue #3976: the fired counters are those of this run.
    fired_counters.reset()

    rng = determinism.default_rng(config.random_seed)
    # The forward-loop phases derive per-key streams from master_seed rather
    # than consuming the shared `rng`, so a replayed (cached) stay and a fresh
    # one start from the same state (cross-cursor reproduction).
    master_seed = config.random_seed

    setup = _setup_from_config(config, hospital_config_path)
    healthcare, protocols, demo = setup.healthcare, setup.protocols, setup.demo
    hospital_ops, hospital_scale, roster = setup.hospital_ops, setup.hospital_scale, setup.roster
    _inpatient_depts = setup.inpatient_departments
    # Hospital operational state (YAML-configurable per hospital)
    from clinosim.modules.facility.hospital_state import HospitalState

    hospital_state = HospitalState()

    pop_size = setup.pop_size
    beds = setup.beds
    print(f"  Hospital: {beds} beds", flush=True)
    sim_log.info("engine", "hospital_loaded", beds=beds, country=config.country)

    # Issue #5044: the population is built for the first day of the window.
    population = generate_population(
        pop_size, config.country, rng, start_date=_parse_time_range_bound(config.time_range[0]).date()
    )
    print(f"  Population: {population.total_persons} persons")
    sim_log.info(
        "engine",
        "population_generated",
        persons=population.total_persons,
        catchment=pop_size,
    )

    # Post-population enrichers (AD-56 registry) — e.g. resident identifier / insurance
    # numbering (AD-54). Each enricher uses its own sub-seed; the main random stream
    # (and golden files) is untouched (AD-16).
    register_builtin_enrichers()
    fired_counters.count("enricher.context.post_population")
    run_stage(
        POST_POPULATION,
        EnricherContext(
            config=config,
            master_seed=config.random_seed,
            population=population,
        ),
    )

    bounds = setup.bounds
    start_y, start_m = bounds.start_y, bounds.start_m
    end_y, end_m = bounds.end_y, bounds.end_m
    _window = setup.window

    # F4: previous-snapshot admission-loop cache. Only the inpatient
    # dispatch consults this cache — it is the single most expensive
    # per-event computation (full daily-loop physiology simulation).
    prev_admission_cache = _load_prev_admission_cache(cache_dir, config)

    # Activate each person at most once per (person_id, as_of_year) so a
    # person who appears across admission, readmission, post-discharge,
    # calendar and ED encounters shares one PatientProfile (consistent
    # chronic-condition onset/stage, physiology and baseline vitals).
    patient_cache: dict[tuple[str, int | None], PatientProfile] = {}
    patient_records: list[CIFPatientRecord] = []

    from clinosim.locale.loader import load_chronic_followup

    # Issue #2169: every phase — aging and mortality, life events,
    # admissions, readmissions, post-discharge follow-up, the healthcare
    # calendar (deliveries included) and ED visits — advances in one
    # month-by-month forward loop. See ``phases/_forward_loop.py``.
    _end_day = setup.stop_day
    ctx = ForwardContext(
        config=config,
        master_seed=master_seed,
        population=population,
        patient_records=patient_records,
        patient_cache=patient_cache,
        prev_admission_cache=prev_admission_cache,
        hospital_state=hospital_state,
        hospital_ops=hospital_ops,
        beds_total=hospital_ops.get("resource_capacity", {}).get("inpatient_beds", 200),
        inpatient_departments=_inpatient_depts,
        protocols=protocols,
        healthcare=healthcare,
        roster=roster,
        demo=demo,
        followup_data=load_chronic_followup(),
        country_key=country_slot(config.country, scheme="legacy_japan"),
        window=_window,
        stop_day=_end_day,
    )
    months = _months_between((start_y, start_m), (end_y, end_m))

    sim_log.info("engine", "forward_loop_start", months=len(months))
    run_forward_loop(ctx, months)
    print(
        f"  Forward loop done: {len(patient_records)} records, {ctx.n_hospital_events} hospital events "
        f"(peak concurrent: {ctx.dispatch_state.concurrent_patients})",
        flush=True,
    )

    _vital_as_of = setup.vital_as_of
    return ForwardResult(
        config=config,
        ctx=ctx,
        window=_window,
        vital_as_of=_vital_as_of,
        hospital_scale=hospital_scale,
        hospital_ops=hospital_ops,
        roster=roster,
    )


def finish_run(forward: ForwardResult, patients: Collection[str] | None = None) -> CIFDataset:
    """Finish a forward run: death-date sync, onset reconciliation, post-records enrichers, metadata.

    It mutates the records and their shared profiles in place (the view at the end date), so calling it twice on the
    same ``ForwardResult`` is not supported; a resume step must deep-copy first.

    With ``patients`` only those patients' records are finished and returned, each exactly as a full finish gives it:
    every pass reads one patient's records at a time, so a subset always holds all the records of its patients. The
    dataset's totals then count the subset.
    """
    config = forward.config
    ctx = forward.ctx
    population = ctx.population
    patient_records = ctx.patient_records
    if patients is not None:
        patient_records = [r for r in patient_records if r.patient.patient_id in patients]
    roster = forward.roster
    hospital_ops = forward.hospital_ops
    hospital_scale = forward.hospital_scale
    _window = forward.window
    _vital_as_of = forward.vital_as_of

    # AD-32: the records are the whole simulated stays; the output is their view at the end date, cut here once.
    snapshot_cutoff = snapshot_end_of_day(config.snapshot_date)
    if snapshot_cutoff is not None:
        view_records_at(patient_records, snapshot_cutoff)

    # Issue #2166: every profile of a person carries the person's one death
    # date (as known at the snapshot; a run without one hides no death), including profiles that
    # were activated for visits before the death.
    sync_profile_death_dates(patient_records, population, as_of=_vital_as_of)
    # Issue #3263: a chronic condition's onset never precedes an earlier
    # encounter of the same patient that did not list it.
    reconcile_chronic_onsets(patient_records)
    sim_log.info(
        "engine",
        "deaths_by_place",
        **death_counts_by_place(population, _window[0], _vital_as_of or _window[1]),
    )

    # Post-records enrichers (AD-56) — opt-in modules that read/extend finished records
    # (e.g. billing, devices, care-coordination write to CIFPatientRecord.extensions).
    # RM-3: pass roster so immunization enricher can populate
    # ImmunizationRecord.administered_by from the nurse pool.
    fired_counters.count("enricher.context.post_records")
    run_stage(
        POST_RECORDS,
        EnricherContext(
            config=config,
            master_seed=config.random_seed,
            population=population,
            records=patient_records,
            roster=roster,
        ),
    )

    metadata = CIFMetadata(
        clinosim_version=_clinosim_version,
        random_seed=config.random_seed,
        country=config.country,
        hospital_scale=hospital_scale,
        snapshot_date=config.snapshot_date,
        simulation_period_start=_window[0],
        simulation_period_end=_window[1],
        total_patients=distinct_patient_count(patient_records),
        total_records=len(patient_records),
        llm_mode=config.llm.judgment.mode,
    )
    # L2 profile: emit one summary line per (stage, enricher) with total
    # wall-clock and call count, then clear the accumulator for the next run.
    sim_log.flush_stage_totals()
    sim_log.info(
        "engine",
        "run_beta_done",
        patients=len(patient_records),
        country=config.country,
        seed=config.random_seed,
    )
    return CIFDataset(
        metadata=metadata,
        patients=patient_records,
        hospital_roster=list(roster.members),
        hospital_config=hospital_ops or {},
    )


def _apply_baseline_vitals_override(patient: Any, override: dict[str, Any] | None) -> None:
    """Test-only knob of a forced scenario (``patient_overrides["baseline_vitals"]``): set the
    patient's baseline vital signs right after activation, so a path that reads a vital sign
    (the oxygen course below a room-air SpO2 of 92 %) is reached by construction. Keys are
    the fields of ``BaselineVitals``; any other key raises ``ValueError``."""
    if not override:
        return
    fields = {f.name for f in dataclasses.fields(patient.baseline_vitals)} - {"reference_age_months"}
    unknown = set(override) - fields
    if unknown:
        raise ValueError(
            f"patient_overrides.baseline_vitals: unknown key(s) {sorted(unknown)}; allowed {sorted(fields)}"
        )
    for name, value in override.items():
        setattr(patient.baseline_vitals, name, type(getattr(patient.baseline_vitals, name))(value))


def _apply_anticoagulant_choice_override(patient: Any, drug_id: str | None) -> None:
    """Test-only knob of a forced scenario (``patient_overrides["anticoagulant_choice"]``): the stroke plan
    gives the patient the anticoagulant ``drug_id`` (a ``drugs`` entry of the plan's block) instead of the
    hash choice, and the patient takes no oral anticoagulant at home, so a path of the plan's own agent
    (its dose, its INR target) is reached by construction for every seed. The patient's atrial fibrillation
    is the scenario's ``chronic_conditions``."""
    if not drug_id:
        return
    patient.anticoagulant_choice = str(drug_id)
    patient.current_medications = without_home_anticoagulants(patient.current_medications)
    patient.baseline_chronic_medications = without_home_anticoagulants(patient.baseline_chronic_medications)


def run_forced(scenario: ForcedScenario, config: SimulatorConfig | None = None) -> CIFDataset:
    """Generate data for a specific forced scenario only. No population needed.

    Usage:
        from clinosim.types.config import ForcedScenario, SimulatorConfig
        scenario = ForcedScenario(disease_id="bacterial_pneumonia", count=5, archetype="treatment_resistant")
        dataset = run_forced(scenario)
    """
    if config is None:
        config = SimulatorConfig()

    # AD-60 / PR-90 class silent-no-op gate: ensure force_hai_event-carrying
    # scenarios reach enrich_hai, which reads from ctx.config.forced_scenarios
    # (not from the run_forced scenario argument). Without this injection,
    # force_hai_event is silently ignored.
    if scenario.force_hai_event is not None and scenario not in config.forced_scenarios:
        config = config.model_copy(update={"forced_scenarios": [*config.forced_scenarios, scenario]})

    fired_counters.reset()
    rng = determinism.default_rng(config.random_seed)
    healthcare = load_healthcare_config(config.country)
    roster = generate_roster(config.hospital_scale, config.country, rng)
    _demo = load_demographics(config.country)

    # Issue #3976: test-only forced complications (the protocol itself when none).
    protocol = forced_complication_protocol(load_disease_protocol(scenario.disease_id), scenario.force_complications)

    # Register built-in enrichers so the POST_ENCOUNTER stage that
    # ``_simulate_patient`` invokes (device + hai + Phase 3a lab lift) has
    # something to dispatch. Without this, ``clinosim test-disease`` /
    # forced-scenario QA paths silently produce records with no device,
    # no HAI events, and no lab lift even though the inpatient simulator
    # explicitly runs the POST_ENCOUNTER hook.
    register_builtin_enrichers()

    patient_records: list[CIFPatientRecord] = []

    for i in range(scenario.count):
        # Create patient (from overrides or random)
        if scenario.patient_overrides:
            age = scenario.patient_overrides.get("age", FORCED_SCENARIO_DEFAULT_AGE)
            sex = scenario.patient_overrides.get("sex", FORCED_SCENARIO_DEFAULT_SEX)
        else:
            age = int(rng.integers(FORCED_SCENARIO_AGE_MIN, FORCED_SCENARIO_AGE_MAX_EXCLUSIVE))
            sex = str(rng.choice(["M", "F"]))

        # Create a minimal PersonRecord for activation
        person = PersonRecord(
            person_id=f"FORCED-{i + 1:04d}",
            household_id=f"HH-FORCED-{i + 1:04d}",
            age=age,
            sex=sex,
            date_of_birth=date(FORCED_SCENARIO_REFERENCE_YEAR - age, 1, 1),
            family_name=t("module_text.test_family", lang_for(config.country)),
            given_name=t("module_text.test_given", lang_for(config.country), n=i + 1),
            chronic_conditions=scenario.patient_overrides.get("chronic_conditions", []),
        )
        patient = activate_patient(person, rng, _demo, master_seed=config.random_seed)
        _apply_baseline_vitals_override(patient, scenario.patient_overrides.get("baseline_vitals"))
        _apply_anticoagulant_choice_override(patient, scenario.patient_overrides.get("anticoagulant_choice"))

        # Force severity and archetype
        severity = scenario.severity or FORCED_SCENARIO_DEFAULT_SEVERITY

        # Create life event
        event = LifeEvent(
            person_id=patient.patient_id,
            event_type="forced",
            timestamp=FORCED_SCENARIO_EVENT_DATE,
            severity=FORCED_SCENARIO_SEVERITY_FRACTIONS.get(severity, FORCED_SCENARIO_SEVERITY_FRACTION_FALLBACK),
            disease_id=scenario.disease_id,
            requires_hospital=True,
            condition_type="mixed" if scenario.secondary_disease_id else "known_disease",
        )

        record = _simulate_patient(
            patient,
            event,
            scenario.disease_id,
            protocol,
            healthcare,
            roster,
            config,
            rng,
            forced_severity=scenario.severity,
            forced_archetype=scenario.archetype,
            secondary_protocol=load_disease_protocol(scenario.secondary_disease_id)
            if scenario.secondary_disease_id
            else None,
            # Issue #4591: test-only stay knobs (None for every population run).
            population_death_date=(
                None
                if scenario.force_death_day is None
                else FORCED_SCENARIO_EVENT_DATE + timedelta(days=scenario.force_death_day)
            ),
            force_alive_through_day=scenario.force_alive_through_day,
        )

        # Force specific complications if requested
        if scenario.complications:
            # Phase 1a: wrap forced-scenario complications in the canonical
            # dict shape. Enumeration / forced-scenario paths do not carry
            # per-complication onset info (they inject test-scoped adverse
            # events wholesale) — leave onset_day / onset_datetime None
            # and tag source="scenario_forced" so downstream consumers can
            # distinguish these from real simulation output.
            for _c in scenario.complications:
                record.complications_occurred.append(
                    build_complication(
                        name=str(_c),
                        onset_day=None,
                        onset_datetime=None,
                        source="scenario_forced",
                    )
                )

        collect_record(patient_records, record)

    _require_forced_hai_event(scenario, patient_records)

    # The stays are simulated whole; a forced run that names an end date shows them as at it.
    forced_cutoff = snapshot_end_of_day(config.snapshot_date)
    if forced_cutoff is not None:
        view_records_at(patient_records, forced_cutoff)

    metadata = CIFMetadata(
        clinosim_version=_clinosim_version,
        random_seed=config.random_seed,
        country=config.country,
        hospital_scale=config.hospital_scale,
        snapshot_date=config.snapshot_date,
        total_patients=distinct_patient_count(patient_records),
        total_records=len(patient_records),
        llm_mode="none",
    )
    return CIFDataset(
        metadata=metadata, patients=patient_records, hospital_roster=list(roster.members), hospital_config={}
    )


def _require_forced_hai_event(scenario: ForcedScenario, records: list[CIFPatientRecord]) -> None:
    """Raise ``ValueError`` when ``scenario.force_hai_event`` names an infection that no stay recorded.

    An infection is forced only onto a matching device (central line, urinary
    catheter or ventilator) placed during an ICU stay for at least two days; a
    forced run whose stays never reach that records nothing, which a test would
    otherwise read as a run with the infection in it.
    """
    forced = scenario.force_hai_event
    if not forced or not forced.get("hai_type"):
        return
    wanted = forced["hai_type"]
    if any(event.hai_type == wanted for r in records for event in r.extensions.get("hai") or []):
        return
    raise ValueError(
        f"force_hai_event: no stay of scenario {scenario.disease_id!r} (severity={scenario.severity!r}, "
        f"count={scenario.count}) recorded the {wanted!r} infection. It needs the matching device placed in an "
        "ICU stay for at least two days: use a severity, archetype, seed or count whose stay reaches the ICU."
    )


def run_alpha(config: SimulatorConfig | None = None) -> CIFDataset:
    """Backward-compatible alpha: 1 pneumonia patient via ForcedScenario."""
    scenario = ForcedScenario(
        disease_id="bacterial_pneumonia",
        count=1,
        severity="moderate",
        archetype="smooth_recovery",
        patient_overrides={"age": 72, "sex": "F"},
    )
    return run_forced(scenario, config)
