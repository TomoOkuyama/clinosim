"""Simulator dispatch + overlap-handling cluster.

Extracted verbatim from ``clinosim/simulator/engine.py`` as step C2b of
the full-review Phase C engine split (CRITICAL C2). Behavior is byte-
identical — ``engine.py`` re-exports these names via lazy imports so
every call site stays intact.

This module carries no RNG consumption of its own: ``_dispatch_hospital_events``
threads ``derive_phase_rng`` sub-seeds through to ``_simulate_patient``
and ``_simulate_unknown_condition``, both of which live in sibling
modules. Order is determined by the caller's event list, not by any
helper here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from clinosim.codes.hl7_encounter import AdmitSource
from clinosim.modules.clinical_course.complications import build_complication
from clinosim.modules.order.engine import replay_order_to_state
from clinosim.modules.population.engine import LifeEvent
from clinosim.modules.population.vital_status import defer_death_past_stay, known_death_date, record_hospital_death
from clinosim.modules.triage.engine import ed_arrival
from clinosim.seeding import PHASE_INPATIENT_SIM, derive_phase_rng
from clinosim.simulator.helpers import _deactivate_to_layer1, _sample_secondary_disease, note_prior_stroke
from clinosim.simulator.inpatient import _simulate_patient
from clinosim.simulator.record_collect import collect_record
from clinosim.simulator.unknown_condition import _simulate_unknown_condition
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterType
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile


def _find_active_inpatient_record(
    patient_records: list[CIFPatientRecord],
    person_id: str,
    event_time: datetime,
) -> CIFPatientRecord | None:
    """Return the patient's currently-active inpatient record at ``event_time``.

    Issue #848: the population life-event stream can fire a new disease
    event for a person who is still admitted for an earlier event
    (POP-000170 developed acute coronary syndrome on day 37 of a 46-day
    pancreatitis admission). Prior behavior: a wholly separate inpatient
    encounter got created for the new event, and the two admissions
    coexisted in the CIF (17 cross-department overlaps + 8 same-department
    overlaps in the JP p=10000 s500 sample) — physically impossible in
    a single 50-bed hospital.

    A record is "active" when its lead encounter is an inpatient stay,
    ``admission_datetime <= event_time``, and ``discharge_datetime`` is
    absent (still admitted at snapshot) or strictly after ``event_time``.
    Returns the most-recently-admitted such record if several match
    (typically only one for a given moment).
    """
    active: CIFPatientRecord | None = None
    best_admission_datetime: datetime | None = None
    for record in patient_records:
        if record.patient.patient_id != person_id:
            continue
        if not record.encounters:
            continue
        enc = record.encounters[0]
        if enc.encounter_type != EncounterType.INPATIENT:
            continue
        if enc.admission_datetime is None or enc.admission_datetime > event_time:
            continue
        if enc.discharge_datetime is not None and enc.discharge_datetime <= event_time:
            continue
        if best_admission_datetime is None or enc.admission_datetime > best_admission_datetime:
            best_admission_datetime = enc.admission_datetime
            active = record
    return active


class InpatientStayIndex:
    """Each patient's inpatient records, read incrementally from the run's
    append-only ``patient_records`` (Issue #2996), so a point-in-time
    "is the patient admitted?" check does not scan every record. A patient
    admitted through the ED is in the stay from the ED arrival
    (``ed_phase_window``), so a visit planned in the ED phase is not held
    (Issue #4782)."""

    def __init__(self) -> None:
        self._by_patient: dict[str, list[CIFPatientRecord]] = {}
        self._seen = 0

    def records_of(self, patient_records: list[CIFPatientRecord], person_id: str) -> list[CIFPatientRecord]:
        """The patient's inpatient records in the order of ``patient_records``: all that the stay and overlap checks
        below look at, without scanning every record of the run (Issue #5156)."""
        for record in patient_records[self._seen :]:
            if record.encounters and record.encounters[0].encounter_type == EncounterType.INPATIENT:
                self._by_patient.setdefault(record.patient.patient_id, []).append(record)
        self._seen = len(patient_records)
        return self._by_patient.get(person_id, [])

    def active_at(
        self, patient_records: list[CIFPatientRecord], person_id: str, when: datetime
    ) -> CIFPatientRecord | None:
        """The patient's inpatient record whose stay covers ``when``
        (``_find_active_inpatient_record`` semantics), or ``None``."""
        stays = self.records_of(patient_records, person_id)
        active = _find_active_inpatient_record(stays, person_id, when)
        if active is not None:
            return active
        for record in stays:
            admission = record.encounters[0].admission_datetime
            if (
                record.encounters[0].admit_source == AdmitSource.EMD
                and admission is not None
                and ed_arrival(admission) <= when < admission
            ):
                return record
        return None


def _find_overlapping_inpatient_record(
    patient_records: list[CIFPatientRecord],
    person_id: str,
    event_time: datetime,
    estimated_los_days: int = 30,
) -> CIFPatientRecord | None:
    """Return any patient inpatient record whose stay would overlap a new admission.

    Issue #848 fu: ``_find_active_inpatient_record`` is a point-in-time
    check — "is the patient admitted RIGHT NOW at event_time?" That is
    the correct gate for the main inpatient dispatch loop, which
    processes life events chronologically (no later admission exists in
    ``patient_records`` yet). The readmission dispatch runs AFTER the
    main loop, so ``patient_records`` at that point contains life-event
    admissions whose start is AFTER the readmission's scheduled admit
    time — the point-check misses the overlap because the later
    admission isn't "active" at event_time yet.

    This function checks period-overlap: if any existing inpatient
    encounter's ``[admission, discharge]`` intersects
    ``[event_time, event_time + estimated_los_days]``, return it. The
    30-day default LOS estimate is intentionally generous — median
    inpatient LOS in the sim is ~14 days, so the window covers the
    long-tail admissions without pulling in unrelated future
    encounters. Returns the earliest-admitting overlap so a
    complication merges into the earlier stay rather than a later one.
    """
    est_discharge = event_time + timedelta(days=estimated_los_days)
    best: CIFPatientRecord | None = None
    best_admission_datetime: datetime | None = None
    for record in patient_records:
        if record.patient.patient_id != person_id:
            continue
        if not record.encounters:
            continue
        enc = record.encounters[0]
        if enc.encounter_type != EncounterType.INPATIENT:
            continue
        if enc.admission_datetime is None:
            continue
        rec_end = enc.discharge_datetime
        if rec_end is not None and rec_end <= event_time:
            continue
        if enc.admission_datetime >= est_discharge:
            continue
        if best_admission_datetime is None or enc.admission_datetime < best_admission_datetime:
            best_admission_datetime = enc.admission_datetime
            best = record
    return best


def _verify_no_actual_overlap(
    patient_records: list[CIFPatientRecord],
    new_record: CIFPatientRecord,
) -> CIFPatientRecord | None:
    """Post-hoc overlap check using the just-simulated encounter's ACTUAL
    ``admission_datetime`` and ``discharge_datetime`` — not the
    ``date + noon`` sentinel that fed the pre-dispatch gate.

    Issue #1430: ``_find_active_inpatient_record`` (main loop) and
    ``_find_overlapping_inpatient_record`` (readmission loop) both key off
    ``event_time = datetime(year, month, day, 12, 0)`` because the
    life-event stream carries date-precision timestamps. The actual admit
    hour is not decided until ``_simulate_patient`` runs, so both gates
    can miss overlaps that manifest at the hour level:

    - Main loop: two same-day life events for one person. The first
      lands with ``admission_datetime = 18:03``. The second's noon gate
      sees a record whose ``admission_datetime (18:03) > event_time
      (12:00)``, so the record is skipped (``_find_active_inpatient_record``
      only counts records already active *at* event_time). The second
      then simulates and lands at ``19:46`` — a physically-concurrent
      stay the pre-dispatch gate never had the data to catch.

    - Readmission loop: a readmission fires the same day the prior stay
      is discharged. Prior discharge is ``10:37``, readmission's noon
      gate sees ``rec_end (10:37) <= event_time (12:00)``, so the record
      is skipped as already-ended. The readmission then simulates and
      lands at ``06:12`` — before the prior discharge (time-machine
      violation).

    Both cases share the same shape: the pre-dispatch gate is
    date-precision, the actual admission clock is hour-precision, so a
    post-hoc verifier is the right place to catch the residual overlap.
    Returns the earliest-admitting existing record whose period intersects
    the new record's actual period, if any. Callers merge the new
    disease into that record (mirroring the pre-dispatch merge path) and
    discard the concurrent stay.
    """
    if not new_record.encounters:
        return None
    new_enc = new_record.encounters[0]
    if new_enc.encounter_type != EncounterType.INPATIENT:
        return None
    new_admit = new_enc.admission_datetime
    if new_admit is None:
        return None
    new_dc = new_enc.discharge_datetime if new_enc.discharge_datetime is not None else datetime.max
    person_id = new_record.patient.patient_id
    best: CIFPatientRecord | None = None
    best_admission_datetime: datetime | None = None
    for record in patient_records:
        if record is new_record:
            continue
        if record.patient.patient_id != person_id:
            continue
        if not record.encounters:
            continue
        enc = record.encounters[0]
        if enc.encounter_type != EncounterType.INPATIENT:
            continue
        rec_start = enc.admission_datetime
        if rec_start is None:
            continue
        rec_end = enc.discharge_datetime if enc.discharge_datetime is not None else datetime.max
        if rec_start >= new_dc:
            continue
        if rec_end <= new_admit:
            continue
        if best_admission_datetime is None or rec_start < best_admission_datetime:
            best_admission_datetime = rec_start
            best = record
    return best


def _handle_overlap_via_merge(
    patient_records: list[CIFPatientRecord],
    new_record: CIFPatientRecord,
    disease_id: str,
    *,
    companions: list[CIFPatientRecord] | None = None,
) -> CIFPatientRecord | None:
    """Post-hoc overlap check + merge, with optional companion rewrite.

    Consolidates the ``_verify_no_actual_overlap`` + ``_merge_disease_into_active_encounter``
    pattern used at every inpatient-dispatch append site. When an overlap
    is detected, the new record's disease is merged into the earlier
    surviving stay (as an in-hospital complication), and any companion
    record's ``admit_source_encounter_id`` (FHIR ``Encounter.partOf``)
    pointing at ``new_record``'s encounter is repointed to the surviving
    encounter — so a mother-side delivery merged into an ongoing
    admission does not leave the newborn's ``partOf`` reference dangling.

    Issue #1436: the two-site wiring in #1430 (main + readmission loop)
    missed the perinatal / abortion / unknown_condition sibling
    dispatchers. This helper is what those sites call.
    """
    overlap = _verify_no_actual_overlap(patient_records, new_record)
    if overlap is None:
        return None
    admit_dt = new_record.encounters[0].admission_datetime
    _merge_disease_into_active_encounter(overlap, disease_id, admit_dt)
    if companions:
        new_enc_id = new_record.encounters[0].encounter_id
        target_enc_id = overlap.encounters[0].encounter_id
        for comp in companions:
            for enc in comp.encounters:
                if enc.admit_source_encounter_id == new_enc_id:
                    enc.admit_source_encounter_id = target_enc_id
    return overlap


def _merge_disease_into_active_encounter(
    active_record: CIFPatientRecord,
    disease_id: str,
    event_time: datetime,
) -> None:
    """Merge a new-disease life event into an already-admitted patient's record.

    Issue #848 full-C: rather than opening a second concurrent encounter
    (physically impossible in one hospital), a new-disease event that
    fires while the patient is admitted is recorded as an in-hospital
    complication on the existing encounter — this is what real EHR
    practice does (cardiology consult / CCU transfer on the same
    encounter). Data captured:

    - ``complications_occurred``: the new disease id is appended
      (idempotent — no duplicates).
    - ``condition_event.condition_type``: promoted to ``"mixed"`` when it
      was any of the single-condition types (``known_disease``,
      ``unknown``, ``ed_visit``); ``post_discharge_followup`` and
      ``chronic_followup`` are outpatient labels and are not overwritten
      here (defensive — the caller gates on inpatient records only).
    - ``condition_event.ground_truth_diseases``: appended (idempotent).
    - ``clinical_diagnosis.working_diagnoses``: a
      ``{disease_id, onset_day, onset_datetime}`` entry is appended so
      downstream FHIR emit can render the new diagnosis as a secondary
      Condition timestamped at the intra-admission onset (not the
      admission date). The onset is never before the admission: an
      earlier ``event_time`` is held at the admission time (Issue #4586).

    Order/lab/vital simulation for the complication is deliberately not
    invoked here — the simulator's per-disease protocol is designed
    around an isolated admission (discharge date, LOS pacing, etc.) and
    cannot be dropped into the middle of another admission's timeline
    without a substantial refactor of ``_simulate_patient``. Recording
    the complication as a diagnostic fact + a working-diagnosis entry
    preserves the clinical signal (this patient developed X on day N)
    without fabricating a treatment timeline that would not agree with
    the pre-simulated existing admission's flow. Full order/lab
    simulation for in-hospital complications is a future enhancement
    (tracked in the follow-up section of the #848 discussion).
    """
    if not active_record.encounters:
        return
    admit_dt = active_record.encounters[0].admission_datetime
    # Issue #4586: the time handed over can precede this stay's admission (the
    # discarded overlapping stay's own admission earlier the same day, or a
    # readmission date days before a later stay). A disease diagnosed in this
    # stay is not dated before it began: the onset is the later of the two.
    if admit_dt and event_time < admit_dt:
        event_time = admit_dt
    onset_day = (event_time.date() - admit_dt.date()).days if admit_dt else 0

    existing_names = {(e.get("name") if isinstance(e, dict) else str(e)) for e in active_record.complications_occurred}
    if disease_id not in existing_names:
        active_record.complications_occurred.append(
            build_complication(
                name=disease_id,
                onset_day=onset_day,
                onset_datetime=event_time.isoformat(),
                source="in_hospital_new_disease",
            )
        )

    ce = active_record.condition_event
    if ce is not None:
        if ce.condition_type in ("known_disease", "unknown", "ed_visit"):
            ce.condition_type = "mixed"
        if disease_id not in ce.ground_truth_diseases:
            ce.ground_truth_diseases.append(disease_id)

    cd = active_record.clinical_diagnosis
    if cd is not None and isinstance(cd.working_diagnoses, list):
        cd.working_diagnoses.append(
            {
                "disease_id": disease_id,
                "onset_day": onset_day,
                "onset_datetime": event_time.isoformat(),
                "source": "in_hospital_complication",
            }
        )


def _replay_cached_admission_queue(
    record: CIFPatientRecord | None,
    hospital_state: Any,
    hospital_ops: dict,
) -> None:
    """Apply a cache-hit admission's lab/imaging queue increments to hospital_state.

    Issue #761: on the cold path, each order in `_simulate_patient` calls
    `calculate_result_time_from_state` → `hospital_state.add_to_queue`,
    so later unrelated admissions see the accumulated congestion. A cache
    hit skips `_simulate_patient` entirely, dropping those increments —
    so `result_datetime` on later cold-simulated admissions drifts from
    the cold-path reference. Replaying the orders carried on the cached
    record re-applies the same `(resource_type, scheduled)` increments
    the cached record so the queue accumulates identically across cold
    and memo runs. No-op when the record is None or hospital_state is
    None (legacy path).
    """
    if record is None or hospital_state is None:
        return
    for order in record.orders:
        replay_order_to_state(order, hospital_state, hospital_ops)


@dataclass
class _DispatchState:
    """Mutable scalars rebound inside the inpatient dispatch loop.

    Promoted to a dataclass so the per-month dispatch helper can be a
    module-level function (not a closure with ``nonlocal`` rebinds).
    The three fields were the only names the pre-split closure
    rebound; everything else (``patient_records``, ``patient_cache``,
    ``hospital_state``, ``prev_admission_cache``, …) is a reference
    through which mutations propagate without rebinding.

    - ``concurrent_patients``: current count of patients physically
      inside the hospital (bumped on admit, decremented on same-day
      discharge replay / overlap merges / unknown-condition drop /
      post-hoc overlap merge).
    - ``active_discharges``: FIFO of ``(discharge_date, beds_freed)``
      tuples the loop replays on each event to free beds whose
      discharge dates have passed.

    Progress is reported per month by the forward loop
    (``forward_progress``), not per dispatched event.
    """

    concurrent_patients: int = 0
    active_discharges: list[tuple] = field(default_factory=list)


def _dispatch_hospital_events(
    *,
    events: list[LifeEvent],
    state: _DispatchState,
    patient_records: list[CIFPatientRecord],
    patient_cache: dict[tuple[str, int | None], PatientProfile],
    prev_admission_cache: dict[tuple[str, str, str], CIFPatientRecord],
    population: Any,
    hospital_state: Any,
    hospital_ops: dict[str, Any],
    beds_total: int,
    protocols: dict[str, Any],
    healthcare: Any,
    roster: Any,
    config: SimulatorConfig,
    master_seed: int,
    demo: dict[str, Any],
    before_stay: Callable[[str, date, Any], frozenset[str]] | None = None,
    inpatient_stays: InpatientStayIndex | None = None,
) -> None:
    """Dispatch a chunk of hospital-admit life events through the
    full inpatient / unknown-condition pipeline.

    Shared mutable scalars live on ``state`` (``_DispatchState``) so
    this helper is module-level — the pre-split version was a closure
    over ``run_beta`` with three ``nonlocal`` rebinds. All other
    shared state (``patient_records``, ``patient_cache``,
    ``prev_admission_cache``, ``hospital_state``) propagates through
    object references and dict / list mutation; nothing else is
    rebound.

    ``before_stay(person_id, admission_day, protocol)`` is called for a disease stay
    that is about to happen; it returns the admission tests already resulted
    before it (Issue #4701).
    """
    from clinosim.simulator.engine import _activate_cached_person

    stays = inpatient_stays if inpatient_stays is not None else InpatientStayIndex()

    for event in events:
        event_time = datetime(event.event_date.year, event.event_date.month, event.event_date.day, 12, 0)
        hospital_state.update_for_time(event_time, hospital_ops)
        new_active = []
        for dc_date, beds in state.active_discharges:
            if dc_date <= event.event_date:
                hospital_state.bed_occupancy = max(0, hospital_state.bed_occupancy - beds)
                state.concurrent_patients = max(0, state.concurrent_patients - 1)
            else:
                new_active.append((dc_date, beds))
        state.active_discharges = new_active

        hospital_state.bed_occupancy = min(0.99, hospital_state.bed_occupancy + 1.0 / beds_total)
        state.concurrent_patients += 1

        person = population.get_person(event.person_id)
        if person is None or not person.is_in_population_at(event_time.date()):
            continue

        patient = _activate_cached_person(
            person,
            as_of_year=event_time.year,
            patient_cache=patient_cache,
            master_seed=master_seed,
            demo=demo,
        )
        disease_id = event.disease_id

        _active = _find_active_inpatient_record(
            stays.records_of(patient_records, event.person_id), event.person_id, event_time
        )
        if _active is not None:
            _merge_disease_into_active_encounter(_active, disease_id, event_time)
            hospital_state.bed_occupancy = max(0.0, hospital_state.bed_occupancy - 1.0 / beds_total)
            state.concurrent_patients = max(0, state.concurrent_patients - 1)
            continue

        event_key = f"{event.person_id}|{event.event_date.isoformat()}|{disease_id}"
        event_rng = derive_phase_rng(master_seed, PHASE_INPATIENT_SIM, event_key)
        cache_key = (event.person_id, event.event_date.isoformat(), disease_id)

        if event.condition_type == "unknown" or disease_id.startswith("unknown_"):
            record: CIFPatientRecord | None
            if cache_key in prev_admission_cache:
                record = prev_admission_cache[cache_key]
                _replay_cached_admission_queue(record, hospital_state, hospital_ops)
            else:
                record = _simulate_unknown_condition(
                    patient,
                    event,
                    event_rng,
                    healthcare,
                    roster,
                    hospital_ops=hospital_ops,
                    config=config,
                )
            if record:
                _post_hoc_overlap = _handle_overlap_via_merge(
                    stays.records_of(patient_records, event.person_id), record, disease_id
                )
                if _post_hoc_overlap is not None:
                    hospital_state.bed_occupancy = max(0.0, hospital_state.bed_occupancy - 1.0 / beds_total)
                    state.concurrent_patients = max(0, state.concurrent_patients - 1)
                    continue
                collect_record(patient_records, record)
                person.has_visited_hospital = True
                person.visit_count += 1
                # Issue #3633: a stay without a death course keeps the death out.
                defer_death_past_stay(person, record, master_seed)
            continue

        protocol = protocols.get(disease_id)
        if protocol is None:
            continue

        secondary_protocol = None
        if event.condition_type == "mixed":
            secondary_protocol = _sample_secondary_disease(
                patient,
                disease_id,
                protocols,
                event_rng,
            )

        reused = before_stay(event.person_id, event.event_date, protocol) if before_stay else frozenset()
        if cache_key in prev_admission_cache:
            record = prev_admission_cache[cache_key]
            _replay_cached_admission_queue(record, hospital_state, hospital_ops)
        else:
            record = _simulate_patient(
                patient,
                event,
                disease_id,
                protocol,
                healthcare,
                roster,
                config,
                event_rng,
                secondary_protocol=secondary_protocol,
                is_readmission=event.is_readmission,
                prior_encounter_id=event.prior_encounter_id,
                readmission_number=event.readmission_number,
                hospital_state=hospital_state,
                hospital_ops=hospital_ops,
                population_death_date=known_death_date(person),
                reused_tests=reused,
            )
        _post_hoc_overlap = _verify_no_actual_overlap(stays.records_of(patient_records, event.person_id), record)
        if _post_hoc_overlap is not None:
            _merge_disease_into_active_encounter(_post_hoc_overlap, disease_id, record.encounters[0].admission_datetime)
            hospital_state.bed_occupancy = max(0.0, hospital_state.bed_occupancy - 1.0 / beds_total)
            state.concurrent_patients = max(0, state.concurrent_patients - 1)
            continue
        note_prior_stroke(person, disease_id, record)  # Issue #4764: a recurrent stroke
        _deactivate_to_layer1(person, record, disease_id, patient_cache=patient_cache)
        # After the write-back, so the record holds the conditions and medications its own stay added.
        collect_record(patient_records, record)
        if record.encounters and record.encounters[0].discharge_datetime:
            dc_date = record.encounters[0].discharge_datetime.date()
            state.active_discharges.append((dc_date, 1.0 / beds_total))
        record_hospital_death(person, record)
        defer_death_past_stay(person, record, master_seed)
