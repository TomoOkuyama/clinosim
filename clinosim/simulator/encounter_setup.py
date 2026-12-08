"""Shared steps for building and finishing a simulated encounter.

Every encounter kind (ED, outpatient, perinatal, unknown condition,
inpatient) ends the same way: the encounter's orders are tied to it, its
admit source / discharge disposition / priority are set, the attending
physician of an ED visit or a stay also admits and discharges, and a ``ClinicalDiagnosis`` is
written in the country's diagnosis code system. Procedures performed in
the encounter lie inside its period: a clinic visit lasts until its last
procedure ends, while a stay with a fixed end holds its procedures within it.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any

from clinosim.codes import system_key_for
from clinosim.fired_counters import count
from clinosim.modules.clinical_course.complications import complication_names
from clinosim.modules.clinical_course.delirium import delirium_code, has_delirium
from clinosim.timeutil import parse_iso_datetime
from clinosim.types.clinical import ClinicalDiagnosis
from clinosim.types.encounter import Encounter, EncounterType, IntakeOutputRecord, Order, OrderStatus
from clinosim.types.output import CIFPatientRecord
from clinosim.types.procedure import ProcedureRecord, RehabSession

# Visits that admit and discharge nobody (Issue #3691).
_AMBULATORY_TYPES = frozenset({EncounterType.OUTPATIENT, EncounterType.PRENATAL_VISIT})


def attach_orders(orders: Iterable[Order], encounter: Encounter) -> None:
    """Give every order that has no encounter yet this encounter's id."""
    for o in orders:
        if not o.encounter_id:
            o.encounter_id = encounter.encounter_id


def finalize_encounter(encounter: Encounter, *, admit_source: str, disposition: str, priority: str) -> None:
    """Set the route fields; for an ED visit or a stay the attending physician
    also admits and discharges. An ambulatory visit (clinic, check-up,
    vaccination, prenatal visit) admits and discharges nobody (Issue #3691)."""
    encounter.admit_source = admit_source
    encounter.discharge_disposition = disposition
    encounter.priority = priority
    if encounter.encounter_type not in _AMBULATORY_TYPES:
        encounter.admitting_physician_id = encounter.attending_physician_id
        encounter.discharging_physician_id = encounter.attending_physician_id


def encounter_diagnosis(
    admission_code: str, country: str, *, discharge_code: str | None = None, **fields: Any
) -> ClinicalDiagnosis:
    """A ``ClinicalDiagnosis`` coded in ``country``'s diagnosis system.

    The discharge code defaults to the admission code (a single-diagnosis
    encounter); ``fields`` carries the remaining ``ClinicalDiagnosis`` fields.
    """
    system = system_key_for("diagnosis", country)
    return ClinicalDiagnosis(
        admission_diagnosis_code=admission_code,
        admission_diagnosis_system=system,
        discharge_diagnosis_code=admission_code if discharge_code is None else discharge_code,
        discharge_diagnosis_system=system,
        **fields,
    )


def extend_visit_to_procedures(encounter: Encounter, procedures: Iterable[ProcedureRecord]) -> None:
    """A visit lasts at least until the last of its procedures ends."""
    if encounter.discharge_datetime is None:
        return
    for p in procedures:
        if p.encounter_id == encounter.encounter_id and p.end_datetime > encounter.discharge_datetime:
            encounter.discharge_datetime = p.end_datetime


def fit_procedures_in_stay(procedures: Iterable[ProcedureRecord], start: datetime, end: datetime | None) -> None:
    """Hold each procedure inside the stay ``[start, end]`` (``end`` None: still in progress).

    A procedure that starts before ``start`` moves to ``start``; one that ends
    after ``end`` moves earlier to finish at ``end``, never before ``start``,
    and is shortened only when the stay is shorter than the procedure.
    """
    for p in procedures:
        length = p.end_datetime - p.start_datetime
        if p.start_datetime < start:
            p.start_datetime, p.end_datetime = start, start + length
        if end is not None and p.end_datetime > end:
            p.start_datetime, p.end_datetime = max(start, end - length), end
            p.sync_duration()


