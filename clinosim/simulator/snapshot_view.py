"""The output view at the end date: every cut of the simulation's whole stays lives here.

The forward simulation never reads the end date. A stay is simulated to its planned end, whatever the end date is,
and the records are cut here, once, before the post-record passes and the output. A run to ``E1`` then holds the
first part of the records of a run to ``E2`` (``E1 < E2``), seen at ``E1``.

``view_records_at(records, cutoff)`` applies, in place and drawing nothing:

1. every record: an order, vital sign, laboratory result, administration, ADL assessment, nursing risk assessment,
   intake / output record, procedure, rehabilitation session, microbiology result and document dated after
   ``cutoff`` is dropped;
2. every record: a result reported after ``cutoff`` is withheld from its order (``withhold_results_after_snapshot``);
3. an inpatient, unknown-condition or delivery stay whose discharge is after ``cutoff`` is shown in progress, with no
   discharge, discharge disposition, discharging physician, discharge prescription or death, its hospital course cut
   (``cut_open_stay_course_at_snapshot``), its running procedure ended, its later rehabilitation and intake / output
   dropped (``cut_open_stay_at_snapshot``) and its hospital-acquired infections cut (``hai.cut_at_snapshot``);
4. a patient born within ``NEWBORN_NAMING_WINDOW_DAYS`` of the end day is shown without a given name;
5. a death after ``cutoff`` is not known to the patient profile, nor an allergy with an onset after it, nor a state
   period (pregnancy) that starts after it; a period running at ``cutoff`` keeps its planned dates.

``cutoff`` is the last second of the end day (``snapshot_end_of_day``).

Every rule reports the date of what it hides (``clinosim.next_change``): a later end date shows it, so a rule added
here reports too.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Any

from clinosim.fired_counters import count
from clinosim.modules.clinical_course.complications import complication_names
from clinosim.modules.clinical_course.delirium import delirium_code, has_delirium
from clinosim.modules.hai import cut_at_snapshot
from clinosim.modules.output.cif_writer import record_key
from clinosim.next_change import report, writing_record
from clinosim.simulator.encounter_setup import fit_rehab_sessions_in_stay
from clinosim.simulator.perinatal import NEWBORN_NAMING_WINDOW_DAYS
from clinosim.timeutil import parse_iso_datetime
from clinosim.types.encounter import EncounterStatus, IntakeOutputRecord, Order, OrderStatus
from clinosim.types.output import CIFPatientRecord
from clinosim.types.procedure import ProcedureRecord, RehabSession


def withhold_results_after_snapshot(orders: Iterable[Order], snapshot_dt: datetime) -> None:
    """An order whose result is reported after the snapshot holds no result yet, in place (of any stay, open or not).

    The order itself was placed by the snapshot (an evening specimen of the snapshot day); its result is
    reported the next morning, so at the snapshot it is in progress (AD-32).
    """
    for order in orders:
        if order.result is not None and order.result.result_datetime > snapshot_dt:
            order.result = None
            order.status = OrderStatus.IN_PROGRESS
            count("simulator.snapshot.result_withheld")


def cut_open_stay_at_snapshot(
    snapshot_dt: datetime,
    procedures: Iterable[ProcedureRecord],
    rehab_sessions: Iterable[RehabSession],
    io_records: Iterable[IntakeOutputRecord],
) -> tuple[list[ProcedureRecord], list[RehabSession], list[IntakeOutputRecord]]:
    """What a stay still open at the snapshot holds of its per-day generators (AD-32, Issue #4038).

    The simulated stay runs to its planned end; nothing dated after
    ``snapshot_dt`` (the end of the snapshot day) is kept, as for its labs,
    vitals, orders and administrations. A procedure that starts after it is
    dropped, one still running at it ends at it; a rehabilitation session that
    does not end by it and an intake / output record of a later day are dropped.
    """
    kept_procedures = []
    for p in procedures:
        if p.start_datetime > snapshot_dt:
            continue
        if p.end_datetime > snapshot_dt:
            p.end_datetime = snapshot_dt
            p.sync_duration()
        kept_procedures.append(p)
    return (
        kept_procedures,
        fit_rehab_sessions_in_stay(rehab_sessions, datetime.min, snapshot_dt),
        [r for r in io_records if r.date <= snapshot_dt.date()],
    )


def cut_open_stay_course_at_snapshot(record: CIFPatientRecord, snapshot_dt: datetime) -> None:
    """The clinical course of a stay still open at the snapshot, cut at it, in place (AD-32, Issue #4298).

    The daily loop runs the stay to its planned end, so its complications, the
    working diagnoses they date and its physiological states reach past the
    snapshot. Nothing dated after ``snapshot_dt`` (the end of the snapshot day)
    is kept, as for the stay's per-day generators (``cut_open_stay_at_snapshot``):

    - a complication whose onset is after the snapshot day is dropped; one that
      began by then and whose recorded resolution day is after it keeps no
      ``resolution_day`` / ``duration_days`` (it still lasts at the snapshot);
    - a working diagnosis whose onset is after the snapshot day is dropped;
    - a carried complication of a dropped complication is dropped, and so is the
      delirium secondary code when only a dropped complication named a delirium;
    - a physiological state timed after ``snapshot_dt`` is dropped;
    - an ICU discharge day (``icu_discharge_day``, the step-down to the ward)
      after the snapshot day is dropped, so the patient is still in the ICU at
      the snapshot; an ICU transfer day after it is dropped with the transfer
      (``icu_transferred`` False, Issue #4343; also counted as
      ``simulator.snapshot.icu_course_cut``).

    The day of an onset is its ``onset_datetime``, else the admission day plus
    its ``onset_day``; an entry with neither is kept. Every dropped or shortened
    entry counts as ``simulator.snapshot.course_cut``. Draws nothing.
    """
    snapshot_day = snapshot_dt.date()
    admitted = record.encounters[0].admission_datetime.date() if record.encounters else None

    pid = record.patient.patient_id

    def is_after_snapshot(entry: Any) -> bool:
        day = _onset_day(entry, admitted)
        if day is None or day <= snapshot_day:
            return False
        report(pid, day)
        return True

    cut = 0
    kept: list[dict[str, Any] | str] = []
    dropped_names: set[str] = set()
    for entry in record.complications_occurred:
        if is_after_snapshot(entry):
            dropped_names.add(str(entry.get("name") or "") if isinstance(entry, dict) else "")
            cut += 1
            continue
        if admitted is not None and isinstance(entry, dict) and _is_resolved_after(entry, admitted, snapshot_day):
            report(pid, admitted + timedelta(days=int(entry["resolution_day"])))
            entry = {k: v for k, v in entry.items() if k not in ("resolution_day", "duration_days")}
            cut += 1
        kept.append(entry)
    record.complications_occurred = kept

    dx = record.clinical_diagnosis
    working = [w for w in dx.working_diagnoses if not is_after_snapshot(w)]
    cut += len(dx.working_diagnoses) - len(working)
    dx.working_diagnoses = working
    kept_names = set(complication_names(kept))
    lost = dropped_names - kept_names
    carried = [c for c in dx.carried_complications if str(c.get("name") or "") not in lost]
    cut += len(dx.carried_complications) - len(carried)
    dx.carried_complications = carried
    if has_delirium(lost) and not has_delirium(kept_names) and delirium_code() in dx.secondary_diagnosis_codes:
        dx.secondary_diagnosis_codes = [c for c in dx.secondary_diagnosis_codes if c != delirium_code()]
        cut += 1

    states = _kept(record.physiological_states, lambda st: st.state_datetime, snapshot_dt, pid)
    cut += len(record.physiological_states) - len(states)
    record.physiological_states = states
    cut += _cut_icu_course(record, snapshot_day)
    count("simulator.snapshot.course_cut", cut)


def _cut_icu_course(record: CIFPatientRecord, snapshot_day: date) -> int:
    """Drop the ICU transfer and discharge days of ``record`` after ``snapshot_day``; the number dropped (Issue #4343).

    Both are hospital days counted from the admission day (``fhir_r4`` places
    them at the admission clock time of that day).
    """
    if not record.encounters:
        return 0
    admitted = record.encounters[0].admission_datetime.date()

    def is_after(day: int | None) -> bool:
        if day is None or day < 0 or admitted + timedelta(days=day) <= snapshot_day:
            return False
        report(record.patient.patient_id, admitted + timedelta(days=day))
        return True

    cut = 0
    if is_after(record.icu_discharge_day):
        record.icu_discharge_day = None
        cut += 1
    if is_after(record.icu_transferred_day):
        record.icu_transferred, record.icu_transferred_day = False, -1
        cut += 1
    count("simulator.snapshot.icu_course_cut", cut)
    return cut


def _is_resolved_after(entry: dict[str, Any], admitted: date | None, day: date) -> bool:
    """Whether the recorded resolution day of a complication (``admitted`` plus ``resolution_day``) is after ``day``."""
    resolved = entry.get("resolution_day")
    return admitted is not None and resolved is not None and admitted + timedelta(days=int(resolved)) > day


def _onset_day(entry: Any, admitted: date | None) -> date | None:
    """The day of an entry's onset: its ``onset_datetime``, else ``admitted`` plus its ``onset_day``."""
    if not isinstance(entry, dict):
        return None
    onset = parse_iso_datetime(entry.get("onset_datetime"), lenient=True)
    if onset is not None:
        return onset.date()
    if admitted is not None and entry.get("onset_day") is not None:
        return admitted + timedelta(days=int(entry["onset_day"]))
    return None


def view_records_at(records: list[CIFPatientRecord], cutoff: datetime) -> None:
    """Show ``records`` as known at ``cutoff`` (the last second of the end day), in place; draws nothing.

    See the module docstring for the rules. A stay whose discharge is after ``cutoff`` is cut as an open stay; every
    record loses what is dated after ``cutoff``.
    """
    for index, rec in enumerate(records):
        # What is cut belongs to the record too: a resume builds a record again once something it lacked is known.
        with writing_record(record_key(rec, index)):
            _view_record(rec, cutoff)


def is_stay_open_at(rec: CIFPatientRecord, cutoff: datetime) -> bool:
    """Whether ``rec`` is a stay (a visit that runs past midnight of the end day included) whose end, discharge or
    death, is after ``cutoff``."""
    if not rec.encounters:
        return False
    lead = rec.encounters[0]
    return lead.discharge_datetime is not None and lead.discharge_datetime > cutoff


def _kept(items: Iterable[Any], when: Callable[[Any], Any], limit: Any, patient_id: str) -> list[Any]:
    """The ``items`` dated by ``limit`` (an item ``when`` gives no date for is kept); the date of each other one is
    reported as a next change of the patient."""
    kept = []
    for item in items:
        at = when(item)
        if at is None or at <= limit:
            kept.append(item)
        else:
            report(patient_id, at)
    return kept


def _view_record(rec: CIFPatientRecord, cutoff: datetime) -> None:
    """Cut one record at ``cutoff``: the open-stay status and course first, then everything dated after it."""
    is_open = is_stay_open_at(rec, cutoff)
    if is_open:
        report(rec.patient.patient_id, rec.encounters[0].discharge_datetime)
        _open_stay_status(rec, cutoff)
        cut_open_stay_course_at_snapshot(rec, cutoff)
    cut_at_snapshot(rec, cutoff)
    _drop_after_cutoff(rec, cutoff, is_open)
    for order in rec.orders:
        if order.result is not None and order.result.result_datetime > cutoff:
            report(rec.patient.patient_id, order.result.result_datetime)
    withhold_results_after_snapshot(rec.orders, cutoff)
    _view_newborn_screen(rec, cutoff)
    _view_antibiotics(rec, cutoff)
    _view_devices_and_imaging(rec, cutoff)
    _hide_future_death(rec, cutoff)
    _blank_newborn_name(rec, cutoff)


def _open_stay_status(rec: CIFPatientRecord, cutoff: datetime) -> None:
    """A stay open at ``cutoff`` is in progress: no discharge, no discharge prescription, no death (AD-32).

    A death after the end date is not known to the record either, so the patient is alive in it (Issue #3759).
    The clinical impressions of the stay keep the open-stay wording, the last one in progress (Issue #4388).
    """
    _reword_open_impressions(rec, cutoff)
    for enc in rec.encounters:
        enc.status = EncounterStatus.IN_PROGRESS
        enc.discharge_datetime = None
        enc.discharge_disposition = ""  # not yet discharged
        enc.discharging_physician_id = ""
    rec.discharge_prescription = None
    rec.deceased = False
    rec.death_day = None
    count("simulator.snapshot.open_stay")


def _reword_open_impressions(rec: CIFPatientRecord, cutoff: datetime) -> None:
    """The clinical impressions of a stay open at ``cutoff``: the ones by ``cutoff`` state no planned length and the
    last of them is the one in progress. Needs the whole stay's discharge, so it runs before the status is cut."""
    from clinosim.modules.document.engine import compute_los_days, impression_description

    impressions = (rec.extensions or {}).get("clinical_impressions") or []
    lead = rec.encounters[0]
    if not impressions or lead.discharge_datetime is None:
        return
    los_days = compute_los_days(lead.admission_datetime, lead.discharge_datetime, rec.physiological_states)
    enc_type_val = str(lead.encounter_type.value)
    kept = [c for c in impressions if _impression_day(c) <= cutoff.date()]
    for ci in kept:
        ci.is_in_progress = ci is kept[-1]
        ci.description = impression_description(
            encounter=lead, enc_type_val=enc_type_val, day=ci.day_index, los_days=los_days, lang="en", in_progress=True
        )
        ci.description_ja = impression_description(
            encounter=lead, enc_type_val=enc_type_val, day=ci.day_index, los_days=los_days, lang="ja", in_progress=True
        )


def _impression_day(ci: Any) -> date:
    """The day of a clinical impression (its ``date`` may be a date or a datetime)."""
    return ci.date.date() if isinstance(ci.date, datetime) else ci.date


def _drop_after_cutoff(rec: CIFPatientRecord, cutoff: datetime, is_open: bool) -> None:
    """Keep of ``rec`` only what is dated by ``cutoff`` (rule 1); a stay open at it also ends its running procedure
    and cuts its rehabilitation and intake / output (``cut_open_stay_at_snapshot``)."""
    day = cutoff.date()
    pid = rec.patient.patient_id
    rec.orders = _kept(rec.orders, lambda o: o.ordered_datetime, cutoff, pid)
    rec.vital_signs = _kept(rec.vital_signs, lambda v: v.recorded_datetime, cutoff, pid)
    rec.lab_results = _kept(rec.lab_results, lambda r: r.result_datetime, cutoff, pid)
    rec.medication_administrations = _kept(
        rec.medication_administrations, lambda m: m.actual_datetime or m.scheduled_datetime, cutoff, pid
    )
    rec.adl_assessments = _kept(rec.adl_assessments, lambda a: a.date, day, pid)
    rec.nursing_risk_assessments = _kept(rec.nursing_risk_assessments, lambda a: a.date, day, pid)
    rec.microbiology = _kept(rec.microbiology, lambda m: m.reported_datetime, cutoff, pid)
    rec.documents = _kept(rec.documents, _document_day, day, pid)
    for doc in rec.documents:
        ended = parse_iso_datetime(doc.period_end, lenient=True)
        if ended is not None and ended > cutoff:
            report(pid, ended)
            doc.period_end = ""  # the period it covers has not ended
    ext = rec.extensions or {}
    if ext.get("clinical_impressions"):
        ext["clinical_impressions"] = _kept(ext["clinical_impressions"], _impression_day, day, pid)
    if is_open:
        for proc in rec.procedures:
            if proc.end_datetime > cutoff:
                # not yet started: shown from its start; still running: its shown end moves with every end date
                report(pid, max(proc.start_datetime, cutoff))
        sessions = rec.rehab_sessions
        rec.procedures, rec.rehab_sessions, rec.intake_output_records = cut_open_stay_at_snapshot(
            cutoff,
            rec.procedures,
            sessions,
            _kept(rec.intake_output_records, lambda r: r.date, day, pid),
        )
        kept_sessions = {id(s) for s in rec.rehab_sessions}
        for session in sessions:
            if id(session) not in kept_sessions:
                report(pid, session.session_datetime)
    else:
        rec.procedures = _kept(rec.procedures, lambda p: p.start_datetime, cutoff, pid)
        rec.rehab_sessions = _kept(rec.rehab_sessions, lambda s: s.session_datetime, cutoff, pid)
        rec.intake_output_records = _kept(rec.intake_output_records, lambda r: r.date, day, pid)


def _document_day(doc: Any) -> date:
    """The day a document is authored (an unparseable or empty time is kept: the day 1 January 1)."""
    authored = parse_iso_datetime(doc.authored_datetime, lenient=True)
    return authored.date() if authored is not None else date.min


def _view_newborn_screen(rec: CIFPatientRecord, cutoff: datetime) -> None:
    """The newborn screens by ``cutoff`` (AD-32, Issues #4344, #4387): a bilirubin or CCHD pulse-oximetry reading
    taken after it is dropped, and the metabolic screen reported after it is pending at it.

    The payload keeps the order and the collection and carries ``result_pending`` instead of ``result_datetime`` /
    ``outcome_key`` / ``outcome_code``; the heel-stick procedure states no outcome until the result is known
    (``outcome_code`` empty, ``outcome_pending`` set).
    """
    newborn = (rec.extensions or {}).get("newborn") or {}
    for key in ("bilirubin", "cchd_pulse_ox"):
        # Timed readings of the birth stay; the Apgar scores are at birth and stay.
        if newborn.get(key):
            newborn[key] = _kept(
                newborn[key],
                lambda e: e["timestamp"] if isinstance(e.get("timestamp"), datetime) else None,
                cutoff,
                rec.patient.patient_id,
            )
    payload = newborn.get("metabolic_screen")
    if not isinstance(payload, dict):
        return
    collected = payload.get("collected_datetime")
    if isinstance(collected, datetime) and collected > cutoff:
        report(rec.patient.patient_id, collected)
        del rec.extensions["newborn"]["metabolic_screen"]
        return
    result_dt = payload.get("result_datetime")
    if not isinstance(result_dt, datetime) or result_dt <= cutoff:
        return
    report(rec.patient.patient_id, result_dt)
    for key in ("result_datetime", "outcome_key", "outcome_code"):
        payload.pop(key, None)
    payload["result_pending"] = True
    count("newborn.metabolic_screen.result_pending")
    for proc in rec.procedures:
        if proc.procedure_type == "metabolic_screen_tandem_ms":
            proc.outcome_code = ""
            proc.outcome_pending = True


def _view_antibiotics(rec: CIFPatientRecord, cutoff: datetime) -> None:
    """The antibiotic regimens of the record by ``cutoff``: one that starts after it is dropped (its infection is cut
    with it) and one discontinued after it is still running."""
    regimens = (rec.extensions or {}).get("antibiotic")
    if not regimens:
        return
    kept = _kept(regimens, lambda r: r.start_datetime, cutoff, rec.patient.patient_id)
    for r in kept:
        if r.discontinuation_datetime is not None and r.discontinuation_datetime > cutoff:
            report(rec.patient.patient_id, r.discontinuation_datetime)
            r.discontinuation_datetime = None
    rec.extensions["antibiotic"] = kept


def _view_devices_and_imaging(rec: CIFPatientRecord, cutoff: datetime) -> None:
    """The devices and imaging studies of the record by ``cutoff``.

    A device placed after it is dropped and one removed after it is still in place; an imaging study started after it
    is dropped and a report issued after it is not yet written (the study is mid-study). An order that ends after it
    is still running (placed again, with no stop reason), and a drug-safety skip or a medication held at a
    discharge after it has not happened.
    """
    day = cutoff.date().isoformat()
    pid = rec.patient.patient_id
    ext = rec.extensions or {}
    if ext.get("device"):
        kept = _kept(ext["device"], lambda d: d.placement_date[:10] if d.placement_date else None, day, pid)
        for d in kept:
            if d.removal_date and d.removal_date[:10] > day:
                report(pid, d.removal_date)
                d.removal_date = None
                d.removal_indication = ""  # the removal has not happened, so it has no reason yet
        ext["device"] = kept
    if ext.get("imaging"):
        studies = _kept(ext["imaging"], lambda st: st.started_datetime, cutoff, pid)
        for st in studies:
            result = st.report
            if result is not None and result.issued_datetime is not None and result.issued_datetime > cutoff:
                report(pid, result.issued_datetime)
                st.report = None
        ext["imaging"] = studies
    for order in rec.orders:
        if order.end_datetime is not None and order.end_datetime > cutoff:
            report(pid, order.end_datetime)
            order.end_datetime = None
            if order.status in (OrderStatus.STOPPED, OrderStatus.CANCELLED):
                # The stop or cancellation is after the end day: the order still runs, as placed, with no stop reason.
                order.status = OrderStatus.PLACED
                order.stop_reason = ""
    patient = rec.patient
    _view_profile_dates(patient, cutoff.date())
    held = _kept(patient.held_medications, lambda h: h.hold_date, cutoff.date(), pid)
    for hold in held:
        if hold.hold_end_date is not None and hold.hold_end_date > cutoff.date():
            report(pid, hold.hold_end_date)
            hold.hold_end_date, hold.outcome = None, ""
    patient.held_medications = held
    patient.safety_skip_log = _kept(
        patient.safety_skip_log, lambda e: parse_iso_datetime(e.timestamp, lenient=True), cutoff, pid
    )


def _view_profile_dates(patient: Any, day: date) -> None:
    """The profile's dated entries by ``day``: an allergy whose onset is after it is not yet known, and a state
    period that starts after it has not begun. A period running at ``day`` keeps its planned end and dates (the due
    date of a pregnancy is a plan)."""
    patient.allergies = _kept(patient.allergies, lambda a: a.onset_date, day, patient.patient_id)
    patient.state_periods = _kept(patient.state_periods, lambda p: p.start_date, day, patient.patient_id)


def _hide_future_death(rec: CIFPatientRecord, cutoff: datetime) -> None:
    """A death after the end day is not known to the patient profile (``sync_profile_death_dates`` copies the
    population's death onto the profiles later, hiding a death after the end the same way)."""
    patient = rec.patient
    if patient.date_of_death is not None and patient.date_of_death > cutoff.date():
        report(patient.patient_id, patient.date_of_death)
        patient.date_of_death = None
        patient.death_datetime = None


def _blank_newborn_name(rec: CIFPatientRecord, cutoff: datetime) -> None:
    """A patient born within ``NEWBORN_NAMING_WINDOW_DAYS`` of the end day has no given name yet (Japanese 戸籍法
    window, US "Baby <family>" convention, Issue #1247). The kana reading keeps the family reading only."""
    patient = rec.patient
    born = patient.date_of_birth
    name = patient.name
    if born is None or name is None or not name.given_name:
        return
    if (cutoff.date() - born).days > NEWBORN_NAMING_WINDOW_DAYS:
        return
    report(patient.patient_id, born + timedelta(days=NEWBORN_NAMING_WINDOW_DAYS + 1))
    family_reading = name.phonetic.split(" ", 1)[0] if name.phonetic else name.phonetic
    patient.name = dataclasses.replace(name, given_name="", display_name="", phonetic=family_reading)
