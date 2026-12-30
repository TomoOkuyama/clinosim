"""A read-only view of one structural CIF record for the record invariants (Issue #3983).

The invariants read the CIF JSON dictionaries as written (``cif/structural/
patients/<encounter>.json``), never simulator objects, so they run on any
exported cohort. ``RecordView`` resolves what every invariant needs once: the
time window of each encounter of the record, the timed items with the
encounter each belongs to, and the death time.

Window of an encounter: ``[admission, discharge]``; a stay admitted through
the ED starts ``admitted_ed_stay()`` earlier (its ED phase, the window the
FHIR ED bridge Encounter covers). An encounter with no discharge ends at the
death when the patient died in it; otherwise it was still open at the snapshot
and its window ends with the snapshot day (AD-32: no event is generated after
the snapshot; FHIR export drops such entries, inclusive of the snapshot day).

The FHIR adapter (``fhir.py``) builds the same shape from the exported FHIR, and
states what CIF leaves implicit: the Encounter of a dose, a vital sign, a lab
result or an imaging report (``encounter_id`` / ``report_encounter_id`` on the
item; CIF items take their order's or study's), the Observations that are not
vital signs (``observations``) and the DiagnosticReports (``reports``). A CIF
record has no ``reports``; ``RecordView.reports`` derives them (a lab result is
its own report, an imaging study and a culture are one each), so the report
rules run on both layers.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any

from clinosim.modules._shared import is_admitted_via_ed
from clinosim.modules.triage.engine import admitted_ed_stay

STOP_MARKER_PREFIX = "DISCONTINUE:"
"""``display_name`` prefix of a medication stop marker (the order that records a stop)."""
NEWBORN_SCREEN_KIND = "newborn_screening"
"""``result_kind`` of an order whose result is the newborn metabolic screen (a ``newborn_screening_result`` item)."""
NEWBORN_SCREEN_CLASS = "newborn_screening_result"
"""Item class of the newborn screen result time (CIF ``extensions.newborn.metabolic_screen``; FHIR order result)."""
SNAPSHOT_ONLY_CLASSES = frozenset({"physiological_state"})
"""Item classes checked against the snapshot alone (``window.after_snapshot``), not against the start, the end
or the death (Issue #4298): a physiological state is the state of one hospital day, stamped at the admission
clock time, so the state of the discharge or death day can carry a later clock time on that day."""


def parse_time(value: Any) -> datetime | None:
    """A CIF datetime (ISO string, zone suffix dropped: CIF times are local) or None."""
    if not isinstance(value, str) or not value:
        return None
    text = value[:-1] if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.replace(tzinfo=None)


def imaging_report_time(study: Mapping[str, Any]) -> datetime | None:
    """When the report of an imaging study is issued: ``report.issued_datetime``, the read time the
    imaging enricher stores on the report (Issue #2999); None for a study without a report (Issue #4068)."""
    return parse_time((study.get("report") or {}).get("issued_datetime"))


def iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    open: bool = False
    """The encounter was still open at the snapshot (no discharge, no death in it)."""
    encounter_type: str = ""

    def holds(self, at: datetime) -> bool:
        return self.start <= at <= self.end

    def __str__(self) -> str:
        return f"[{iso(self.start)}, {iso(self.end)}]"


@dataclass(frozen=True)
class TimedItem:
    """One timed CIF item: its class (``TIMED_ITEM_CLASSES`` of the encounter
    module), an id that names it in a report, its time and the encounter it
    belongs to (``""`` when the CIF item carries none and no order links it)."""

    item_class: str
    item_id: str
    at: datetime
    encounter_id: str

    @property
    def label(self) -> str:
        return f"{self.item_class} {self.item_id}"


@dataclass(frozen=True)
class ReportResult:
    """One result of a report: an Observation in FHIR, the result of a lab order in CIF."""

    result_id: str
    encounter_id: str
    effective: datetime | None
    issued: datetime | None
    specimen_collected: tuple[datetime, ...] = ()


@dataclass(frozen=True)
class Report:
    """One report: a DiagnosticReport in FHIR; in CIF a lab result, an imaging study or a culture."""

    report_id: str
    kind: str
    """``lab``, ``imaging`` or ``microbiology``."""
    encounter_id: str
    effective: datetime | None
    issued: datetime | None
    order_ids: tuple[str, ...] = ()
    results: tuple[ReportResult, ...] = ()

    @property
    def label(self) -> str:
        return f"report.{self.kind} {self.report_id}"


@dataclass
class RecordView:
    record: dict[str, Any]
    snapshot: date | None
    allowances: Mapping[str, Any] = field(default_factory=dict)
    """Item class -> its allowance: hours (every encounter type), or an object
    with ``hours_for(encounter_type)`` (``encounter.TemporalAllowance``)."""

    @classmethod
    def of(cls, record: dict[str, Any], snapshot: date | None, allowances: Mapping[str, Any]) -> RecordView:
        return cls(record=record, snapshot=snapshot, allowances=allowances)

    @property
    def encounters(self) -> list[dict[str, Any]]:
        return list(self.record.get("encounters") or [])

    @property
    def primary_id(self) -> str:
        encounters = self.encounters
        return str(encounters[0].get("encounter_id") or "") if encounters else ""

    @cached_property
    def death(self) -> datetime | None:
        return parse_time((self.record.get("patient") or {}).get("death_datetime"))

    @cached_property
    def windows(self) -> dict[str, Window]:
        windows: dict[str, Window] = {}
        for enc in self.encounters:
            start = parse_time(enc.get("admission_datetime"))
            if start is None:
                continue
            if str(enc.get("encounter_type") or "") == "inpatient" and is_admitted_via_ed(enc):
                start -= admitted_ed_stay()
            end = parse_time(enc.get("discharge_datetime"))
            is_open = False
            if end is None:
                if self.death is not None and self.death >= start:
                    end = self.death
                else:
                    is_open = True
                    end = (
                        datetime.combine(self.snapshot + timedelta(days=1), time()) - timedelta(microseconds=1)
                        if self.snapshot is not None
                        else datetime.max
                    )
            etype = str(enc.get("encounter_type") or "")
            windows[str(enc.get("encounter_id") or "")] = Window(start, end, is_open, etype)
        return windows

    @cached_property
    def orders(self) -> dict[str, dict[str, Any]]:
        return {str(o.get("order_id") or ""): o for o in self.record.get("orders") or []}

    def window_of(self, item: TimedItem) -> Window | None:
        """The window ``item`` is checked against: its own encounter's; for an
        item that names none, the window of the record that holds it, else the
        primary encounter's."""
        if item.encounter_id in self.windows:
            return self.windows[item.encounter_id]
        for window in self.windows.values():
            if window.holds(item.at):
                return window
        return self.windows.get(self.primary_id)

    def encounter_of(self, item: TimedItem) -> str:
        if item.encounter_id in self.windows:
            return item.encounter_id
        for eid, window in self.windows.items():
            if window.holds(item.at):
                return eid
        return self.primary_id

    @cached_property
    def items(self) -> list[TimedItem]:
        return list(_timed_items(self))

    @cached_property
    def reports(self) -> list[Report]:
        """The reports the record states (``reports``, FHIR), else those its CIF items imply."""
        if "reports" in self.record:
            return [_stated_report(r) for r in self.record.get("reports") or []]
        return list(_cif_reports(self))


def _stated_report(r: Mapping[str, Any]) -> Report:
    results = tuple(
        ReportResult(
            str(x.get("result_id") or ""),
            str(x.get("encounter_id") or ""),
            parse_time(x.get("effective_datetime")),
            parse_time(x.get("issued_datetime")),
            tuple(t for t in (parse_time(c) for c in x.get("specimen_collected") or []) if t is not None),
        )
        for x in r.get("results") or []
    )
    return Report(
        str(r.get("report_id") or ""),
        str(r.get("kind") or ""),
        str(r.get("encounter_id") or ""),
        parse_time(r.get("effective_datetime")),
        parse_time(r.get("issued_datetime")),
        tuple(str(o) for o in r.get("order_ids") or []),
        results,
    )


def _cif_reports(view: RecordView) -> Iterator[Report]:
    rec = view.record
    for o in rec.get("orders") or []:
        result = o.get("result") or {}
        if o.get("order_type") != "lab" or not result:
            continue
        oid, eid = str(o.get("order_id") or ""), str(o.get("encounter_id") or view.primary_id)
        ordered, resulted = parse_time(o.get("ordered_datetime")), parse_time(result.get("result_datetime"))
        yield Report(oid, "lab", eid, ordered, resulted, (oid,), (ReportResult(oid, eid, ordered, resulted),))
    for i, mb in enumerate(rec.get("microbiology") or []):
        mid, eid = f"{mb.get('test_loinc') or ''}#{i}", str(mb.get("encounter_id") or view.primary_id)
        collected, reported = parse_time(mb.get("collected_datetime")), parse_time(mb.get("reported_datetime"))
        specimens = (collected,) if collected is not None else ()
        result = ReportResult(mid, eid, collected, reported, specimens)
        yield Report(mid, "microbiology", eid, collected, reported, (), (result,))
    for study in (rec.get("extensions") or {}).get("imaging") or []:
        sid, eid = str(study.get("study_id") or ""), str(study.get("encounter_id") or view.primary_id)
        order_ids = (str(study["order_id"]),) if study.get("order_id") else ()
        started, issued = parse_time(study.get("started_datetime")), imaging_report_time(study)
        yield Report(sid, "imaging", eid, started, issued, order_ids)


def administration_time(mar: Mapping[str, Any]) -> datetime | None:
    return parse_time(mar.get("actual_datetime")) or parse_time(mar.get("scheduled_datetime"))


def is_stop_marker(order: Mapping[str, Any]) -> bool:
    return str(order.get("display_name") or "").startswith(STOP_MARKER_PREFIX)


def _timed_items(view: RecordView) -> Iterator[TimedItem]:
    rec = view.record
    for o in rec.get("orders") or []:
        oid, eid = str(o.get("order_id") or ""), str(o.get("encounter_id") or "")
        if (at := parse_time(o.get("ordered_datetime"))) is not None:
            yield TimedItem(f"order.{o.get('order_type') or 'unknown'}", oid, at, eid)
        result = o.get("result") or {}
        if (at := parse_time(result.get("result_datetime"))) is not None:
            result_class = NEWBORN_SCREEN_CLASS if o.get("result_kind") == NEWBORN_SCREEN_KIND else "lab_result"
            yield TimedItem(result_class, oid, at, str(result.get("encounter_id") or eid))
    screen = ((rec.get("extensions") or {}).get("newborn") or {}).get("metabolic_screen") or {}
    if (at := parse_time(screen.get("result_datetime"))) is not None:
        yield TimedItem(
            NEWBORN_SCREEN_CLASS, str(screen.get("patient_id") or ""), at, str(screen.get("encounter_id") or "")
        )
    for mar in rec.get("medication_administrations") or []:
        if (at := administration_time(mar)) is not None:
            oid = str(mar.get("order_id") or "")
            eid = str(mar.get("encounter_id") or view.orders.get(oid, {}).get("encounter_id") or "")
            yield TimedItem("administration", f"{oid}@{iso(at)}", at, eid)
    for vs in rec.get("vital_signs") or []:
        if (at := parse_time(vs.get("recorded_datetime"))) is not None:
            yield TimedItem("vital_sign", iso(at), at, str(vs.get("encounter_id") or ""))
    for obs in rec.get("observations") or []:
        if (at := parse_time(obs.get("effective_datetime"))) is not None:
            item_class = f"observation.{obs.get('category') or 'unknown'}"
            yield TimedItem(item_class, str(obs.get("observation_id") or ""), at, str(obs.get("encounter_id") or ""))
    for doc in rec.get("documents") or []:
        if (at := parse_time(doc.get("authored_datetime"))) is not None:
            item_class = f"document.{doc.get('task_type') or 'unknown'}"
            yield TimedItem(item_class, str(doc.get("document_id") or ""), at, str(doc.get("encounter_id") or ""))
    for proc in rec.get("procedures") or []:
        pid, eid = str(proc.get("procedure_id") or ""), str(proc.get("encounter_id") or "")
        for key in ("start_datetime", "end_datetime"):
            if (at := parse_time(proc.get(key))) is not None:
                yield TimedItem("procedure", f"{pid}.{key.removesuffix('_datetime')}", at, eid)
    for i, mb in enumerate(rec.get("microbiology") or []):
        mid = f"{mb.get('test_loinc') or ''}#{i}"
        eid = str(mb.get("encounter_id") or "")
        if (at := parse_time(mb.get("collected_datetime"))) is not None:
            yield TimedItem("specimen", mid, at, eid)
        if (at := parse_time(mb.get("reported_datetime"))) is not None:
            yield TimedItem("microbiology_report", mid, at, eid)
    for study in (rec.get("extensions") or {}).get("imaging") or []:
        sid, eid = str(study.get("study_id") or ""), str(study.get("encounter_id") or "")
        if (at := parse_time(study.get("started_datetime"))) is not None:
            yield TimedItem("imaging_study", sid, at, eid)
        if (at := imaging_report_time(study)) is not None:
            yield TimedItem("imaging_report", sid, at, str(study.get("report_encounter_id") or eid))
    for session in rec.get("rehab_sessions") or []:
        if (at := parse_time(session.get("session_datetime"))) is not None:
            yield TimedItem(
                "rehab_session", str(session.get("session_id") or ""), at, str(session.get("encounter_id") or "")
            )
    yield from _course_items(view)
    for r in rec.get("reports") or []:  # stated reports only (FHIR): a CIF report is one of the items above
        if (at := parse_time(r.get("effective_datetime"))) is not None:
            yield TimedItem(
                f"report.{r.get('kind') or 'unknown'}",
                str(r.get("report_id") or ""),
                at,
                str(r.get("encounter_id") or ""),
            )


def _course_items(view: RecordView) -> Iterator[TimedItem]:
    """The clinical course of a CIF record as timed items (Issue #4298): the onset
    (``onset_datetime``) of each complication and of each working diagnosis, the
    recorded resolution day of a complication (the start of that calendar day,
    counted from the admission day of the primary encounter) and the time of each
    physiological state. A FHIR record carries none of these fields. The ICU
    course follows (``_icu_items``, both layers)."""
    rec = view.record
    admitted = parse_time(next(iter(view.encounters), {}).get("admission_datetime"))
    for i, c in enumerate(rec.get("complications_occurred") or []):
        if not isinstance(c, dict):
            continue
        cid = f"{c.get('name') or ''}#{i}"
        if (at := parse_time(c.get("onset_datetime"))) is not None:
            yield TimedItem("complication", cid, at, "")
        resolved = c.get("resolution_day")
        if admitted is not None and isinstance(resolved, int):
            at = datetime.combine(admitted.date() + timedelta(days=resolved), time())
            yield TimedItem("complication_resolution", cid, at, "")
    for i, wd in enumerate((rec.get("clinical_diagnosis") or {}).get("working_diagnoses") or []):
        if (at := parse_time(wd.get("onset_datetime"))) is not None:
            yield TimedItem("working_diagnosis", f"{wd.get('disease_id') or ''}#{i}", at, "")
    for state in rec.get("physiological_states") or []:
        if (at := parse_time(state.get("state_datetime"))) is not None:
            yield TimedItem("physiological_state", iso(at), at, "")
    yield from _icu_items(view, admitted)


def _icu_items(view: RecordView, admitted: datetime | None) -> Iterator[TimedItem]:
    """The ICU transfer and the ICU discharge (step-down) of a stay as timed items (Issue #4343).

    CIF: the hospital days ``icu_transferred_day`` and ``icu_discharge_day`` of
    the record, at the admission clock time of that day (as FHIR places them).
    FHIR: the start of each ``Encounter.classHistory`` period after the first
    (``class_history`` of the encounter), an ICU class (``ACUTE``) a transfer
    and a ward class after it a discharge.
    """
    rec = view.record
    for item_class, field_name in (("icu_transfer", "icu_transferred_day"), ("icu_discharge", "icu_discharge_day")):
        day = rec.get(field_name)
        if admitted is not None and isinstance(day, int) and day >= 0:
            at = admitted + timedelta(days=day)
            yield TimedItem(item_class, iso(at), at, view.primary_id)
    for enc in view.encounters:
        for period in (enc.get("class_history") or [])[1:]:
            if (at := parse_time(period.get("start"))) is not None:
                item_class = "icu_transfer" if period.get("class") == "ACUTE" else "icu_discharge"
                yield TimedItem(item_class, iso(at), at, str(enc.get("encounter_id") or ""))


def read_cif(cif_dir: Path) -> tuple[date | None, list[dict[str, Any]]]:
    """The snapshot date and every structural record of the CIF tree ``cif_dir``, sorted by file name."""
    meta_file = cif_dir / "metadata.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
    snapshot = date.fromisoformat(meta["snapshot_date"]) if meta.get("snapshot_date") else None
    records = [
        json.loads(p.read_text(encoding="utf-8")) for p in sorted((cif_dir / "structural" / "patients").glob("*.json"))
    ]
    return snapshot, records


# --- sample records for the unit tests of the invariants -----------------------

ENC = "ENC-1"
_ADMIT = "2025-08-01T10:00:00"
_DISCHARGE = "2025-08-05T11:00:00"


def sample_order(oid: str, at: str, **kw: Any) -> dict[str, Any]:
    """A lab order of ``ENC`` in the CIF shape; ``kw`` overrides fields."""
    base: dict[str, Any] = {
        "order_id": oid,
        "encounter_id": ENC,
        "order_type": "lab",
        "display_name": "CRP",
        "ordered_datetime": at,
        "status": "resulted",
        "result": None,
        "panel_key": "",
        "drug_id": "",
        "prior_order_id": "",
        "single_dose": False,
        "end_datetime": None,
        "frequency": "",
    }
    base.update(kw)
    return base


def sample_medication_order(oid: str, at: str, drug: str = "ceftriaxone", **kw: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {"display_name": drug.title(), "drug_id": drug, "status": "placed"}
    fields.update(kw)
    return sample_order(oid, at, order_type="medication", **fields)


def sample_administration(oid: str, at: str, drug: str = "ceftriaxone", status: str = "given") -> dict[str, Any]:
    return {"order_id": oid, "drug_id": drug, "scheduled_datetime": at, "actual_datetime": at, "status": status}


def sample_record(**kw: Any) -> dict[str, Any]:
    """A clean four-day stay of ``ENC`` (no invariant fires); ``kw`` replaces top-level fields."""
    record: dict[str, Any] = {
        "patient": {"patient_id": "P-1", "death_datetime": None},
        "encounters": [
            {
                "encounter_id": ENC,
                "encounter_type": "inpatient",
                "admit_source": "gp",
                "admission_datetime": _ADMIT,
                "discharge_datetime": _DISCHARGE,
            }
        ],
        "orders": [
            sample_order(
                "L1", "2025-08-01T11:00:00", result={"result_datetime": "2025-08-01T12:00:00", "lab_name": "CRP"}
            ),
            sample_medication_order("M1", "2025-08-01T11:30:00"),
        ],
        "medication_administrations": [sample_administration("M1", "2025-08-01T12:00:00")],
        "vital_signs": [{"recorded_datetime": "2025-08-01T10:30:00"}],
        "documents": [
            {"document_id": "D1", "task_type": "progress_note", "encounter_id": ENC, "authored_datetime": _ADMIT}
        ],
        "procedures": [],
        "microbiology": [],
        "rehab_sessions": [],
        "extensions": {},
    }
    record.update(kw)
    return record