def fit_rehab_sessions_in_stay(
    sessions: Iterable[RehabSession], start: datetime, end: datetime | None
) -> list[RehabSession]:
    """The rehabilitation sessions that lie inside the stay ``[start, end]`` (Issue #3921).

    Sessions are generated from the surgery date up to the planned length of
    stay, so one can fall after the actual discharge (a stay that ended early,
    a surgery after the admission day). Unlike a procedure, a session is not
    moved: one that does not fit between ``start`` and ``end`` (its whole
    length) is dropped. ``end`` None: the stay is still in progress and every
    session is kept.
    """
    return [
        s
        for s in sessions
        if s.session_date >= start and (end is None or s.session_date + timedelta(minutes=s.duration_minutes) <= end)
    ]


def snapshot_end_of_day(snapshot_date: str | None) -> datetime | None:
    """The last second of the snapshot day (``YYYY-MM-DD``), where an open stay is cut; None without one."""
    if not snapshot_date:
        return None
    return datetime.strptime(snapshot_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)


def withhold_results_after_snapshot(orders: Iterable[Order], snapshot_dt: datetime) -> None:
    """An order of a stay still open at the snapshot whose result is reported after it holds no result yet, in place.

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

    def after_snapshot(entry: Any) -> bool:
        day = _onset_day(entry, admitted)
        return day is not None and day > snapshot_day

    cut = 0
    kept: list[dict[str, Any] | str] = []
    dropped_names: set[str] = set()
    for entry in record.complications_occurred:
        if after_snapshot(entry):
            dropped_names.add(str(entry.get("name") or "") if isinstance(entry, dict) else "")
            cut += 1
            continue
        if isinstance(entry, dict) and _resolved_after(entry, admitted, snapshot_day):
            entry = {k: v for k, v in entry.items() if k not in ("resolution_day", "duration_days")}
            cut += 1
        kept.append(entry)
    record.complications_occurred = kept

    dx = record.clinical_diagnosis
    working = [w for w in dx.working_diagnoses if not after_snapshot(w)]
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

    states = [s for s in record.physiological_states if s.timestamp <= snapshot_dt]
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

    def after(day: int | None) -> bool:
        return day is not None and day >= 0 and admitted + timedelta(days=day) > snapshot_day

    cut = 0
    if after(record.icu_discharge_day):
        record.icu_discharge_day = None
        cut += 1
    if after(record.icu_transferred_day):
        record.icu_transferred, record.icu_transferred_day = False, -1
        cut += 1
    count("simulator.snapshot.icu_course_cut", cut)
    return cut


def _resolved_after(entry: dict[str, Any], admitted: date | None, day: date) -> bool:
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


_ECHO_PROCEDURE = "echocardiography"
_HEART_SNOMED = "80891009"  # body_sites.yaml: heart structure


def _is_echo_order(order: Order) -> bool:
    """A transthoracic echocardiogram imaging order (modality and site of the
    order, or inferred from its name)."""
    from clinosim.modules.imaging.inference import infer_imaging_metadata
    from clinosim.types.encounter import OrderType

    if order.order_type != OrderType.IMAGING:
        return False
    meta = infer_imaging_metadata(order.display_name or "")
    modality = order.imaging_modality or (meta or {}).get("modality", "")
    site = order.imaging_body_site_code or (meta or {}).get("body_site_snomed", "")
    name = (order.display_name or "").lower()
    return (modality, site) == ("US", _HEART_SNOMED) and "transesophageal" not in name


def align_echo_procedures_to_imaging(procedures: Iterable[ProcedureRecord], orders: Iterable[Order]) -> None:
    """Give an echocardiography procedure the time of the echo imaging study
    it is the act of (Issue #3451): the i-th echo procedure of an encounter
    starts when that encounter's i-th echo imaging order does, keeping its
    duration. A procedure without an imaging order keeps its own time."""
    by_enc: dict[str, list[datetime]] = {}
    for o in sorted(orders, key=lambda x: x.ordered_datetime):
        if _is_echo_order(o):
            by_enc.setdefault(o.encounter_id, []).append(o.ordered_datetime)
    taken: dict[str, int] = {}
    for p in sorted((p for p in procedures if p.procedure_type == _ECHO_PROCEDURE), key=lambda x: x.start_datetime):
        times = by_enc.get(p.encounter_id, [])
        i = taken.get(p.encounter_id, 0)
        if i >= len(times):
            continue
        taken[p.encounter_id] = i + 1
        length = p.end_datetime - p.start_datetime
        p.start_datetime, p.end_datetime = times[i], times[i] + length
